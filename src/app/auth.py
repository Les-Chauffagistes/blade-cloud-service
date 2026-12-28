import base64
import binascii
import hashlib
import hmac
import json
import time
from contextvars import ContextVar

from fastapi import HTTPException


# Le générateur ne transmet pas le token aux méthodes de impl/ : la dépendance de sécurité (async, donc dans la
# tâche de la requête) pose le compte ici, et les classes de impl/ le relisent.
current_user_id: ContextVar[str] = ContextVar("current_user_id")


class InvalidToken(Exception):
    pass


def _b64url(data: str) -> bytes:
    try:
        return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4))
    except (binascii.Error, ValueError):
        raise InvalidToken("encodage") from None


# Types de jetons de la plateforme que ce service connaît ; tout autre type (onboarding, consentement...) est refusé
ACCESS_TOKEN = "access"
RELAY_TOKEN = "relay"
RELAY_SCOPE = "relay:settings"


def decode_token(token: str, secret: str, now: float | None = None) -> dict:
    parts = token.split(".")
    if len(parts) != 3:
        raise InvalidToken("format")
    try:
        header = json.loads(_b64url(parts[0]))
        payload = json.loads(_b64url(parts[1]))
    except ValueError:
        raise InvalidToken("json") from None
    if not isinstance(header, dict) or header.get("alg") != "HS256" or not isinstance(payload, dict):
        raise InvalidToken("algorithme")
    expected = hmac.new(secret.encode(), f"{parts[0]}.{parts[1]}".encode(), hashlib.sha256).digest()
    if not hmac.compare_digest(expected, _b64url(parts[2])):
        raise InvalidToken("signature")
    if payload.get("type") not in (ACCESS_TOKEN, RELAY_TOKEN):
        raise InvalidToken("type")
    exp = payload.get("exp")
    if not isinstance(exp, (int, float)) or isinstance(exp, bool) or exp <= (time.time() if now is None else now):
        raise InvalidToken("expiré")
    sub = payload.get("sub")
    if not isinstance(sub, str) or not sub:
        raise InvalidToken("sub")
    return payload


def payload_from_header(authorization: str | None, secret: str) -> dict:
    """Contenu du jeton authentifié, ou HTTPException 401. Le droit d'utiliser la route se vérifie ensuite."""
    if not authorization:
        raise HTTPException(status_code=401, detail="Missing Authorization header")
    token = authorization[7:] if authorization[:7].lower() == "bearer " else authorization
    try:
        return decode_token(token.strip(), secret)
    except InvalidToken:
        raise HTTPException(status_code=401, detail="Invalid token") from None


def is_app_token(payload: dict) -> bool:
    return payload["type"] == ACCESS_TOKEN


def is_relay_token(payload: dict) -> bool:
    scope = payload.get("scope")
    return payload["type"] == RELAY_TOKEN and isinstance(scope, str) and RELAY_SCOPE in scope.split()


def can_publish(payload: dict) -> bool:
    # l'app macOS fait elle-même office de relais avec le jeton de l'utilisateur
    return is_app_token(payload) or is_relay_token(payload)
