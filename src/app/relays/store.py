from typing import Protocol

from prisma import Json

from app.relays.state import MAX_RELAYS, RelayRecord


class TooManyRelays(Exception):
    pass


class RelayStore(Protocol):
    async def save(self, user_id: str, record: RelayRecord) -> None:
        """Crée ou remplace le relais du compte. Lève `TooManyRelays` si un nouveau relais dépasse la limite."""
        ...

    async def list(self, user_id: str) -> list[RelayRecord]: ...

    async def delete(self, user_id: str, relay_id: str) -> bool:
        """False si le compte n'a pas ce relais."""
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

    async def list(self, user_id: str) -> list[RelayRecord]:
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
