from datetime import datetime, timezone

from fastapi.responses import JSONResponse

from app.apis.miners_api_base import BaseMinersApi
from app.auth import current_user_id
from app.container import get_container
from app.exceptions import NotFoundError
from app.models.miner_routes import MinerRoutes
from app.models.miners_state import MinersState
from app.relays.state import aggregate, miner_routes, normalize_mac


class MinersApi(BaseMinersApi):
    async def get_miners(self) -> MinersState:
        relays = await get_container().get_relay_store.list_relays(current_user_id.get())
        # JSONResponse : les champs de stats absents restent absents (pas de null)
        return JSONResponse(aggregate(relays, datetime.now(timezone.utc)))

    async def get_miner_routes(self, mac: str) -> MinerRoutes:
        store = get_container().get_relay_store
        user_id = current_user_id.get()
        mac = normalize_mac(mac)
        routes = await store.get_routes(user_id, mac)
        result = miner_routes(await store.list_relays(user_id), routes, mac, datetime.now(timezone.utc)) if routes else None
        if result is None:
            raise NotFoundError("aucune route pour ce mineur")
        return JSONResponse(result)
