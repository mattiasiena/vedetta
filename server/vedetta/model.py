"""I dati scambiati con la dashboard. Gli stessi nomi, in camelCase, sono in src/model/network.ts."""

from dataclasses import asdict, dataclass
from typing import Any, Literal

Status = Literal["online", "degraded", "offline", "unreachable"]
Cause = Literal["latency", "loss"]
EventKind = Literal["new", "recognised", "down", "up", "degraded", "recovered", "left", "back"]
Range = Literal["10m", "1h", "24h"]
Link = Literal["wired", "wifi"] | None

KINDS = (
    "internet", "router", "switch", "ap", "nas", "server", "desktop", "laptop", "phone", "tv",
    "printer", "camera", "thermostat", "speaker", "vacuum", "unknown",
)
# Internet e il router ci sono sempre: non si spostano, non cambiano tipo e non si dimenticano.
FIXED = ("internet", "router")
# Gli apparati a cui si collegano gli altri.
CARRIERS = ("router", "switch", "ap")


@dataclass(slots=True)
class Identity:
    id: str
    ip: str
    name: str | None = None
    hostname: str | None = None
    mac: str | None = None
    vendor: str | None = None
    kind: str = "unknown"
    via: str | None = None
    link: Link = None
    tag: str | None = None
    known: bool = True
    watched: bool = False


@dataclass(slots=True)
class Device(Identity):
    status: Status = "online"
    cause: Cause | None = None
    since: int = 0
    first_seen: int = 0
    rtt: float | None = None
    silent: bool = False
    web: str | None = None
    loss: float = 0.0


@dataclass(slots=True)
class Event:
    id: int
    at: int
    device_id: str
    kind: EventKind
    cause: Cause | None = None
    isolated: int | None = None
    lasted_ms: int | None = None


def to_json(item: Device | Event) -> dict[str, Any]:
    fields = asdict(item)
    if isinstance(item, Event):
        # I campi facoltativi degli eventi mancano del tutto quando non servono.
        fields = {k: v for k, v in fields.items() if v is not None}
    return {_camel(k): v for k, v in fields.items()}


def _camel(name: str) -> str:
    first, *rest = name.split("_")
    return first + "".join(word.capitalize() for word in rest)
