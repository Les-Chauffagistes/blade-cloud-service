import importlib
import logging
import pkgutil
from contextlib import asynccontextmanager

from chauff_cmn.logging import configure
from chauff_cmn.logging.asgi import RequestLoggingMiddleware
from chauff_cmn.tracing import setup_tracing, shutdown_tracing
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from prisma import Prisma

from app import apis
from app.container import Container, set_container
from app.errors import BodyLimitMiddleware, install_error_handlers
from app.exceptions import NotFoundError
from app.relays.deletion import build_deletion_consumer
from app.relays.store import PrismaRelayStore
from settings import settings

SERVICE_NAME = "blade-cloud-service"

# intercept_stdlib : le code (et uvicorn...) logge via la stdlib, redirigée vers le JSON de chauff-cmn
configure(service=SERVICE_NAME, level=settings.log_level, intercept_stdlib=True)
setup_tracing(SERVICE_NAME)
# En DEBUG, le client Prisma journalise le contenu de ses requêtes, donc les données des relais
logging.getLogger("prisma").setLevel(logging.INFO)


@asynccontextmanager
async def lifespan(_: FastAPI):
    db = Prisma()
    await db.connect()
    store = PrismaRelayStore(db)
    set_container(Container(db=db, relay_store=store))
    deletions = build_deletion_consumer(store)
    if deletions:
        deletions.start()
    try:
        yield
    finally:
        if deletions:
            await deletions.stop()
        set_container(None)
        await db.disconnect()
        shutdown_tracing()


# Le titre, la description et la version viennent de openapi.yaml (à garder synchronisés)
app = FastAPI(
    title="blade-cloud-service",
    description="Relais Blade, état des mineurs publié par les relais et lu à distance par l'app",
    version="1.0.0",
    lifespan=lifespan,
)

# /health (healthcheck Docker) n'est ni loggué ni tracé.
app.add_middleware(RequestLoggingMiddleware, exclude_paths=["/health"])
app.add_middleware(BodyLimitMiddleware)
install_error_handlers(app)


@app.exception_handler(NotFoundError)
async def not_found_handler(_: Request, exc: NotFoundError):
    return JSONResponse(status_code=404, content={"error": exc.message})


# Un router par tag est généré dans apis/<tag>_api.py : on les inclut tous, pour qu'un nouveau tag
# dans openapi.yaml soit pris en compte sans modifier ce fichier (ignoré par le générateur).
for _, name, _ in pkgutil.iter_modules(apis.__path__, apis.__name__ + "."):
    if not name.endswith("_base"):
        app.include_router(importlib.import_module(name).router)
