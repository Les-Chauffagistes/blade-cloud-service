# coding: utf-8

from typing import ClassVar, Dict, List, Tuple  # noqa: F401

from typing import Any
from app.models.miners_state import MinersState
from app.security_api import get_token_appToken

class BaseMinersApi:
    subclasses: ClassVar[Tuple] = ()

    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)
        BaseMinersApi.subclasses = BaseMinersApi.subclasses + (cls,)
    async def get_miners(
        self,
    ) -> MinersState:
        """Un relais est en ligne si sa dernière publication date d&#39;au plus 3 × &#x60;publishIntervalSeconds&#x60;. Si plusieurs relais signalent la même &#x60;mac&#x60;, l&#39;entrée retenue est, dans l&#39;ordre : celle d&#39;un relais en ligne, puis celle où le mineur est joignable (&#x60;reachable&#x60;), puis la réception la plus récente. Les mineurs d&#39;un relais hors ligne sont renvoyés (&#x60;ageSeconds&#x60; indique leur ancienneté). """
        ...
