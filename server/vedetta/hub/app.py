"""Il sito online: pagina di accesso, sessioni e passaggio dei dati tra la dashboard e il programma di casa."""

import asyncio
import contextlib
import json
import time
from collections import defaultdict
from collections.abc import AsyncIterator, Awaitable, Callable
from pathlib import Path
from typing import Annotated, Any
from urllib.parse import urlsplit

from fastapi import Depends, FastAPI, HTTPException, Request, Response, WebSocket
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, StringConstraints

from ..guard import OnlyFromHere
from .accounts import SESSION_MS, Accounts, verify_password
from .homes import Home, HomeAway

COOKIE = "vedetta"
# Codici con cui si chiude un WebSocket. Li conoscono anche link.py e src/live/liveSource.ts.
NOT_ALLOWED = 4401
HOME_AWAY = 4404

# Password sbagliate accettate per lo stesso nome prima di fermarsi un quarto d'ora.
TRIES = 10
TRIES_WINDOW_MS = 15 * 60_000
# Ogni verifica usa 32 MB: più di due insieme potrebbero esaurire la memoria di un server piccolo.
CHECKS_TOGETHER = 2
LARGEST_BODY = 10_000

HEADERS = {
    "Content-Security-Policy": "default-src 'self'; img-src 'self' data:; font-src 'self' data:; object-src 'none'; "
    "base-uri 'none'; form-action 'self'; frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
}


class Login(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]
    password: Annotated[str, StringConstraints(min_length=1, max_length=200)]


class Linking(Login):
    network: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]


class Tries:
    """Le password sbagliate di recente, per nome. Vale anche per i nomi che non esistono, così non si capisce quali ci sono."""

    def __init__(self) -> None:
        self._failed: dict[str, list[int]] = defaultdict(list)

    def exhausted(self, name: str, now: int) -> bool:
        for key in [k for k, times in self._failed.items() if times[-1] <= now - TRIES_WINDOW_MS]:
            del self._failed[key]
        recent = [t for t in self._failed.get(name.lower(), ()) if t > now - TRIES_WINDOW_MS]
        return len(recent) >= TRIES

    def failed(self, name: str, now: int) -> None:
        self._failed[name.lower()].append(now)

    def forget(self, name: str) -> None:
        self._failed.pop(name.lower(), None)


