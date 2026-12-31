from collections.abc import Callable

from fastapi import HTTPException, Security
from fastapi.security.api_key import APIKeyHeader

from app.auth import can_publish, current_user_id, is_app_token, payload_from_header
from app.models.extra_models import TokenModel
from settings import settings


# Les schémas de openapi.yaml lisent le même en-tête : seul le jeton accepté change.
api_key_header = APIKeyHeader(name="Authorization", auto_error=False)


def _authorize(authorization: str | None, allowed: Callable[[dict], bool]) -> TokenModel:
    payload = payload_from_header(authorization, settings.jwt_secret)
    if not allowed(payload):
        raise HTTPException(status_code=403, detail="Token not allowed for this operation")
    current_user_id.set(payload["sub"])
    return TokenModel(sub=payload["sub"])


async def get_token_appToken(authorization: str | None = Security(api_key_header)) -> TokenModel:
    return _authorize(authorization, is_app_token)


async def get_token_publishToken(authorization: str | None = Security(api_key_header)) -> TokenModel:
    return _authorize(authorization, can_publish)
