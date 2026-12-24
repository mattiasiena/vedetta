"""Trasforma i ping in stati e avvisi.

Le stesse regole sono in src/sim/monitor.ts, per la demo. shared/monitor-cases.json le verifica in entrambi.
"""

from collections import deque
from collections.abc import Iterable
from dataclasses import asdict, dataclass, field
from typing import Any

from .model import Cause, Device, Event, EventKind, Identity, Status

# Ping persi di fila prima di dire che un dispositivo non risponde: uno solo può capitare.
DOWN_AFTER = 3
# Risposte di fila prima di dire che è tornato.
UP_AFTER = 2
# Tornato l'apparato da cui passa, quanti ping si aspettano prima di dare per spento anche lui.
REJOIN_AFTER = 10

# Ping recenti su cui si misurano perdite e lentezza.
WINDOW = 20
LATENCY_WINDOW = 7
LOSS_LIMIT = 0.2
# Lento vuol dire più di quattro volte il suo solito, e comunque oltre 30 ms.
SLOW_FACTOR = 4
SLOW_MIN_MS = 30
# Per tornare normale deve scendere ben sotto il limite, così lo stato non va avanti e indietro.
BACK_TO_NORMAL = 0.6

EVENTS_KEPT = 200


@dataclass(slots=True)
class Ping:
    identity: Identity
    rtt: float | None
    # Vero se c'è anche senza aver risposto al ping.
    silent: bool = False


@dataclass(slots=True)
class _Track:
    lost: int = 0
    ok: int = 0
    recent: deque[float | None] = field(default_factory=lambda: deque(maxlen=WINDOW))
    # Latenza abituale, imparata mentre tutto va bene.
    usual: float | None = None


def is_up(status: Status) -> bool:
    return status in ("online", "degraded")


