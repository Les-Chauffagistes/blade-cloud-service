from datetime import datetime, timezone
from uuid import UUID

from fastapi import Response

from app.apis.relays_api_base import BaseRelaysApi
from app.auth import current_user_id
from app.container import get_container
from app.exceptions import NotFoundError, ValidationError
from app.models.relay_state import RelayState
from app.relays.state import MAX_RELAYS, RelayRecord, normalize_snapshot
from app.relays.store import TooManyRelays


class RelaysApi(BaseRelaysApi):
    async def put_relay_state(self, relayId: UUID, relay_state: RelayState) -> None:
        body = relay_state.model_dump(by_alias=True, exclude_none=True)
        record = RelayRecord(
            relay_id=str(relayId),
            name=body["name"],
            publish_interval_seconds=body["publishIntervalSeconds"],
            miners=normalize_snapshot(body["name"], body["miners"]),
            received_at=datetime.now(timezone.utc),
        )
        try:
            await get_container().get_relay_store.save(current_user_id.get(), record)
        except TooManyRelays:
            raise ValidationError(f"{MAX_RELAYS} relais maximum par compte") from None
        return Response(status_code=204)

    async def delete_relay(self, relayId: UUID) -> None:
        if not await get_container().get_relay_store.delete(current_user_id.get(), str(relayId)):
            raise NotFoundError("relais inconnu")
        return Response(status_code=204)
