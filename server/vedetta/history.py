"""Le misure di ogni dispositivo, riassunte in intervalli: più indietro si guarda, più sono larghi."""

from collections import defaultdict, deque
from dataclasses import dataclass
from typing import Any

from .model import Range

MINUTE = 60_000
# Periodo coperto e larghezza degli intervalli, come RANGES in src/model/network.ts.
RANGES: dict[Range, tuple[int, int]] = {
    "10m": (10 * MINUTE, 2_000),
    "1h": (60 * MINUTE, 30_000),
    "24h": (24 * 60 * MINUTE, 10 * MINUTE),
}
# I dieci minuti restano solo in memoria: scriverli vorrebbe dire usare il disco di continuo.
SAVED: tuple[Range, ...] = ("1h", "24h")


@dataclass(slots=True)
class Bucket:
    at: int
    sum: float = 0.0
    min: float | None = None
    max: float | None = None
    sent: int = 0
    lost: int = 0

    def add(self, rtt: float | None) -> None:
        self.sent += 1
        if rtt is None:
            self.lost += 1
            return
        self.sum += rtt
        self.min = rtt if self.min is None else min(self.min, rtt)
        self.max = rtt if self.max is None else max(self.max, rtt)

    def to_json(self) -> dict[str, Any]:
        answered = self.sent - self.lost
        return {
            "at": self.at, "avg": self.sum / answered if answered else None,
            "min": self.min, "max": self.max, "sent": self.sent, "lost": self.lost,
        }


class History:
    def __init__(self) -> None:
        self._buckets: dict[tuple[str, Range], deque[Bucket]] = defaultdict(deque)
        self._changed: set[tuple[str, Range]] = set()

    def load(self, device_id: str, range_: Range, bucket: Bucket) -> None:
        self._buckets[device_id, range_].append(bucket)

    def add(self, device_id: str, at: int, rtt: float | None) -> None:
        for range_, (span, width) in RANGES.items():
            buckets = self._buckets[device_id, range_]
            start = at // width * width
            if not buckets or buckets[-1].at != start:
                buckets.append(Bucket(start))
                while buckets[0].at < start - span:
                    buckets.popleft()
            buckets[-1].add(rtt)
            if range_ in SAVED:
                self._changed.add((device_id, range_))

    def forget(self, device_id: str) -> None:
        for range_ in RANGES:
            self._buckets.pop((device_id, range_), None)
            self._changed.discard((device_id, range_))

    def read(self, device_id: str, range_: Range, now: int) -> list[dict[str, Any]]:
        span, _ = RANGES[range_]
        return [b.to_json() for b in self._buckets.get((device_id, range_), ()) if b.at >= now - span]

    def take_unsaved(self, since: int) -> list[tuple[str, Range, Bucket]]:
        """Gli intervalli cambiati dall'ultima volta, cioè quelli che finiscono dopo since."""
        rows = [
            (device_id, range_, bucket)
            for device_id, range_ in self._changed
            for bucket in self._buckets[device_id, range_]
            if bucket.at + RANGES[range_][1] > since
        ]
        self._changed.clear()
        return rows
