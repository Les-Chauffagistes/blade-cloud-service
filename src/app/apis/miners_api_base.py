# coding: utf-8

from typing import ClassVar, Dict, List, Tuple  # noqa: F401

from pydantic import Field
from typing import Any
from typing_extensions import Annotated
from app.models.error import Error
from app.models.miner_routes import MinerRoutes
from app.models.miners_state import MinersState
from app.security_api import get_token_appToken

class BaseMinersApi:
    subclasses: ClassVar[Tuple] = ()

    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)
        BaseMinersApi.subclasses = BaseMinersApi.subclasses + (cls,)
    async def get_miner_routes(
        self,
        mac: Annotated[str, Field(min_length=1, max_length=64, description="Identifiant du mineur, sans tenir compte de la casse.")],
    ) -> MinerRoutes:
        """Parmi les relais du compte qui ont des routes pour cette &#x60;mac&#x60;, un seul est retenu, avec le même classement que &#x60;GET /v1/miners&#x60; : en ligne, puis mineur joignable, puis publication d&#39;état la plus récente. &#x60;online&#x60;, &#x60;reachable&#x60; et &#x60;ageSeconds&#x60; décrivent ce relais ; chaque route a son propre &#x60;ageSeconds&#x60;. """
        ...


    async def get_miners(
        self,
    ) -> MinersState:
        """Un relais est en ligne si sa dernière publication date d&#39;au plus 3 × &#x60;publishIntervalSeconds&#x60;. Si plusieurs relais signalent la même &#x60;mac&#x60;, l&#39;entrée retenue est, dans l&#39;ordre : celle d&#39;un relais en ligne, puis celle où le mineur est joignable (&#x60;reachable&#x60;), puis la réception la plus récente. Les mineurs d&#39;un relais hors ligne sont renvoyés (&#x60;ageSeconds&#x60; indique leur ancienneté). """
        ...
