import re

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.exceptions import ValidationError

MAX_BODY_BYTES = 256 * 1024
# Les réponses brutes des mineurs arrivent groupées, et l'échappement JSON les allonge
MAX_ROUTES_BODY_BYTES = 2 * 1024 * 1024
_ROUTES_PATH = re.compile(r"/v1/relays/[^/]+/miners/[^/]+/routes")


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(ValidationError)
    async def validation_handler(_: Request, exc: ValidationError):
        return JSONResponse(status_code=400, content={"error": exc.message})

    # FastAPI répond 422 par défaut ; le contrat prévoit 400 pour toute requête invalide.
    # Le message ne reprend que l'emplacement et la règle, jamais la valeur reçue.
    @app.exception_handler(RequestValidationError)
    async def request_validation_handler(_: Request, exc: RequestValidationError):
        first = exc.errors()[0] if exc.errors() else {}
        where = ".".join(str(p) for p in first.get("loc", ()) if p != "body")
        return JSONResponse(status_code=400, content={"error": f"requête invalide : {where} {first.get('msg', '')}".strip()})


class _BodyTooLarge(Exception):
    pass


class BodyLimitMiddleware:
    """413 au-delà de `limit` octets de corps (Content-Length, ou décompte en flux sans Content-Length)."""

    def __init__(self, app: ASGIApp, limit: int = MAX_BODY_BYTES):
        self.app = app
        self.limit = limit

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        limit = MAX_ROUTES_BODY_BYTES if _ROUTES_PATH.fullmatch(scope["path"]) else self.limit
        declared = dict(scope["headers"]).get(b"content-length")
        if declared is not None and declared.isdigit() and int(declared) > limit:
            await self._reject(scope, receive, send, limit)
            return

        received = 0
        exceeded = False

        async def counting_receive() -> Message:
            nonlocal received, exceeded
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit:
                    exceeded = True
                    raise _BodyTooLarge()
            return message

        async def guarded_send(message: Message) -> None:
            if not exceeded:  # FastAPI transforme l'exception de lecture en 400 : on remplace sa réponse par le 413
                await send(message)

        try:
            await self.app(scope, counting_receive, guarded_send)
        except _BodyTooLarge:
            pass
        if exceeded:
            await self._reject(scope, receive, send, limit)

    @staticmethod
    async def _reject(scope: Scope, receive: Receive, send: Send, limit: int) -> None:
        response = JSONResponse(status_code=413, content={"error": f"corps trop volumineux ({limit // 1024} Kio maximum)"})
        await response(scope, receive, send)
