"""Règles métier des relais (fonctions pures, sans base de données)."""

from dataclasses import dataclass
from datetime import datetime

from app.exceptions import ValidationError

MAX_RELAYS = 10
# En ligne tant que la dernière publication date d'au plus ce nombre d'intervalles
ONLINE_INTERVALS = 3
MAX_STAT_VALUE = 1e15
STATS_NUMBERS = ("hashrateGhs", "temperatureC", "powerW")


@dataclass(frozen=True)
class RelayRecord:
    relay_id: str
    name: str
    publish_interval_seconds: int
    miners: list[dict]
    received_at: datetime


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
    ages = {r.relay_id: max(0, int((now - r.received_at).total_seconds())) for r in relays}
    online = {r.relay_id: ages[r.relay_id] <= ONLINE_INTERVALS * r.publish_interval_seconds for r in relays}
    miners: dict[str, dict] = {}
    ranks: dict[str, tuple] = {}
    for relay in relays:
        for miner in relay.miners:
            mac = miner["mac"]
            # relais en ligne, puis mineur joignable, puis réception la plus récente (relay_id départage)
            rank = (online[relay.relay_id], miner["reachable"], relay.received_at, relay.relay_id)
            if mac not in ranks or rank > ranks[mac]:
                ranks[mac] = rank
                miners[mac] = {**miner, "relayId": relay.relay_id, "ageSeconds": ages[relay.relay_id]}
    return {
        "relays": [
            {
                "relayId": r.relay_id,
                "name": r.name,
                "online": online[r.relay_id],
                "ageSeconds": ages[r.relay_id],
            }
            for r in sorted(relays, key=lambda r: (r.name, r.relay_id))
        ],
        "miners": [miners[mac] for mac in sorted(miners)],
    }
