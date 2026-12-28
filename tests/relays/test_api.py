import base64
import hashlib
import hmac
import importlib.util
import json
import time
from dataclasses import replace
from datetime import timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.container import Container, set_container
from app.main import app
from app.relays.state import MAX_RELAYS
from app.relays.store import TooManyRelays
from settings import settings

R1 = "11111111-1111-1111-1111-111111111111"
R2 = "22222222-2222-2222-2222-222222222222"


class MemoryStore:
    def __init__(self):
        self.relays: dict[tuple[str, str], object] = {}

    async def save(self, user_id, record):
        key = (user_id, record.relay_id)
        if key not in self.relays and sum(u == user_id for u, _ in self.relays) >= MAX_RELAYS:
            raise TooManyRelays()
        self.relays[key] = record

    async def list(self, user_id):
        return [r for (u, _), r in self.relays.items() if u == user_id]

    async def delete(self, user_id, relay_id):
        return self.relays.pop((user_id, relay_id), None) is not None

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


def state(*miners, name="Maison", interval=30):
    return {"name": name, "publishIntervalSeconds": interval, "miners": list(miners)}


@pytest.fixture
def store():
    store = MemoryStore()
    set_container(Container(db=None, relay_store=store))
    yield store
    set_container(None)


@pytest.fixture
def client(store):
    # sans `with` : le lifespan (connexion Prisma) n'est pas lancé
    return TestClient(app)


def put(client, relay=R1, body=None, sub="42"):
    return client.put(f"/v1/relays/{relay}/state", headers=relay_auth(sub), json=state() if body is None else body)


def get(client, sub="42"):
    return client.get("/v1/miners", headers=auth(sub)).json()


# --- authentification ---


@pytest.mark.parametrize("headers", [
    {},
    {"Authorization": "n'importe quoi"},
    {"Authorization": token(secret="autre-secret")},
    {"Authorization": token(typ="refresh")},
    {"Authorization": token(exp=time.time() - 10)},
    {"Authorization": token(typ="relay", scope="relay:settings", exp=time.time() - 10)},
    {"Authorization": token(typ="relay", scope="relay:settings", secret="autre-secret")},
    {"Authorization": token(typ="onboarding")},
    {"Authorization": token(alg="none")},
    {"Authorization": token(sub="")},
], ids=["absent", "format", "signature", "type refresh", "expiré", "relais expiré", "relais mal signé", "type onboarding",
        "alg", "sub vide"])
def test_401(client, store, headers):
    assert client.get("/v1/miners", headers=headers).status_code == 401
    assert client.put(f"/v1/relays/{R1}/state", headers=headers, json=state()).status_code == 401
    assert client.delete(f"/v1/relays/{R1}", headers=headers).status_code == 401
    assert store.relays == {}


def test_raw_and_bearer_tokens_accepted(client):
    assert client.get("/v1/miners", headers=auth()).status_code == 200
    assert client.get("/v1/miners", headers={"Authorization": "Bearer " + token()}).status_code == 200


def test_app_token_can_publish(client, store):
    # l'app macOS fait office de relais avec le jeton de l'utilisateur
    assert client.put(f"/v1/relays/{R1}/state", headers=auth(), json=state(miner())).status_code == 204
    assert [m["relayId"] for m in get(client)["miners"]] == [R1]


def test_app_and_relay_tokens_publish_to_the_same_relay(client, store):
    assert client.put(f"/v1/relays/{R1}/state", headers=auth(), json=state(name="app")).status_code == 204
    assert put(client, body=state(name="relais")).status_code == 204
    assert [r["name"] for r in get(client)["relays"]] == ["relais"]


@pytest.mark.parametrize("scope", [None, "", "relay:other", "relay:settings-read", ["relay:settings"]],
                         ids=["absent", "vide", "autre", "préfixe", "liste"])
def test_relay_token_without_scope_is_forbidden_everywhere(client, store, scope):
    headers = auth(typ="relay", scope=scope)
    assert client.put(f"/v1/relays/{R1}/state", headers=headers, json=state()).status_code == 403
    assert client.get("/v1/miners", headers=headers).status_code == 403
    assert client.delete(f"/v1/relays/{R1}", headers=headers).status_code == 403
    assert store.relays == {}


def test_scope_may_list_other_scopes(client):
    headers = auth(typ="relay", scope="profile relay:settings")
    assert client.put(f"/v1/relays/{R1}/state", headers=headers, json=state()).status_code == 204


