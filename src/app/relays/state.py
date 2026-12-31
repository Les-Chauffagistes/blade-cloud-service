"""Règles métier des relais (fonctions pures, sans base de données)."""

from dataclasses import dataclass
from datetime import datetime

from app.exceptions import ValidationError

MAX_RELAYS = 10
# En ligne tant que la dernière publication date d'au plus ce nombre d'intervalles
ONLINE_INTERVALS = 3
MAX_STAT_VALUE = 1e15
MAX_ROUTE_BODY_BYTES = 256 * 1024
STATS_NUMBERS = ("hashrateGhs", "temperatureC", "powerW")


@dataclass(frozen=True)
class RelayRecord:
    relay_id: str
    name: str
    publish_interval_seconds: int
    miners: list[dict]
    received_at: datetime


@dataclass(frozen=True)
class RouteRecord:
    key: str
    status: int
    body: str
    received_at: datetime


def _age(received_at: datetime, now: datetime) -> int:
    return max(0, int((now - received_at).total_seconds()))


def _is_online(relay: RelayRecord, now: datetime) -> bool:
    return _age(relay.received_at, now) <= ONLINE_INTERVALS * relay.publish_interval_seconds


def _rank(relay: RelayRecord, reachable: bool, now: datetime) -> tuple:
    """Le plus grand l'emporte : relais en ligne, puis mineur joignable, puis réception (relay_id départage)."""
    return (_is_online(relay, now), reachable, relay.received_at, relay.relay_id)


def normalize_mac(mac: str) -> str:
    _check_text(mac)
    return mac.upper()


def normalize_routes(routes: list[dict], received_at: datetime) -> list[RouteRecord]:
    """Routes prêtes à être enregistrées : clés uniques, réponses conservées telles quelles."""
    seen: set[str] = set()
    result = []
    for route in routes:
        key, body = route["key"], route["body"]
        _check_text(key)
        if key in seen:
            raise ValidationError("clé en double")
        seen.add(key)
        try:
            size = len(body.encode("utf-8"))
        except UnicodeEncodeError:
            raise ValidationError("texte invalide") from None
        if size > MAX_ROUTE_BODY_BYTES:
            raise ValidationError("réponse de plus de 256 Kio")
        result.append(RouteRecord(key=key, status=route["status"], body=body, received_at=received_at))
    return result


def miner_routes(
    relays: list[RelayRecord], routes: dict[str, list[RouteRecord]], mac: str, now: datetime
) -> dict | None:
    """Routes d'un mineur vues par un seul relais, parmi ceux qui en ont (`routes` : par relay_id)."""
    candidates = []
    for relay in relays:
        if routes.get(relay.relay_id):
            # un mineur absent du dernier état du relais n'est pas joignable par lui
            reachable = any(m["mac"] == mac and m["reachable"] for m in relay.miners)
            candidates.append((_rank(relay, reachable, now), relay, reachable))
    if not candidates:
        return None
    _, relay, reachable = max(candidates, key=lambda c: c[0])
    return {
        "relayId": relay.relay_id,
        "online": _is_online(relay, now),
        "reachable": reachable,
        "ageSeconds": _age(relay.received_at, now),
        "routes": [
            {"key": r.key, "status": r.status, "body": r.body, "ageSeconds": _age(r.received_at, now)}
            for r in sorted(routes[relay.relay_id], key=lambda r: r.key)
        ],
    }


def _check_text(value: str) -> None:
    # Postgres refuse U+0000, et un demi-codet isolé ne s'encode pas en UTF-8
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        raise ValidationError("texte invalide") from None
    if "\x00" in value:
        raise ValidationError("texte invalide")


def normalize_snapshot(name: str, miners: list[dict]) -> list[dict]:
    """Mineurs prêts à être enregistrés : `mac` en majuscules et unique, valeurs stockables."""
    _check_text(name)
    seen: set[str] = set()
    result = []
    for miner in miners:
        for field in ("mac", "os", "name", "ip"):
            _check_text(miner[field])
        mac = miner["mac"].upper()
        if mac in seen:
            raise ValidationError("mac en double")
        seen.add(mac)
        entry = {**miner, "mac": mac}
        stats = miner.get("stats")
        if stats is not None:
            for field in STATS_NUMBERS:
                value = stats.get(field)
                # la comparaison écarte aussi NaN et les infinis, que le parseur JSON accepte
                if value is not None and not (-MAX_STAT_VALUE <= value <= MAX_STAT_VALUE):
                    raise ValidationError(f"{field} hors limites")
            entry["stats"] = {**stats, "powerIsEstimate": bool(stats.get("powerIsEstimate"))}
        result.append(entry)
    return result


def aggregate(relays: list[RelayRecord], now: datetime) -> dict:
    """Vue d'un compte : ses relais, et chaque mineur vu par le relais qui répond pour lui (en ligne, puis joignable, puis le plus récent)."""
    ages = {r.relay_id: _age(r.received_at, now) for r in relays}
    miners: dict[str, dict] = {}
    ranks: dict[str, tuple] = {}
    for relay in relays:
        for miner in relay.miners:
            mac = miner["mac"]
            rank = _rank(relay, miner["reachable"], now)
            if mac not in ranks or rank > ranks[mac]:
                ranks[mac] = rank
                miners[mac] = {**miner, "relayId": relay.relay_id, "ageSeconds": ages[relay.relay_id]}
    return {
        "relays": [
            {
                "relayId": r.relay_id,
                "name": r.name,
                "online": _is_online(r, now),
                "ageSeconds": ages[r.relay_id],
            }
            for r in sorted(relays, key=lambda r: (r.name, r.relay_id))
        ],
        "miners": [miners[mac] for mac in sorted(miners)],
    }
