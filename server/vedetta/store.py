"""Il database: dispositivi, eventi e storico sopravvivono a un riavvio. Un file per ogni rete."""

import sqlite3
from collections.abc import Iterable
from dataclasses import astuple, fields
from pathlib import Path

from .history import RANGES, SAVED, Bucket, History
from .model import Device, Event, Range

VERSION = 2
SCHEMA = """
CREATE TABLE device (
    id TEXT PRIMARY KEY, ip TEXT NOT NULL, name TEXT, hostname TEXT, mac TEXT, vendor TEXT, kind TEXT NOT NULL,
    via TEXT, link TEXT, known INTEGER NOT NULL, watched INTEGER NOT NULL, status TEXT NOT NULL, cause TEXT,
    since INTEGER NOT NULL, first_seen INTEGER NOT NULL, silent INTEGER NOT NULL, tag TEXT, web TEXT
);
CREATE TABLE event (
    id INTEGER PRIMARY KEY, at INTEGER NOT NULL, device_id TEXT NOT NULL, kind TEXT NOT NULL,
    cause TEXT, isolated INTEGER, lasted_ms INTEGER
);
CREATE TABLE bucket (
    device_id TEXT NOT NULL, range TEXT NOT NULL, at INTEGER NOT NULL,
    sum REAL NOT NULL, min REAL, max REAL, sent INTEGER NOT NULL, lost INTEGER NOT NULL,
    PRIMARY KEY (device_id, range, at)
) WITHOUT ROWID;
-- Una riga sola, scritta quando finisce la prima ricerca.
CREATE TABLE first_sweep (at INTEGER NOT NULL);
"""
# Come portare alla versione successiva un database già pieno.
UPGRADES = {
    1: """
    ALTER TABLE device ADD COLUMN tag TEXT;
    ALTER TABLE device ADD COLUMN web TEXT;
    CREATE TABLE first_sweep (at INTEGER NOT NULL);
    INSERT INTO first_sweep SELECT min(first_seen) FROM device HAVING count(*) > 0;
    """,
}
# rtt e loss cambiano a ogni ping e valgono solo sul momento: non si salvano.
DEVICE_COLUMNS = [f.name for f in fields(Device) if f.name not in ("rtt", "loss")]
EVENT_COLUMNS = [f.name for f in fields(Event)]


class Store:
    def __init__(self, path: Path | str):
        self._db = sqlite3.connect(path)
        self._db.row_factory = sqlite3.Row
        self._db.execute("PRAGMA journal_mode = WAL")
        self._db.execute("PRAGMA synchronous = NORMAL")
        version = self._db.execute("PRAGMA user_version").fetchone()[0]
        if version == 0:
            self._db.executescript(f"BEGIN; {SCHEMA} PRAGMA user_version = {VERSION}; COMMIT;")
        elif version > VERSION:
            raise RuntimeError(f"Il database {path} è di una versione più recente di Vedetta ({version}, questa arriva a {VERSION}).")
        else:
            for old in range(version, VERSION):
                self._db.executescript(f"BEGIN; {UPGRADES[old]} PRAGMA user_version = {old + 1}; COMMIT;")
        self._saved: dict[str, tuple] = {}
        self._last_event_id = self._db.execute("SELECT coalesce(max(id), 0) FROM event").fetchone()[0]

    def devices(self) -> list[Device]:
        found = []
        for row in self._db.execute(f"SELECT {', '.join(DEVICE_COLUMNS)} FROM device ORDER BY first_seen, rowid"):
            values = dict(row)
            for flag in ("known", "watched", "silent"):
                values[flag] = bool(values[flag])
            device = Device(**values)
            self._saved[device.id] = _persisted(device)
            found.append(device)
        return found

    def is_first_sweep_done(self) -> bool:
        return self._db.execute("SELECT 1 FROM first_sweep").fetchone() is not None

    def first_sweep_done(self, at: int) -> None:
        with self._db:
            self._db.execute("INSERT INTO first_sweep VALUES (?)", (at,))

    def events(self, limit: int) -> list[Event]:
        """Dal più recente al più vecchio."""
        rows = self._db.execute(f"SELECT {', '.join(EVENT_COLUMNS)} FROM event ORDER BY id DESC LIMIT ?", (limit,))
        return [Event(**dict(row)) for row in rows]

    def history(self, now: int) -> History:
        history = History()
        for range_ in SAVED:
            rows = self._db.execute(
                "SELECT device_id, at, sum, min, max, sent, lost FROM bucket WHERE range = ? AND at >= ? ORDER BY at",
                (range_, now - RANGES[range_][0]),
            )
            for device_id, *values in rows:
                history.load(device_id, range_, Bucket(*values))
        return history

    def save(self, devices: Iterable[Device], events: Iterable[Event]) -> None:
        """Scrive solo ciò che è cambiato. Gli eventi vanno passati dal più recente."""
        changed = [d for d in devices if self._saved.get(d.id) != _persisted(d)]
        fresh = []
        for event in events:
            if event.id <= self._last_event_id:
                break
            fresh.append(event)
        if not changed and not fresh:
            return
        with self._db:
            self._db.executemany(
                f"INSERT INTO device ({', '.join(DEVICE_COLUMNS)}) VALUES ({', '.join('?' * len(DEVICE_COLUMNS))}) "
                f"ON CONFLICT (id) DO UPDATE SET {', '.join(f'{c} = excluded.{c}' for c in DEVICE_COLUMNS if c != 'id')}",
                [_persisted(d) for d in changed],
            )
            self._db.executemany(
                f"INSERT INTO event ({', '.join(EVENT_COLUMNS)}) VALUES ({', '.join('?' * len(EVENT_COLUMNS))})",
                [astuple(e) for e in fresh],
            )
        for device in changed:
            self._saved[device.id] = _persisted(device)
        if fresh:
            self._last_event_id = fresh[0].id

    def save_history(self, rows: Iterable[tuple[str, Range, Bucket]], now: int) -> None:
        with self._db:
            self._db.executemany(
                "INSERT OR REPLACE INTO bucket (device_id, range, at, sum, min, max, sent, lost) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                [(device_id, range_, *astuple(bucket)) for device_id, range_, bucket in rows],
            )
            for range_ in SAVED:
                self._db.execute("DELETE FROM bucket WHERE range = ? AND at < ?", (range_, now - RANGES[range_][0]))

    def forget(self, device_id: str) -> None:
        with self._db:
            self._db.execute("DELETE FROM device WHERE id = ?", (device_id,))
            self._db.execute("DELETE FROM event WHERE device_id = ?", (device_id,))
            self._db.execute("DELETE FROM bucket WHERE device_id = ?", (device_id,))
        self._saved.pop(device_id, None)

    def close(self) -> None:
        self._db.close()


def _persisted(device: Device) -> tuple:
    return tuple(getattr(device, column) for column in DEVICE_COLUMNS)