class Monitor:
    def __init__(self, left_after: int = DOWN_AFTER, devices: Iterable[Device] = (), events: Iterable[Event] = ()):
        """left_after: ping persi di fila prima di dire che un dispositivo non sorvegliato è uscito."""
        self.left_after = left_after
        self.devices: dict[str, Device] = {d.id: d for d in devices}
        # Dal più recente al più vecchio.
        self.events: deque[Event] = deque(events, maxlen=EVENTS_KEPT)
        self._tracks: dict[str, _Track] = {id_: _Track() for id_ in self.devices}
        self._next_event_id = max((e.id for e in self.events), default=0) + 1

    def observe(self, at: int, pings: Iterable[Ping]) -> None:
        # Prima chi sta a monte: se è lui il guasto, chi sta a valle va dichiarato isolato e non spento.
        pings = list(pings)
        via = {p.identity.id: p.identity.via for p in pings} | {d.id: d.via for d in self.devices.values()}

        def depth(id_: str | None) -> int:
            return 0 if id_ is None else 1 + depth(via.get(id_))

        for ping in sorted(pings, key=lambda p: depth(p.identity.id)):
            self._update(at, ping)

    def lost_in_a_row(self, id_: str) -> int:
        track = self._tracks.get(id_)
        return track.lost if track else 0

    def change(self, id_: str, change: dict[str, Any], at: int) -> None:
        device = self.devices[id_]
        for field_name, value in change.items():
            setattr(device, field_name, value)
        if not device.watched and device.status == "degraded":
            # Chi non è sorvegliato non viene più giudicato: non deve restare segnato come lento.
            device.status, device.cause = "online", None
        if "name" in change and not device.known:
            device.known = True
            self._emit(at, id_, "recognised")

    def forget(self, id_: str) -> None:
        gone = self.devices.pop(id_)
        del self._tracks[id_]
        # Chi passava da lui ora passa da dove passava lui.
        for device in self.devices.values():
            if device.via == id_:
                device.via = gone.via
        self.events = deque((e for e in self.events if e.device_id != id_), maxlen=EVENTS_KEPT)

    def _update(self, at: int, ping: Ping) -> None:
        id_, rtt, silent = ping.identity.id, ping.rtt, ping.silent
        here = rtt is not None or silent
        device = self.devices.get(id_)
        if device is None:
            if not here:
                return
            known_fields: dict[str, Any] = asdict(ping.identity)
            device = self.devices[id_] = Device(**known_fields, since=at, first_seen=at)
            self._tracks[id_] = _Track()
            if not device.known:
                self._emit(at, id_, "new")

        track = self._tracks[id_]
        if not silent:
            track.recent.append(rtt)
        if here:
            track.ok, track.lost = track.ok + 1, 0
        else:
            track.lost, track.ok = track.lost + 1, 0
        device.rtt = rtt
        if here:
            device.silent = silent

        upstream = self._upstream(device)
        cut = any(not is_up(d.status) for d in upstream)

        if not here and is_up(device.status):
            if cut:
                self._set(at, device, "unreachable")
            elif track.lost >= (DOWN_AFTER if device.watched else self.left_after) and not any(
                self._tracks[d.id].lost for d in upstream
            ):
                # Se anche chi sta a monte sta perdendo ping si aspetta: forse il guasto è il suo.
                self._go_down(at, device)
        elif not here and device.status == "unreachable":
            if cut:
                track.lost = 0
            elif track.lost >= REJOIN_AFTER:
                self._go_down(at, device)
        elif here and not is_up(device.status) and track.ok >= UP_AFTER:
            if device.status == "offline":
                self._emit(at, id_, "up" if device.watched else "back", lasted_ms=at - device.since)
            self._set(at, device, "online")
            last = [] if device.silent else list(track.recent)[-UP_AFTER:]
            track.recent.clear()
            track.recent.extend(last)

        device.loss = 0.0 if device.silent or not track.recent else sum(r is None for r in track.recent) / len(track.recent)
        if is_up(device.status) and device.watched and not device.silent:
            self._judge_quality(at, device, track)

    def _judge_quality(self, at: int, device: Device, track: _Track) -> None:
        answers = [r for r in track.recent if r is not None][-LATENCY_WINDOW:]
        if len(answers) < LATENCY_WINDOW:
            return
        typical = sorted(answers)[LATENCY_WINDOW // 2]
        if track.usual is None:
            track.usual = typical

        slow_limit = max(SLOW_MIN_MS, track.usual * SLOW_FACTOR)
        if device.status == "online":
            cause: Cause | None = None
            if typical > slow_limit:
                cause = "latency"
            elif len(track.recent) == WINDOW and device.loss >= LOSS_LIMIT:
                cause = "loss"
            if cause:
                self._set(at, device, "degraded", cause)
                self._emit(at, device.id, "degraded", cause=cause)
            else:
                track.usual += (typical - track.usual) * 0.01
        elif typical < slow_limit * BACK_TO_NORMAL and device.loss < LOSS_LIMIT / 2:
            self._emit(at, device.id, "recovered", lasted_ms=at - device.since)
            self._set(at, device, "online")

    def _go_down(self, at: int, device: Device) -> None:
        isolated = sum(is_up(d.status) and device in self._upstream(d) for d in self.devices.values())
        self._set(at, device, "offline")
        self._emit(at, device.id, "down" if device.watched else "left", isolated=isolated or None)

    @staticmethod
    def _set(at: int, device: Device, status: Status, cause: Cause | None = None) -> None:
        device.status, device.cause, device.since = status, cause, at

    def _upstream(self, device: Device) -> list[Device]:
        """Gli apparati da attraversare per arrivare al dispositivo, dal più vicino a lui."""
        path: list[Device] = []
        via = device.via
        while via and (hop := self.devices.get(via)):
            path.append(hop)
            via = hop.via
        return path

    def _emit(self, at: int, device_id: str, kind: EventKind, **more: Any) -> None:
        self.events.appendleft(Event(self._next_event_id, at, device_id, kind, **more))
        self._next_event_id += 1
