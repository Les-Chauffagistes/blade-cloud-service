import logging
from dataclasses import replace
from datetime import timedelta

import pytest

from tests_support import INFO, R1, R2, auth, miner, relay_auth, route, state


def put_routes(client, *routes, relay=R1, mac="AA:01", sub="42", headers=None):
    return client.put(f"/v1/relays/{relay}/miners/{mac}/routes", headers=headers or relay_auth(sub),
                      json={"routes": list(routes)})


def get_routes(client, mac="AA:01", sub="42"):
    return client.get(f"/v1/miners/{mac}/routes", headers=auth(sub))


def publish(client, relay=R1, sub="42", **miner_fields):
    r = client.put(f"/v1/relays/{relay}/state", headers=relay_auth(sub), json=state(miner(**miner_fields)))
    assert r.status_code == 204


def test_record_then_replay_verbatim(client):
    publish(client)
    raw = '{ "a":1,\n "é": "\u20ac" }\x00'
    assert put_routes(client, route(body=raw), route("TCP summary", 500, "")).status_code == 204
    result = get_routes(client).json()
    assert result == {"relayId": R1, "online": True, "reachable": True, "ageSeconds": 0, "routes": [
        {"key": INFO, "status": 200, "body": raw, "ageSeconds": 0},
        {"key": "TCP summary", "status": 500, "body": "", "ageSeconds": 0},
    ]}


def test_upsert_keeps_other_keys_and_refreshes_age(client, store):
    publish(client)
    put_routes(client, route("A", body="1"), route("B", body="2"))
    for key, record in store.routes[("42", R1, "AA:01")].items():
        store.routes[("42", R1, "AA:01")][key] = replace(record, received_at=record.received_at - timedelta(seconds=50))
    put_routes(client, route("B", body="3"))
    routes = get_routes(client).json()["routes"]
    assert [(r["key"], r["body"], r["ageSeconds"]) for r in routes] == [("A", "1", 50), ("B", "3", 0)]


def test_mac_is_case_insensitive(client):
    publish(client, mac="aa:bb")
    assert put_routes(client, route(), mac="Aa:bB").status_code == 204
    assert get_routes(client, "aa:BB").status_code == 200


def test_app_token_can_record(client):
    publish(client)
    assert put_routes(client, route(), headers=auth()).status_code == 204


def test_tokens(client, store):
    publish(client)
    assert client.get("/v1/miners/AA:01/routes", headers=relay_auth()).status_code == 403
    assert put_routes(client, route(), headers=auth(typ="relay")).status_code == 403
    assert client.get("/v1/miners/AA:01/routes").status_code == 401
    assert client.put(f"/v1/relays/{R1}/miners/AA:01/routes", json={"routes": []}).status_code == 401
    assert store.routes == {}


def test_404_unknown_relay_and_no_routes(client, store):
    r = put_routes(client, route())
    assert r.status_code == 404 and r.json() == {"error": "relais inconnu"}
    publish(client)
    r = get_routes(client)
    assert r.status_code == 404 and "error" in r.json()


def test_accounts_are_isolated(client):
    publish(client, sub="1")
    put_routes(client, route(), sub="1")
    assert get_routes(client, sub="2").status_code == 404
    assert put_routes(client, route(body="x"), sub="2").status_code == 404
    publish(client, sub="2")
    put_routes(client, route(body="deux"), sub="2")
    assert get_routes(client, sub="1").json()["routes"][0]["body"] == "{}"
    assert get_routes(client, sub="2").json()["routes"][0]["body"] == "deux"


def test_deleting_the_relay_deletes_its_routes(client):
    publish(client)
    put_routes(client, route())
    assert client.delete(f"/v1/relays/{R1}", headers=auth()).status_code == 204
    publish(client)
    assert get_routes(client).status_code == 404


@pytest.mark.parametrize("r1_age, r1_reachable, r2_age, r2_reachable, winner", [
    (20, True, 0, True, R2),
    (20, True, 0, False, R1),
    (20, False, 100, True, R1),
    (200, True, 100, False, R1),
], ids=["le plus récent", "joignable avant récent", "en ligne avant joignable", "hors ligne : joignable"])
def test_one_relay_is_chosen_like_get_miners(client, store, r1_age, r1_reachable, r2_age, r2_reachable, winner):
    for relay, reachable, age in ((R1, r1_reachable, r1_age), (R2, r2_reachable, r2_age)):
        publish(client, relay, reachable=reachable)
        put_routes(client, route(body=relay), relay=relay)
        store.age("42", relay, age)
    result = get_routes(client).json()
    assert result["relayId"] == winner and [r["body"] for r in result["routes"]] == [winner]
    assert client.get("/v1/miners", headers=auth()).json()["miners"][0]["relayId"] == winner


def test_only_relays_holding_routes_are_candidates(client):
    publish(client, R1, reachable=False)
    put_routes(client, route(), relay=R1)
    publish(client, R2)
    assert get_routes(client).json()["relayId"] == R1


def test_miner_gone_from_the_state_is_unreachable(client):
    publish(client)
    put_routes(client, route())
    client.put(f"/v1/relays/{R1}/state", headers=relay_auth(), json=state())
    result = get_routes(client).json()
    assert result["reachable"] is False and len(result["routes"]) == 1


@pytest.mark.parametrize("routes", [
    [route(key="")],
    [route(key="k" * 2049)],
    [route(key="a\x00")],
    [route(status=99)],
    [route(status=600)],
    [route(status="200")],
    [route(body=None)],
    [route(body="x" * (256 * 1024 + 1))],
    [route(body="é" * (128 * 1024 + 1))],
    [route(), route()],
    [route(str(n)) for n in range(65)],
], ids=["clé vide", "clé longue", "clé nulle", "status bas", "status haut", "status chaîne", "sans réponse",
        "réponse longue", "réponse longue en octets", "clé en double", "65 routes"])
def test_400_and_nothing_stored(client, store, routes):
    publish(client)
    r = put_routes(client, *routes)
    assert r.status_code == 400 and "error" in r.json()
    assert store.routes == {}


def test_400_on_long_mac_and_bad_relay_id(client):
    assert put_routes(client, route(), mac="A" * 65).status_code == 400
    assert put_routes(client, route(), relay="x").status_code == 400
    assert get_routes(client, "A" * 65).status_code == 400


def test_limits_accepted(client):
    publish(client)
    assert put_routes(client, *[route(str(n)) for n in range(64)]).status_code == 204
    assert put_routes(client, route(key="k" * 2048, body="x" * (256 * 1024))).status_code == 204


def test_request_limit_is_2_mib_only_for_this_route(client, store):
    publish(client)
    big = [route(str(n), body="x" * (200 * 1024)) for n in range(9)]
    assert put_routes(client, *big).status_code == 204
    r = put_routes(client, *[route(str(n), body="y" * (256 * 1024)) for n in range(10, 19)])
    assert r.status_code == 413 and "2048 Kio" in r.json()["error"]
    assert len(store.routes[("42", R1, "AA:01")]) == 9
    r = client.put(f"/v1/relays/{R1}/state", headers=relay_auth(), json={**state(), "padding": "y" * (256 * 1024)})
    assert r.status_code == 413


def test_bodies_are_never_logged(client, caplog):
    caplog.set_level(logging.DEBUG)
    publish(client)
    put_routes(client, route(body="SECRET-BRUT"))
    put_routes(client, route(body="SECRET-BRUT", status=1000))
    get_routes(client)
    assert "SECRET-BRUT" not in caplog.text
    assert logging.getLogger("prisma.engine._http").getEffectiveLevel() >= logging.INFO
