"""Chi può fare richieste: solo le pagine della dashboard stessa."""

from collections.abc import Iterable

from starlette.responses import Response
from starlette.types import ASGIApp, Receive, Scope, Send


class OnlyFromHere:
    """Accetta solo richieste della dashboard stessa.

    Il programma di casa ascolta soltanto su questo computer, ma ogni sito aperto nel browser può provare a contattarlo:
    senza questo controllo potrebbe leggere l'elenco dei dispositivi o cambiarlo. Nel server online impedisce agli altri
    siti di usare l'accesso di chi è già entrato.
    """

    def __init__(self, app: ASGIApp, hosts: Iterable[str], scheme: str = "http"):
        self.app = app
        self.hosts = {h.encode() for h in hosts}
        self.origins = {f"{scheme}://".encode() + h for h in self.hosts}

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
