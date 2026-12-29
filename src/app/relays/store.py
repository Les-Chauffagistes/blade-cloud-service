import hashlib
from typing import Protocol

from prisma import Base64, Json
from prisma.errors import ForeignKeyViolationError

from app.relays.state import MAX_RELAYS, RelayRecord, RouteRecord


class TooManyRelays(Exception):
    pass


class RelayStore(Protocol):
    async def save(self, user_id: str, record: RelayRecord) -> None:
        """Crée ou remplace le relais du compte. Lève `TooManyRelays` si un nouveau relais dépasse la limite."""
        ...

    async def list_relays(self, user_id: str) -> list[RelayRecord]: ...

    async def delete(self, user_id: str, relay_id: str) -> bool:
        """False si le compte n'a pas ce relais. Ses routes sont supprimées avec lui."""
        ...

    async def delete_account(self, user_id: str) -> None:
        """Efface tous les relais du compte et leurs routes. Sans effet s'il n'a rien."""
        ...

    async def save_routes(self, user_id: str, relay_id: str, mac: str, routes: list[RouteRecord]) -> bool:
        """Crée ou remplace ces routes, sans toucher aux autres. False si le compte n'a pas ce relais."""
        ...

    async def get_routes(self, user_id: str, mac: str) -> dict[str, list[RouteRecord]]:
        """Routes du mineur, par relay_id."""
        ...


class PrismaRelayStore:
    def __init__(self, db):
        self._db = db

    async def save(self, user_id: str, record: RelayRecord) -> None:
        data = {
            "name": record.name,
            "publishIntervalSeconds": record.publish_interval_seconds,
            "miners": Json(record.miners),
            "receivedAt": record.received_at,
        }
        key = {"userId": user_id, "relayId": record.relay_id}
        # Cas courant (relais déjà connu) : une seule écriture
        if await self._db.relay.update_many(where=key, data=data):
            return
        async with self._db.tx() as tx:
            # Sérialise les créations d'un même compte, sinon des PUT simultanés dépasseraient la limite
            await tx.execute_raw("SELECT pg_advisory_xact_lock(hashtext($1))", user_id)
            if await tx.relay.update_many(where=key, data=data):
                return
            if await tx.relay.count(where={"userId": user_id}) >= MAX_RELAYS:
                raise TooManyRelays()
            await tx.relay.create(data={**key, **data})

    async def list_relays(self, user_id: str) -> list[RelayRecord]:
        rows = await self._db.relay.find_many(where={"userId": user_id})
        return [
            RelayRecord(
                relay_id=row.relayId,
                name=row.name,
                publish_interval_seconds=row.publishIntervalSeconds,
                miners=row.miners,
                received_at=row.receivedAt,
            )
            for row in rows
        ]

    async def delete(self, user_id: str, relay_id: str) -> bool:
        return await self._db.relay.delete_many(where={"userId": user_id, "relayId": relay_id}) > 0

    async def delete_account(self, user_id: str) -> None:
        # les routes suivent par la cascade de la clé étrangère
        await self._db.relay.delete_many(where={"userId": user_id})

    async def save_routes(self, user_id: str, relay_id: str, mac: str, routes: list[RouteRecord]) -> bool:
        if not await self._db.relay.count(where={"userId": user_id, "relayId": relay_id}):
            return False
        try:
            # batch : une seule transaction, chaque upsert devient un INSERT ... ON CONFLICT
            async with self._db.batch_() as batch:
                for route in routes:
                    key_hash = hashlib.sha256(route.key.encode()).hexdigest()
                    key = {"userId": user_id, "relayId": relay_id, "mac": mac, "keyHash": key_hash}
                    data = {
                        "status": route.status,
                        "body": Base64.encode(route.body.encode()),
                        "receivedAt": route.received_at,
                    }
                    batch.relayroute.upsert(
                        where={"userId_relayId_mac_keyHash": key},
                        data={"create": {**key, "key": route.key, **data}, "update": data},
                    )
        except ForeignKeyViolationError:
            return False  # relais supprimé entre-temps
        return True

    async def get_routes(self, user_id: str, mac: str) -> dict[str, list[RouteRecord]]:
        result: dict[str, list[RouteRecord]] = {}
        for row in await self._db.relayroute.find_many(where={"userId": user_id, "mac": mac}):
            record = RouteRecord(
                key=row.key, status=row.status, body=row.body.decode().decode(), received_at=row.receivedAt
            )
            result.setdefault(row.relayId, []).append(record)
        return result
