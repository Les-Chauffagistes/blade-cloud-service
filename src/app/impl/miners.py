from datetime import datetime, timezone

from fastapi.responses import JSONResponse

from app.apis.miners_api_base import BaseMinersApi
from app.auth import current_user_id
from app.container import get_container
from app.models.miners_state import MinersState
from app.relays.state import aggregate


class MinersApi(BaseMinersApi):
    async def get_miners(self) -> MinersState:
        relays = await get_container().get_relay_store.list(current_user_id.get())
        # JSONResponse : les champs de stats absents restent absents (pas de null)
        return JSONResponse(aggregate(relays, datetime.now(timezone.utc)))
