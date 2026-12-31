# blade-cloud-service

Service cloud du relais Blade : un relais installé chez l'utilisateur lit ses mineurs sur le réseau local et publie
leur état ici ; l'app Blade le lit à distance. FastAPI + Prisma (Postgres), routes et modèles générés depuis
`openapi.yaml`. Les instructions à distance ne sont pas encore implémentées.

## API

Les routes `/v1` attendent un JWT de la plateforme (HS256) dans `Authorization`, brut (`Bearer ` toléré). Deux types
de jetons, émis par l'auth-service :

- **jeton d'app** (`type` "access") : lecture, suppression et publication (l'app macOS fait elle-même office de
  relais avec le jeton de l'utilisateur connecté) ;
- **jeton de relais** (`type` "relay", `scope` contenant `relay:settings`) : publication seulement.

Jeton absent, invalide, expiré ou d'un autre type : 401. Jeton valide mais sans droit sur la route : 403. Les données
sont cloisonnées par compte (`sub`) : les deux jetons d'un même compte voient les mêmes.

| Route | Jeton | Rôle |
|---|---|---|
| `PUT /v1/relays/{relayId}/state` | app ou relais | Le relais publie l'instantané complet de ses mineurs (remplace le précédent) : 204 |
| `PUT /v1/relays/{relayId}/miners/{mac}/routes` | app ou relais | Le relais enregistre les réponses brutes de l'API d'un mineur : 204, 404 si le relais est inconnu |
| `GET /v1/miners/{mac}/routes` | app | L'app les relit, pour les rejouer : 200, 404 s'il n'y en a pas |
| `GET /v1/miners` | app | Relais (en ligne ou non) et mineurs du compte : 200 |
| `DELETE /v1/relays/{relayId}` | app | Oublie un relais : 204, 404 s'il est inconnu du compte |

- L'heure retenue est celle de réception par le serveur, jamais celle du relais.
- En ligne : dernière publication âgée d'au plus 3 × `publishIntervalSeconds`. Les mineurs d'un relais hors ligne
  restent renvoyés, avec leur `ageSeconds`.
- Même `mac` chez plusieurs relais d'un compte, le relais qui répond l'emporte : relais en ligne d'abord, puis mineur
  joignable, puis publication la plus récente.
- `relayId` est renvoyé en minuscules (comparer sans tenir compte de la casse), `mac` en majuscules.
- Limites : 10 relais par compte et 100 mineurs par relais (400), corps de 256 Kio (413).
- Réponses brutes : `{"routes":[{"key","status","body"}]}`, jamais lues ni journalisées. Upsert par (relais, `mac`,
  `key`), les clés non renvoyées sont conservées. Au plus 64 routes par requête, `key` de 2048 caractères, `body` de
  256 Kio (400), requête de 2 Mio (413). La relecture ne retient qu'un relais, avec le même classement que
  `GET /v1/miners`. Supprimer un relais supprime ses réponses.

## Essayer en local avec un relais

Le port 8000 est pris par blade-sync-service. `PIP_EXTRA_INDEX_URL` est requis pour construire l'image (index privé, VPN).

### Avec des jetons de dev (sans auth-service)

```
APP_PORT=8001 DB_PORT=5439 docker compose up -d --build
APP_TOKEN=$(python3 scripts/dev-token.py 1)               # compte "1"
RELAY_TOKEN=$(python3 scripts/dev-token.py --relay 1)     # relais du même compte
curl -s -H "Authorization: $APP_TOKEN" http://localhost:8001/v1/miners
```

`scripts/dev-token.py` signe avec `dev/jwt_secret` (secret de dev, le même que blade-sync-service).

### Avec un auth-service local

Le service doit vérifier les jetons avec le même secret que l'auth-service : la valeur `JWT_SECRET` du `.env` de
`auth-service back`. La commande ci-dessous la lit au lancement et la passe par la surcharge
`docker-compose.local-auth.yaml`, sans l'écrire dans le dépôt ni l'afficher :

```
AUTH_JWT_SECRET="$(sed -n 's/^JWT_SECRET=//p' '../auth-service back/.env' | tr -d '"\r' | tr -d "'")" \
APP_PORT=8001 DB_PORT=5439 \
docker compose -f docker-compose.yaml -f docker-compose.local-auth.yaml up -d --build
```

Les jetons de `scripts/dev-token.py` sont alors refusés (401). Pour y revenir, relancer sans la surcharge.
Sans Docker (uvicorn), mettre cette valeur dans la variable d'environnement `JWT_SECRET`.

Arrêt : `docker compose down`.

## Développement

```
make install      # venv, dépendances, vendor/chauff-cmn.yaml, client Prisma (VPN : index privé)
make db           # Postgres 16 local seul (docker compose) + migrations
cp .env.example .env
PYTHONPATH=src uv run uvicorn app.main:app --reload
docker compose up --build   # ou l'app complète en Docker (même image, entrypoint et migrations qu'en prod) sur :8000
make test         # les tests d'intégration lancent un Postgres via Docker
make generate     # régénère src/app/apis et src/app/models depuis openapi.yaml
make lock         # recompile requirements.txt (avec hashes) depuis requirements.in
```

Plusieurs services peuvent tourner en local : les ports de l'hôte se changent avec `APP_PORT` et `DB_PORT`
(`DB_PORT=5439 APP_PORT=8001 docker compose up --build`). Le mot de passe de dev est dans `dev/db_password`.

## Conventions

- `openapi.yaml` est la source de vérité. `src/app/apis` et `src/app/models` sont générés, ne pas les modifier.
- Le code écrit à la main est dans `src/app/impl/` (une classe par tag, qui hérite de `Base<Tag>Api`),
  `main.py`, `container.py` et `exceptions.py` (ignorés par le générateur).
- Les services (client Prisma, clients externes) sont construits dans le `lifespan` de `main.py`
  et exposés via `get_container()`.
- Les secrets viennent de `/run/secrets` (Swarm) via `docker-entrypoint.sh`, qui applique aussi
  `prisma migrate deploy` avant de lancer l'application.
