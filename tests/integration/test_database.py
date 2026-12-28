"""Intégration : vrai Postgres (testcontainers), migrations Prisma appliquées, lifespan réel. Nécessite Docker."""

import os
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from testcontainers.community.postgres import PostgresContainer

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def database_url():
    with PostgresContainer("postgres:16-alpine", driver=None) as postgres:
        url = postgres.get_connection_url()
        subprocess.run(
            [str(Path(sys.executable).parent / "prisma"), "migrate", "deploy"],
            check=True,
            cwd=ROOT,
            env={**os.environ, "DATABASE_URL": url},
        )
        yield url


def test_lifespan_connects_prisma_and_health_is_ok(database_url, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", database_url)
    from app.main import app

    with TestClient(app) as client:
        assert client.get("/health").status_code == 200


def test_relays_on_real_database(database_url, monkeypatch):
    """Vrai store Prisma : remplacement, isolation des comptes, suppression, et limite sous écritures simultanées."""
    from concurrent.futures import ThreadPoolExecutor

    monkeypatch.setenv("DATABASE_URL", database_url)
    from app.main import app
    from settings import settings

    def auth(sub):
        return {"Authorization": _token(settings.jwt_secret, sub)}

    def relay_auth(sub):
        return {"Authorization": _token(settings.jwt_secret, sub, type="relay", scope="relay:settings")}

    def relay(n):
        return f"00000000-0000-0000-0000-{n:012d}"

    miner = {"mac": "aa:01", "os": "AxeOS", "name": "Salon", "ip": "10.0.0.2", "reachable": True,
             "stats": {"hashrateGhs": 500.5}}
    body = {"name": "Maison", "publishIntervalSeconds": 30, "miners": [miner]}
    with TestClient(app) as client:
        def put(n, sub="7", json=body):
            return client.put(f"/v1/relays/{relay(n)}/state", headers=relay_auth(sub), json=json)

        assert client.get("/v1/miners", headers=auth("7")).json() == {"relays": [], "miners": []}
        assert put(0).status_code == 204
        assert put(0, json={**body, "name": "Cave"}).status_code == 204
        read = client.get("/v1/miners", headers=auth("7")).json()
        assert [r["name"] for r in read["relays"]] == ["Cave"] and read["relays"][0]["online"]
        assert read["miners"][0]["mac"] == "AA:01"
        assert read["miners"][0]["stats"] == {"hashrateGhs": 500.5, "powerIsEstimate": False}
        assert client.get("/v1/miners", headers=auth("8")).json() == {"relays": [], "miners": []}
        assert client.delete(f"/v1/relays/{relay(0)}", headers=auth("8")).status_code == 404
        assert client.delete(f"/v1/relays/{relay(0)}", headers=auth("7")).status_code == 204

        # réponses brutes : octets conservés, upsert, cascade, écritures simultanées de la même clé
        assert put(1).status_code == 204
        url = f"/v1/relays/{relay(1)}/miners/aa:01/routes"
        raw = 'é€ "brut" \n\x00'
        long_key = "GET /" + "é" * 2000

        def put_routes(*routes, sub="7"):
            return client.put(url, headers=relay_auth(sub), json={"routes": [
                {"key": k, "status": 200, "body": b} for k, b in routes]})

        assert put_routes(("a", raw), (long_key, "1")).status_code == 204
        assert put_routes((long_key, "2")).status_code == 204
        with ThreadPoolExecutor(max_workers=8) as pool:
            assert set(pool.map(lambda _: put_routes(("c", "3")).status_code, range(8))) == {204}
        replay = client.get("/v1/miners/AA:01/routes", headers=auth("7")).json()
        assert {r["key"]: r["body"] for r in replay["routes"]} == {"a": raw, "c": "3", long_key: "2"}
        assert put_routes(("a", "x"), sub="8").status_code == 404
        assert client.get("/v1/miners/AA:01/routes", headers=auth("8")).status_code == 404
        assert client.delete(f"/v1/relays/{relay(1)}", headers=auth("7")).status_code == 204
        assert put(1).status_code == 204
        assert client.get("/v1/miners/AA:01/routes", headers=auth("7")).status_code == 404

        with ThreadPoolExecutor(max_workers=15) as pool:
            codes = sorted(pool.map(lambda n: put(n, "9").status_code, range(15)))
        assert codes == [204] * 10 + [400] * 5
        assert len(client.get("/v1/miners", headers=auth("9")).json()["relays"]) == 10


def _token(secret: str, sub: str, **claims) -> str:
    import base64
    import hashlib
    import hmac
    import json
    import time

    def b64(data: bytes) -> str:
        return base64.urlsafe_b64encode(data).rstrip(b"=").decode()

    head = b64(json.dumps({"alg": "HS256", "typ": "JWT"}).encode())
    body = b64(json.dumps({"sub": sub, "type": "access", "exp": time.time() + 600, **claims}).encode())
    sig = hmac.new(secret.encode(), f"{head}.{body}".encode(), hashlib.sha256).digest()
    return f"{head}.{body}.{b64(sig)}"
