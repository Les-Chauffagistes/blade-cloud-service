"""Aides partagées par les tests d'API des relais (stockage en mémoire, jetons, corps de requête)."""

import base64
import hashlib
import hmac
import json
import time
from dataclasses import replace
from datetime import timedelta

from app.relays.state import MAX_RELAYS
from app.relays.store import TooManyRelays
from settings import settings

R1 = "11111111-1111-1111-1111-111111111111"
R2 = "22222222-2222-2222-2222-222222222222"


class MemoryStore:
    def __init__(self):
        self.relays: dict[tuple[str, str], object] = {}
        self.routes: dict[tuple[str, str, str], dict] = {}

    async def save(self, user_id, record):
        key = (user_id, record.relay_id)
        if key not in self.relays and sum(u == user_id for u, _ in self.relays) >= MAX_RELAYS:
            raise TooManyRelays()
        self.relays[key] = record

    async def list_relays(self, user_id):
        return [r for (u, _), r in self.relays.items() if u == user_id]

    async def delete(self, user_id, relay_id):
        self.routes = {k: v for k, v in self.routes.items() if k[:2] != (user_id, relay_id)}
        return self.relays.pop((user_id, relay_id), None) is not None

    async def delete_account(self, user_id):
        self.relays = {k: v for k, v in self.relays.items() if k[0] != user_id}
        self.routes = {k: v for k, v in self.routes.items() if k[0] != user_id}

    async def save_routes(self, user_id, relay_id, mac, routes):
        if (user_id, relay_id) not in self.relays:
            return False
        self.routes.setdefault((user_id, relay_id, mac), {}).update({r.key: r for r in routes})
        return True

    async def get_routes(self, user_id, mac):
        return {r: list(v.values()) for (u, r, m), v in self.routes.items() if u == user_id and m == mac}

    def age(self, user_id, relay_id, seconds):
        record = self.relays[(user_id, relay_id)]
        self.relays[(user_id, relay_id)] = replace(record, received_at=record.received_at - timedelta(seconds=seconds))


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def token(sub="42", *, secret=None, typ="access", exp=None, alg="HS256", scope=None):
    header = _b64(json.dumps({"alg": alg, "typ": "JWT"}).encode())
    claims = {"sub": sub, "type": typ, "exp": exp if exp is not None else time.time() + 600}
    if scope is not None:
        claims["scope"] = scope
    payload = _b64(json.dumps(claims).encode())
    sig = hmac.new((secret or settings.jwt_secret).encode(), f"{header}.{payload}".encode(), hashlib.sha256).digest()
    return f"{header}.{payload}.{_b64(sig)}"


def auth(sub="42", **kw):
    return {"Authorization": token(sub, **kw)}


def relay_auth(sub="42", **kw):
    return auth(sub, typ="relay", scope="relay:settings", **kw)


def miner(mac="AA:01", name="Salon", **extra):
    return {"mac": mac, "os": "AxeOS", "name": name, "ip": "192.168.1.10", "reachable": True, **extra}


INFO = "GET /api/system/info"


def route(key=INFO, status=200, body="{}"):
    return {"key": key, "status": status, "body": body}


def state(*miners, name="Maison", interval=30):
    return {"name": name, "publishIntervalSeconds": interval, "miners": list(miners)}
