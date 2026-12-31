# coding: utf-8

from typing import Dict, List  # noqa: F401
import importlib
import pkgutil

from app.apis.relays_api_base import BaseRelaysApi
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

from pydantic import Field
from typing import Any
from typing_extensions import Annotated
from uuid import UUID
from app.models.error import Error
from app.models.relay_state import RelayState
from app.models.routes_upload import RoutesUpload
from app.models.extra_models import TokenModel  # noqa: F401
from app.security_api import get_token_appToken, get_token_publishToken

router = APIRouter()

ns_pkg = app.impl
for _, name, _ in pkgutil.iter_modules(ns_pkg.__path__, ns_pkg.__name__ + "."):
    importlib.import_module(name)


@router.put(
    "/v1/relays/{relayId}/state",
    responses={
        204: {"description": "Enregistré"},
        400: {"model": Error, "description": "Corps ou relayId invalide, mac en double, ou trop de relais"},
        401: {"description": "Non authentifié"},
        403: {"description": "Jeton de relais sans le scope &#x60;relay:settings&#x60;"},
        413: {"description": "Corps de plus de 256 Kio"},
    },
    tags=["relays"],
    summary="Publie l&#39;état complet d&#39;un relais (remplace le précédent)",
    response_model_by_alias=True,
)
async def put_relay_state(
    relayId: Annotated[UUID, Field(description="UUID choisi par le relais.")] = Path(..., description="UUID choisi par le relais."),
    relay_state: RelayState = Body(..., description=""),
    token_publishToken: TokenModel = Security(
        get_token_publishToken
    ),
) -> None:
    """L&#39;heure de réception est celle du serveur. Les &#x60;mac&#x60; sont normalisées en majuscules et doivent être uniques dans le corps. Au plus 10 relais par compte. """
    if not BaseRelaysApi.subclasses:
        raise HTTPException(status_code=500, detail="Not implemented")
    return await BaseRelaysApi.subclasses[0]().put_relay_state(relayId, relay_state)


@router.delete(
    "/v1/relays/{relayId}",
    responses={
        204: {"description": "Supprimé"},
        400: {"model": Error, "description": "relayId invalide"},
        401: {"description": "Non authentifié"},
        403: {"description": "Jeton qui n&#39;est pas un jeton d&#39;app (&#x60;type&#x60; access)"},
        404: {"model": Error, "description": "Relais inconnu pour ce compte"},
    },
    tags=["relays"],
    summary="Supprime un relais et son état",
    response_model_by_alias=True,
)
async def delete_relay(
    relayId: Annotated[UUID, Field(description="UUID choisi par le relais.")] = Path(..., description="UUID choisi par le relais."),
    token_appToken: TokenModel = Security(
        get_token_appToken
    ),
) -> None:
    if not BaseRelaysApi.subclasses:
        raise HTTPException(status_code=500, detail="Not implemented")
    return await BaseRelaysApi.subclasses[0]().delete_relay(relayId)


@router.put(
    "/v1/relays/{relayId}/miners/{mac}/routes",
    responses={
        204: {"description": "Enregistré"},
        400: {"model": Error, "description": "Requête invalide, clé en double ou réponse de plus de 256 Kio"},
        401: {"description": "Non authentifié"},
        403: {"description": "Jeton de relais sans le scope &#x60;relay:settings&#x60;"},
        404: {"model": Error, "description": "Relais inconnu pour ce compte"},
        413: {"description": "Requête de plus de 2 Mio"},
    },
    tags=["relays"],
    summary="Enregistre les réponses brutes des routes d&#39;un mineur, lues par le relais",
    response_model_by_alias=True,
)
async def put_miner_routes(
    relayId: Annotated[UUID, Field(description="UUID choisi par le relais.")] = Path(..., description="UUID choisi par le relais."),
    mac: Annotated[str, Field(min_length=1, max_length=64, description="Identifiant du mineur, sans tenir compte de la casse.")] = Path(..., description="Identifiant du mineur, sans tenir compte de la casse.", min_length=1, max_length=64),
    routes_upload: RoutesUpload = Body(..., description=""),
    token_publishToken: TokenModel = Security(
        get_token_publishToken
    ),
) -> None:
    """Upsert par (relais, &#x60;mac&#x60;, &#x60;key&#x60;), daté à la réception : les clés absentes de la requête sont conservées. Le service ne lit ni n&#39;interprète les réponses. Le relais doit déjà exister (il a publié son état). Les clés sont uniques dans la requête. Requête de 2 Mio au plus. """
    if not BaseRelaysApi.subclasses:
        raise HTTPException(status_code=500, detail="Not implemented")
    return await BaseRelaysApi.subclasses[0]().put_miner_routes(relayId, mac, routes_upload)