def create_hub(database: Path | str, url: str, pages: Path | None = None, clock: Callable[[], float] = time.time) -> FastAPI:
    """url è l'indirizzo pubblico del sito: le richieste che ne dichiarano un altro vengono rifiutate."""
    address = urlsplit(url)
    secure = address.scheme == "https"
    homes: dict[str, Home] = {}
    tries = Tries()
    checks = asyncio.Semaphore(CHECKS_TOGETHER)

    @contextlib.asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.accounts = Accounts(database)
        yield
        app.state.accounts.close()

    app = FastAPI(title="Vedetta", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)

    @app.middleware("http")
    async def add_headers(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        response = await call_next(request)
        response.headers.update(HEADERS)
        if secure:
            response.headers["Strict-Transport-Security"] = "max-age=31536000"
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    app.add_middleware(OnlyFromHere, hosts=[address.netloc], scheme=address.scheme)

    def now() -> int:
        return int(clock() * 1000)

    def accounts() -> Accounts:
        return app.state.accounts

    async def check(login: Login) -> int:
        """Il numero dell'utente, se nome e password sono giusti."""
        found = accounts().find_user(login.name)
        async with checks:
            # Dentro l'attesa: altrimenti tanti tentativi insieme passerebbero prima che si conti il primo.
            if tries.exhausted(login.name, now()):
                raise HTTPException(429, "Troppi tentativi. Riprova tra un quarto d'ora.")
            right = await asyncio.to_thread(verify_password, login.password, found and found[1])
            if not found or not right:
                tries.failed(login.name, now())
                raise HTTPException(401, "Nome o password non corretti.")
            tries.forget(login.name)
        return found[0]

    async def signed_in(request: Request) -> int:
        user_id = accounts().user_of_session(request.cookies.get(COOKIE), now())
        if user_id is None:
            raise HTTPException(401, "Accesso richiesto.")
        return user_id

    def owns(user_id: int, network_id: str) -> bool:
        return any(n.id == network_id for n in accounts().networks(user_id))

    # ---------- Accesso ----------

    @app.post("/api/login", status_code=204)
    async def login(login: Login, response: Response) -> None:
        token = accounts().open_session(await check(login), now())
        response.set_cookie(COOKIE, token, max_age=SESSION_MS // 1000, httponly=True, secure=secure, samesite="strict")

    @app.post("/api/logout", status_code=204)
    async def logout(request: Request, response: Response) -> None:
        if token := request.cookies.get(COOKIE):
            accounts().close_session(token)
        response.delete_cookie(COOKIE, httponly=True, secure=secure, samesite="strict")

    @app.get("/api/me")
    async def me(user_id: Annotated[int, Depends(signed_in)]) -> dict[str, Any]:
        networks = [{"id": n.id, "name": n.name} for n in accounts().networks(user_id)]
        return {"name": accounts().user_name(user_id), "networks": networks}

    # ---------- Programma di casa ----------

    @app.post("/api/networks")
    async def link(linking: Linking) -> dict[str, str]:
        """Collega una rete all'utente. La chiave si vede solo in questa risposta: la conserva il programma di casa."""
        id_, token = accounts().link_network(await check(linking), linking.network)
        if home := homes.pop(id_, None):
            await _close(home.socket, NOT_ALLOWED)
        return {"id": id_, "token": token}

    @app.websocket("/api/home")
    async def home_socket(socket: WebSocket) -> None:
        await socket.accept()
        token = socket.headers.get("authorization", "").removeprefix("Bearer ")
        network_id = accounts().network_of_token(token)
        if network_id is None:
            await socket.close(NOT_ALLOWED)
            return
        if previous := homes.get(network_id):
            # Capita quando la connessione cade senza che qui si sappia ancora.
            previous.leave()
            await _close(previous.socket, 1012)
        home = homes[network_id] = Home(socket)
        try:
            async for text in socket.iter_text():
                with contextlib.suppress(json.JSONDecodeError):
                    home.receive(json.loads(text))
        finally:
            home.leave()
            if homes.get(network_id) is home:
                del homes[network_id]

    # ---------- Dashboard ----------

    @app.websocket("/api/networks/{network_id}/live")
    async def live(socket: WebSocket, network_id: str) -> None:
        await socket.accept()
        token = socket.cookies.get(COOKIE)

        def allowed() -> bool:
            user_id = accounts().user_of_session(token, now())
            return user_id is not None and owns(user_id, network_id)

        if not allowed():
            await socket.close(NOT_ALLOWED)
            return
        home = homes.get(network_id)
        if home is None:
            await socket.close(HOME_AWAY)
            return
        queue = await home.watch()

        async def push() -> None:
            while (snapshot := await queue.get()) is not None:
                # A ogni invio: uscendo o cambiando password, le pagine ancora aperte smettono subito di ricevere.
                if not allowed():
                    await socket.close(NOT_ALLOWED)
                    return
                await socket.send_json(snapshot)
            await socket.close(HOME_AWAY)

        pushing = asyncio.create_task(push())
        try:
            async for _ in socket.iter_text():
                pass
        finally:
            pushing.cancel()
            await home.stop_watching(queue)

    @app.api_route("/api/networks/{network_id}/{path:path}", methods=["GET", "PATCH", "POST", "DELETE"])
    async def forward(request: Request, network_id: str, path: str, user_id: Annotated[int, Depends(signed_in)]) -> Response:
        """Le stesse richieste che la dashboard farebbe al programma, che le controlla e risponde."""
        if not owns(user_id, network_id) or not (path == "search" or path.startswith("devices/")):
            raise HTTPException(404, "Non trovato")
        raw = b""
        async for chunk in request.stream():
            raw += chunk
            if len(raw) > LARGEST_BODY:
                raise HTTPException(413, "Richiesta troppo grande")
        try:
            body = json.loads(raw) if raw else None
        except ValueError:
            raise HTTPException(422, "Richiesta non valida") from None
        if request.url.query:
            path = f"{path}?{request.url.query}"
        home = homes.get(network_id)
        try:
            if home is None:
                raise HomeAway
            status, answer = await home.ask(request.method, path, body)
        except HomeAway:
            raise HTTPException(503, "Il programma di casa non è collegato") from None
        return JSONResponse(answer, status) if status != 204 else Response(status_code=204)

    if pages:
        app.mount("/", StaticFiles(directory=pages, html=True))
    return app


async def _close(socket: WebSocket, code: int) -> None:
    with contextlib.suppress(RuntimeError):
        await socket.close(code)