def test_relay_token_can_neither_read_nor_delete(client, store):
    assert put(client).status_code == 204
    assert client.get("/v1/miners", headers=relay_auth()).status_code == 403
    assert client.delete(f"/v1/relays/{R1}", headers=relay_auth()).status_code == 403
    assert len(store.relays) == 1


def test_forbidden_before_body_validation(client):
    headers = auth(typ="relay")  # sans scope
    assert client.put(f"/v1/relays/{R1}/state", headers=headers, json={"name": ""}).status_code == 403


def test_dev_token_script_is_accepted(client):
    path = Path(__file__).resolve().parents[2] / "scripts" / "dev-token.py"
    spec = importlib.util.spec_from_file_location("dev_token", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    app_headers = {"Authorization": module.make_token("7", settings.jwt_secret)}
    relay_headers = {"Authorization": module.make_token("7", settings.jwt_secret, relay=True)}
    assert client.put(f"/v1/relays/{R1}/state", headers=relay_headers, json=state()).status_code == 204
    assert [r["relayId"] for r in client.get("/v1/miners", headers=app_headers).json()["relays"]] == [R1]


# --- publication et lecture ---


def test_empty(client):
    assert get(client) == {"relays": [], "miners": []}


def test_publish_then_read(client):
    stats = {"hashrateGhs": 1200.5, "temperatureC": 55, "powerW": 18}
    r = put(client, body=state(miner("aa:01", stats=stats), miner("hw-9", reachable=False)))
    assert r.status_code == 204 and r.content == b""
    result = get(client)
    assert result["relays"] == [{"relayId": R1, "name": "Maison", "online": True, "ageSeconds": 0}]
    assert result["miners"] == [
        {**miner("AA:01"), "stats": {**stats, "powerIsEstimate": False}, "relayId": R1, "ageSeconds": 0},
        {**miner("HW-9", reachable=False), "relayId": R1, "ageSeconds": 0},
    ]


def test_publication_replaces_previous_snapshot(client):
    put(client, body=state(miner("AA:01"), miner("AA:02")))
    put(client, body=state(miner("AA:02"), name="Cave"))
    result = get(client)
    assert [m["mac"] for m in result["miners"]] == ["AA:02"]
    assert result["relays"][0]["name"] == "Cave"


@pytest.mark.parametrize("age, online", [(89, True), (90, True), (91, False)])
def test_online_up_to_three_intervals(client, store, age, online):
    put(client, body=state(miner(), interval=30))
    store.age("42", R1, age)
    result = get(client)
    assert result["relays"][0]["online"] is online
    # les mineurs d'un relais hors ligne restent renvoyés
    assert result["miners"][0]["ageSeconds"] == age


# R1 est toujours le plus ancien : chaque critère doit l'emporter sur la récence
@pytest.mark.parametrize("r1_age, r1_reachable, r2_age, r2_reachable, winner", [
    (20, True, 0, True, R2),
    (20, True, 0, False, R1),
    (20, False, 0, False, R2),
    (20, False, 100, True, R1),
    (20, True, 100, True, R1),
    (200, True, 100, True, R2),
    (200, False, 100, True, R2),
    (200, True, 100, False, R1),
], ids=["les deux répondent : le plus récent", "joignable avant récent", "aucun joignable : le plus récent",
        "en ligne avant joignable", "en ligne", "tous hors ligne : le plus récent",
        "tous hors ligne : joignable", "tous hors ligne : joignable avant récent"])
def test_same_mac_on_two_relays(client, store, r1_age, r1_reachable, r2_age, r2_reachable, winner):
    put(client, R1, state(miner("AA:01", reachable=r1_reachable), name="un"))
    put(client, R2, state(miner("aa:01", reachable=r2_reachable), name="deux"))
    store.age("42", R1, r1_age)
    store.age("42", R2, r2_age)
    result = get(client)
    assert [m["relayId"] for m in result["miners"]] == [winner]
    assert len(result["relays"]) == 2


def test_offline_relay_more_recent_does_not_mask_online_one(client, store):
    # un relais à intervalle court peut être hors ligne tout en ayant publié plus récemment
    put(client, R1, state(miner("AA:01"), name="lent", interval=300))
    put(client, R2, state(miner("AA:01"), name="rapide", interval=5))
    store.age("42", R1, 100)
    store.age("42", R2, 60)
    assert get(client)["miners"][0]["relayId"] == R1


def test_accounts_with_same_relay_id_are_isolated(client):
    put(client, body=state(miner("AA:01")), sub="1")
    assert get(client, "2") == {"relays": [], "miners": []}
    assert client.delete(f"/v1/relays/{R1}", headers=auth("2")).status_code == 404
    put(client, body=state(miner("BB:01")), sub="2")
    assert [m["mac"] for m in get(client, "1")["miners"]] == ["AA:01"]
    assert [m["mac"] for m in get(client, "2")["miners"]] == ["BB:01"]


def test_relay_id_is_case_insensitive(client):
    relay = "abcdefab-cdef-abcd-efab-cdefabcdefab"
    put(client, relay.upper())
    put(client, relay)
    assert [r["relayId"] for r in get(client)["relays"]] == [relay]
    assert client.delete(f"/v1/relays/{relay.upper()}", headers=auth()).status_code == 204


# --- suppression ---


def test_delete(client):
    put(client, body=state(miner()))
    assert client.delete(f"/v1/relays/{R1}", headers=auth()).status_code == 204
    assert get(client) == {"relays": [], "miners": []}
    r = client.delete(f"/v1/relays/{R1}", headers=auth())
    assert r.status_code == 404 and r.json() == {"error": "relais inconnu"}


# --- limites et erreurs ---


def relay_id(n):
    return f"00000000-0000-0000-0000-{n:012d}"


def test_ten_relays_maximum(client, store):
    for n in range(MAX_RELAYS):
        assert put(client, relay_id(n)).status_code == 204
    r = put(client, relay_id(MAX_RELAYS))
    assert r.status_code == 400 and "error" in r.json()
    assert len(store.relays) == MAX_RELAYS
    assert put(client, relay_id(0)).status_code == 204  # mise à jour toujours possible
    assert put(client, relay_id(MAX_RELAYS), sub="autre").status_code == 204


@pytest.mark.parametrize("body", [
    state(miner("AA:01"), miner("aa:01")),
    state(*[miner(f"AA:{n}") for n in range(101)]),
    state(name=""),
    state(name="x" * 65),
    state(name="a\x00b"),
    state(interval=4),
    state(interval=301),
    state(interval="30"),
    state(miner(mac="")),
    state(miner(name="x" * 256)),
    state(miner(name="\x00")),
    state(miner(reachable="oui")),
    state(miner(stats={"hashrateGhs": -1})),
    state(miner(stats={"powerW": -1})),
    {"name": "x", "publishIntervalSeconds": 30},
    [],
], ids=["mac double", "101 mineurs", "nom vide", "nom long", "nom nul", "intervalle court", "intervalle long",
        "chaîne", "mac vide", "nom mineur long", "nom mineur nul", "reachable", "hashrate", "puissance",
        "sans mineurs", "liste"])
def test_400_and_nothing_stored(client, store, body):
    r = put(client, body=body)
    assert r.status_code == 400 and "error" in r.json()
    assert store.relays == {}


@pytest.mark.parametrize("raw", [
    b"{",
    b"",
    b'{"name":"x","publishIntervalSeconds":30,"miners":[{"mac":"A","os":"o","name":"","ip":"","reachable":true,"stats":{"temperatureC":NaN}}]}',
    b'{"name":"x","publishIntervalSeconds":30,"miners":[{"mac":"A","os":"o","name":"","ip":"","reachable":true,"stats":{"hashrateGhs":Infinity}}]}',
    b'{"name":"\\ud800","publishIntervalSeconds":30,"miners":[]}',
], ids=["json", "vide", "NaN", "infini", "surrogate"])
def test_400_on_raw_bodies(client, store, raw):
    r = client.put(f"/v1/relays/{R1}/state", headers={**relay_auth(), "Content-Type": "application/json"}, content=raw)
    assert r.status_code == 400 and "error" in r.json()
    assert store.relays == {}


def test_400_on_invalid_relay_id(client):
    assert put(client, "pas-un-uuid").status_code == 400
    assert client.delete("/v1/relays/pas-un-uuid", headers=auth()).status_code == 400


def test_413_with_and_without_content_length(client, store):
    r = put(client, body={**state(), "padding": "y" * (256 * 1024)})
    assert r.status_code == 413 and "error" in r.json()

    def chunks():
        yield b'{"padding": "'
        yield b"y" * (256 * 1024 + 10)
        yield b'"}'

    r = client.put(f"/v1/relays/{R1}/state", headers={**relay_auth(), "Content-Type": "application/json"}, content=chunks())
    assert r.status_code == 413
    assert store.relays == {}


def test_full_snapshot_fits_in_body_limit(client):
    miners = [miner(f"AA:{n:03d}".ljust(64, "0"), name="é" * 255, ip="i" * 255,
                    stats={"hashrateGhs": 1.5, "temperatureC": 1.5, "powerW": 1.5, "powerIsEstimate": True})
              for n in range(100)]
    assert put(client, body=state(*miners)).status_code == 204
