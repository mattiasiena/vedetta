"""La porta verso la dashboard: pagine, stato in tempo reale, storico e modifiche."""

import asyncio
import contextlib
from collections.abc import AsyncIterator, Callable, Iterable
from pathlib import Path
from typing import Annotated, Any

from fastapi import FastAPI, HTTPException, Request, Response, WebSocket
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, StringConstraints, field_validator
from starlette.types import ASGIApp, Receive, Scope, Send

from .model import FIXED, KINDS, Link, Range
from .service import Refused, Service


class Change(BaseModel):
    """Contano solo i campi presenti nella richiesta: i valori predefiniti non si usano mai."""

    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)] = ""
    kind: str = ""
    tag: Annotated[str, StringConstraints(strip_whitespace=True, max_length=24)] | None = None
    via: str = ""
    link: Link = None
    watched: bool = False

    @field_validator("kind")
    @classmethod
    def _choosable_kind(cls, kind: str) -> str:
        if kind not in KINDS or kind in FIXED:
            raise ValueError("tipo non valido")
        return kind

    @field_validator("tag")
    @classmethod
    def _no_empty_tag(cls, tag: str | None) -> str | None:
        return tag or None


class OnlyFromHere:
    """Accetta solo richieste della dashboard stessa.

    Il programma ascolta soltanto su questo computer, ma ogni sito aperto nel browser può provare a contattarlo:
    senza questo controllo potrebbe leggere l'elenco dei dispositivi di casa o cambiarlo.
    """

    def __init__(self, app: ASGIApp, hosts: Iterable[str]):
        self.app = app
        self.hosts = {h.encode() for h in hosts}
        self.origins = {b"http://" + h for h in self.hosts}

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] in ("http", "websocket"):
            headers = dict(scope["headers"])
            origin = headers.get(b"origin")
            # I browser dichiarano sempre l'origine nei WebSocket e nelle modifiche, non quando aprono una pagina.
            must_declare = scope["type"] == "websocket" or scope["method"] not in ("GET", "HEAD")
            trusted = origin in self.origins if origin or must_declare else True
            if headers.get(b"host") not in self.hosts or not trusted:
                if scope["type"] == "websocket":
                    await send({"type": "websocket.close", "code": 1008})
                else:
                    await Response("Richiesta rifiutata", 403)(scope, receive, send)
                return
        await self.app(scope, receive, send)


def create_app(make_service: Callable[[], Service], hosts: Iterable[str], pages: Path | None = None) -> FastAPI:
    @contextlib.asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        # Il database va aperto nello stesso thread che lo usa.
        app.state.service = service = make_service()
        running = asyncio.create_task(service.run())
        try:
            yield
        finally:
            running.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await running
            service.close()

    app = FastAPI(title="Vedetta", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(OnlyFromHere, hosts=hosts)

    def service_with(request: Request, device_id: str) -> Service:
        service: Service = request.app.state.service
        if device_id not in service.monitor.devices:
            raise HTTPException(404, "Dispositivo sconosciuto")
        return service

    @app.websocket("/api/live")
    async def live(socket: WebSocket) -> None:
        service: Service = socket.app.state.service
        await socket.accept()
        queue = service.listen()

        async def push() -> None:
            while True:
                await socket.send_json(await queue.get())

        pushing = asyncio.create_task(push())
        try:
            # La dashboard non manda niente: serve solo ad accorgersi di quando se ne va.
            async for _ in socket.iter_text():
                pass
        finally:
            pushing.cancel()
            service.stop_listening(queue)

    @app.get("/api/devices/{device_id}/history")
    async def history(request: Request, device_id: str, range: Range) -> list[dict[str, Any]]:
        return service_with(request, device_id).read_history(device_id, range)

    @app.patch("/api/devices/{device_id}", status_code=204)
    async def change(request: Request, device_id: str, change: Change) -> None:
        service_with(request, device_id).change(device_id, change.model_dump(exclude_unset=True))

    @app.delete("/api/devices/{device_id}", status_code=204)
    async def forget(request: Request, device_id: str) -> None:
        service_with(request, device_id).forget(device_id)

    @app.post("/api/devices/{device_id}/wake", status_code=204)
    async def wake(request: Request, device_id: str) -> None:
        await service_with(request, device_id).wake(device_id)

    @app.post("/api/search", status_code=204)
    async def search(request: Request) -> None:
        request.app.state.service.search()

    @app.exception_handler(Refused)
    async def refused(request: Request, reason: Refused) -> JSONResponse:
        return JSONResponse({"detail": str(reason)}, 409)

    if pages:
        app.mount("/", StaticFiles(directory=pages, html=True))
    return app
