#!/usr/bin/env python3
"""DEV UNIQUEMENT : jeton longue durée signé avec dev/jwt_secret, pour tester en local.

    python3 scripts/dev-token.py <userId> [jours]            jeton d'app (tout)
    python3 scripts/dev-token.py --relay <userId> [jours]    jeton de relais (publication seulement)

Durée : 365 jours par défaut (les vrais jetons de l'auth-service durent 15 minutes).
N'est accepté que par un service démarré avec ce secret de dev. N'est pas embarqué dans l'image Docker
(le Dockerfile ne copie que src/ et prisma/, et .dockerignore exclut scripts/ et dev/).
"""

import argparse
import base64
import hashlib
import hmac
import json
import time
from pathlib import Path

SECRET_FILE = Path(__file__).resolve().parent.parent / "dev" / "jwt_secret"


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def make_token(user_id: str, secret: str, days: int = 365, *, relay: bool = False) -> str:
    now = int(time.time())
    header = _b64(json.dumps({"alg": "HS256", "typ": "JWT"}).encode())
    claims = {"sub": user_id, "type": "access", "iat": now, "exp": now + days * 86400}
    if relay:
        # mêmes claims que create_relay_token de l'auth-service
        claims |= {"type": "relay", "client_id": "chauffagistes-relay", "scope": "relay:settings"}
    payload = _b64(json.dumps(claims).encode())
    signature = hmac.new(secret.encode(), f"{header}.{payload}".encode(), hashlib.sha256).digest()
    return f"{header}.{payload}.{_b64(signature)}"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--relay", action="store_true", help="jeton de relais au lieu d'un jeton d'app")
    parser.add_argument("user_id")
    parser.add_argument("days", nargs="?", type=int, default=365)
    args = parser.parse_args()
    # rstrip : comme $(cat ...) dans docker-entrypoint.sh
    print(make_token(args.user_id, SECRET_FILE.read_text().rstrip("\n"), args.days, relay=args.relay))
