# coding: utf-8

from typing import Dict, List  # noqa: F401
import importlib
import pkgutil

from app.apis.miners_api_base import BaseMinersApi
import app.impl

from fastapi import (  # noqa: F401
    APIRouter,
    Body,
    Cookie,
    Depends,
    Form,
    Header,
    HTTPException,
    Path,
    Query,
    Response,
    Security,
    status,
)

from typing import Any
from app.models.miners_state import MinersState
from app.models.extra_models import TokenModel  # noqa: F401
from app.security_api import get_token_appToken

router = APIRouter()

ns_pkg = app.impl
for _, name, _ in pkgutil.iter_modules(ns_pkg.__path__, ns_pkg.__name__ + "."):
    importlib.import_module(name)


@router.get(
    "/v1/miners",
    responses={
        200: {"model": MinersState, "description": "État agrégé"},
        401: {"description": "Non authentifié"},
        403: {"description": "Jeton qui n&#39;est pas un jeton d&#39;app (&#x60;type&#x60; access)"},
    },
    tags=["miners"],
    summary="Relais et mineurs du compte",
    response_model_by_alias=True,
)
async def get_miners(
    token_appToken: TokenModel = Security(
        get_token_appToken
    ),
) -> MinersState:
    """Un relais est en ligne si sa dernière publication date d&#39;au plus 3 × &#x60;publishIntervalSeconds&#x60;. Si plusieurs relais signalent la même &#x60;mac&#x60;, l&#39;entrée retenue est, dans l&#39;ordre : celle d&#39;un relais en ligne, puis celle où le mineur est joignable (&#x60;reachable&#x60;), puis la réception la plus récente. Les mineurs d&#39;un relais hors ligne sont renvoyés (&#x60;ageSeconds&#x60; indique leur ancienneté). """
    if not BaseMinersApi.subclasses:
        raise HTTPException(status_code=500, detail="Not implemented")
    return await BaseMinersApi.subclasses[0]().get_miners()
