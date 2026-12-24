"""Le case collegate in questo momento. I loro dati passano soltanto: qui non se ne conserva nessuno."""

import asyncio
import contextlib
import itertools
from typing import Any

from fastapi import WebSocket

ANSWER_WAIT_S = 15


class HomeAway(Exception):
    """Il programma di casa non è collegato o non ha risposto in tempo."""


class Home:
    """Un programma di casa e le dashboard che lo stanno guardando."""

    def __init__(self, socket: WebSocket):
        self.socket = socket
        self.viewers: set[asyncio.Queue[Any]] = set()
        self._questions: dict[int, asyncio.Future[dict[str, Any]]] = {}
        self._numbers = itertools.count(1)

    async def ask(self, method: str, path: str, body: Any) -> tuple[int, Any]:
        """Gira una richiesta della dashboard al programma di casa e ne aspetta la risposta."""
        number = next(self._numbers)
        answer = self._questions[number] = asyncio.get_running_loop().create_future()
        try:
            await self.socket.send_json({"id": number, "method": method, "path": path, "body": body})
            async with asyncio.timeout(ANSWER_WAIT_S):
                reply = await answer
            return int(reply["status"]), reply.get("body")
        except (TimeoutError, RuntimeError, KeyError, ValueError) as problem:
            raise HomeAway from problem
        finally:
            del self._questions[number]

    async def watch(self) -> asyncio.Queue[Any]:
        """Lo stato della rete, dal prossimo in poi. None vuol dire che la casa si è scollegata."""
        queue: asyncio.Queue[Any] = asyncio.Queue(1)
        self.viewers.add(queue)
        with contextlib.suppress(RuntimeError):
            # Anche se qualcuno guardava già: così chi arriva riceve subito uno stato.
            await self.socket.send_json({"watching": True})
        return queue

    async def stop_watching(self, queue: asyncio.Queue[Any]) -> None:
        self.viewers.discard(queue)
        if not self.viewers:
            with contextlib.suppress(RuntimeError):
                await self.socket.send_json({"watching": False})

    def receive(self, message: Any) -> None:
        if not isinstance(message, dict):
            return
        if "snapshot" in message:
            self._publish(message["snapshot"])
        elif (answer := self._questions.get(message.get("id", 0))) and not answer.done():
            answer.set_result(message)

    def leave(self) -> None:
        self._publish(None)
        for answer in self._questions.values():
            if not answer.done():
                answer.set_exception(HomeAway())

    def _publish(self, snapshot: Any) -> None:
        # Al massimo lo stato più recente: chi è lento a leggere salta quelli vecchi.
        for queue in self.viewers:
            if queue.full():
                queue.get_nowait()
            queue.put_nowait(snapshot)
