# coding: utf-8

from typing import ClassVar, Dict, List, Tuple  # noqa: F401

from pydantic import Field
from typing import Any
from typing_extensions import Annotated
from uuid import UUID
from app.models.error import Error
from app.models.relay_state import RelayState
from app.models.routes_upload import RoutesUpload
from app.security_api import get_token_appToken, get_token_publishToken

class BaseRelaysApi:
    subclasses: ClassVar[Tuple] = ()

    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)
        BaseRelaysApi.subclasses = BaseRelaysApi.subclasses + (cls,)
    async def put_relay_state(
        self,
        relayId: Annotated[UUID, Field(description="UUID choisi par le relais.")],
        relay_state: RelayState,
    ) -> None:
        """L&#39;heure de réception est celle du serveur. Les &#x60;mac&#x60; sont normalisées en majuscules et doivent être uniques dans le corps. Au plus 10 relais par compte. """
        ...


    async def delete_relay(
        self,
        relayId: Annotated[UUID, Field(description="UUID choisi par le relais.")],
    ) -> None:
        ...


    async def put_miner_routes(
        self,
        relayId: Annotated[UUID, Field(description="UUID choisi par le relais.")],
        mac: Annotated[str, Field(min_length=1, max_length=64, description="Identifiant du mineur, sans tenir compte de la casse.")],
        routes_upload: RoutesUpload,
    ) -> None:
        """Upsert par (relais, &#x60;mac&#x60;, &#x60;key&#x60;), daté à la réception : les clés absentes de la requête sont conservées. Le service ne lit ni n&#39;interprète les réponses. Le relais doit déjà exister (il a publié son état). Les clés sont uniques dans la requête. Requête de 2 Mio au plus. """
        ...
