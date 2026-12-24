"""Il collegamento con il server online, per vedere la rete anche da fuori casa.

È sempre il programma di casa a chiamare: sul modem non serve aprire niente. I dati partono solo mentre
qualcuno, dopo l'accesso, tiene aperta la dashboard.
"""

import asyncio
import contextlib
import json
import logging
from collections.abc import Coroutine
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx
import websockets
from fastapi import FastAPI

from .hub.app import NOT_ALLOWED
from .service import Service

log = logging.getLogger("vedetta")

RETRY_MIN_S, RETRY_MAX_S = 2, 60


class LinkRefused(Exception):
    pass


@dataclass(frozen=True, slots=True)
class HubLink:
    url: str
    token: str

    @classmethod
    def load(cls, path: Path) -> "HubLink | None":
        return cls(**json.loads(path.read_text("utf-8"))) if path.exists() else None

    def save(self, path: Path) -> None:
        path.write_text(json.dumps(asdict(self)), "utf-8")


def clean_url(url: str) -> str:
    """Solo schema e indirizzo. Fuori da questo computer serve https: la password non deve viaggiare in chiaro."""
    address = urlsplit(url if "://" in url else f"https://{url}")
    if address.scheme != "https" and address.hostname not in ("127.0.0.1", "localhost"):
        raise LinkRefused("L'indirizzo deve cominciare con https://")
    return f"{address.scheme}://{address.netloc}"


def link(url: str, name: str, password: str, network: str) -> HubLink:
    """Scambia nome e password con una chiave che vale solo per questa rete. La password non viene conservata."""
    try:
        answer = httpx.post(
            f"{url}/api/networks", json={"name": name, "password": password, "network": network}, headers={"Origin": url}, timeout=20,
        )
    except httpx.HTTPError as problem:
        raise LinkRefused(f"Non riesco a raggiungere {url}.") from problem
    if answer.status_code in (401, 429):
        raise LinkRefused(answer.json()["detail"])
    if answer.status_code != 200:
        raise LinkRefused(f"{url} ha risposto {answer.status_code}: è l'indirizzo giusto?")
    return HubLink(url, answer.json()["token"])


async def keep_linked(service: Service, app: FastAPI, host: str, hub: HubLink) -> None:
    """Resta collegato al server finché il programma è acceso. host è l'indirizzo della dashboard di casa."""
    address = f"ws{hub.url.removeprefix('http')}/api/home"
    # Le richieste da fuori passano dalla stessa porta della dashboard di casa, con gli stessi controlli.
    local = httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url=f"http://{host}/api/", headers={"Origin": f"http://{host}"})
    wait = RETRY_MIN_S
    async with local:
        while True:
            try:
                async with websockets.connect(address, origin=hub.url, additional_headers={"Authorization": f"Bearer {hub.token}"}) as socket:
                    wait = RETRY_MIN_S
                    await _serve(service, local, socket)
            except websockets.ConnectionClosed as closed:
                if closed.rcvd and closed.rcvd.code == NOT_ALLOWED:
                    log.warning("Il collegamento con %s non vale più. Rifallo con --hub %s", hub.url, hub.url)
                    return
            except (OSError, TimeoutError, websockets.WebSocketException) as problem:
                log.debug("Collegamento con %s non riuscito: %s", hub.url, problem)
            await asyncio.sleep(wait)
            wait = min(wait * 2, RETRY_MAX_S)


async def _serve(service: Service, local: httpx.AsyncClient, socket: websockets.ClientConnection) -> None:
    watched = asyncio.Event()
    snapshots = service.listen()

    async def send_snapshots() -> None:
        while True:
            await watched.wait()
            snapshot = await snapshots.get()
            if watched.is_set():
                await socket.send(json.dumps({"snapshot": snapshot}))

    async def answer(question: dict[str, Any]) -> None:
        response = await local.request(question["method"], question["path"], json=question["body"])
        body = response.json() if response.content else None
        await socket.send(json.dumps({"id": question["id"], "status": response.status_code, "body": body}))

    tasks = {asyncio.create_task(_quietly(send_snapshots()))}
    try:
        # Se la connessione cade, l'errore esce da qui.
        async for text in socket:
            message = json.loads(text)
            if "watching" not in message:
                task = asyncio.create_task(_quietly(answer(message)))
                tasks.add(task)
                task.add_done_callback(tasks.discard)
            elif message["watching"]:
                watched.set()
                # Chi ha appena aperto la dashboard non aspetta il prossimo giro.
                await socket.send(json.dumps({"snapshot": service.snapshot()}))
            else:
                watched.clear()
    finally:
        for task in tasks:
            task.cancel()
        service.stop_listening(snapshots)


async def _quietly(sending: Coroutine[Any, Any, None]) -> None:
    """Una risposta non riuscita non deve chiudere il collegamento. Se è già chiuso, se ne accorge chi legge."""
    with contextlib.suppress(websockets.ConnectionClosed):
        try:
            await sending
        except (httpx.HTTPError, KeyError, ValueError):
            log.exception("Richiesta da fuori casa non riuscita")
