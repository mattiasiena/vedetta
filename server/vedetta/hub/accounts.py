"""Utenti, sessioni e reti collegate. Password e chiavi non si possono rileggere: nel database c'è solo la loro impronta."""

import base64
import hashlib
import hmac
import secrets
import sqlite3
from dataclasses import dataclass
from pathlib import Path

SESSION_MS = 30 * 24 * 60 * 60_000
SHORTEST_PASSWORD = 12

SCHEMA = """
CREATE TABLE IF NOT EXISTS user (
    id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE COLLATE NOCASE, password TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS session (
    token TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES user ON DELETE CASCADE, expires INTEGER NOT NULL
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS network (
    id TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES user ON DELETE CASCADE, name TEXT NOT NULL, token TEXT NOT NULL UNIQUE,
    UNIQUE (user_id, name)
) WITHOUT ROWID;
"""

# Costo di scrypt consigliato da OWASP: 32 MB e qualche decimo di secondo per tentativo, di più se il server è lento.
_N, _R, _P = 2**15, 8, 3


@dataclass(frozen=True, slots=True)
class LinkedNetwork:
    id: str
    name: str


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    return "$".join(["scrypt", str(_N), str(_R), str(_P), _text(salt), _text(_scrypt(password, salt, _N, _R, _P))])


def verify_password(password: str, stored: str | None) -> bool:
    """Lento di proposito. Senza utente fa lo stesso lavoro: dal tempo non si capisce se il nome esiste."""
    _, n, r, p, salt, expected = (stored or _NOBODY).split("$")
    actual = _scrypt(password, base64.b64decode(salt), int(n), int(r), int(p))
    return hmac.compare_digest(actual, base64.b64decode(expected)) and stored is not None


def _scrypt(password: str, salt: bytes, n: int, r: int, p: int) -> bytes:
    return hashlib.scrypt(password.encode(), salt=salt, n=n, r=r, p=p, maxmem=256 * n * r, dklen=32)


def _text(data: bytes) -> str:
    return base64.b64encode(data).decode()


_NOBODY = f"scrypt${_N}${_R}${_P}${_text(bytes(16))}${_text(bytes(32))}"


def _print_of(token: str) -> str:
    # Le chiavi sono casuali e lunghe: per loro basta un'impronta veloce.
    return hashlib.sha256(token.encode()).hexdigest()


class Accounts:
    def __init__(self, path: Path | str):
        self._db = sqlite3.connect(path)
        self._db.execute("PRAGMA journal_mode = WAL")
        self._db.execute("PRAGMA foreign_keys = ON")
        self._db.executescript(SCHEMA)

    def set_user(self, name: str, password: str) -> None:
        """Crea l'utente o ne cambia la password. In questo caso chiude tutte le sue sessioni."""
        with self._db:
            self._db.execute(
                "INSERT INTO user (name, password) VALUES (?, ?) ON CONFLICT (name) DO UPDATE SET password = excluded.password",
                (name, hash_password(password)),
            )
            self._db.execute("DELETE FROM session WHERE user_id = (SELECT id FROM user WHERE name = ?)", (name,))

    def find_user(self, name: str) -> tuple[int, str] | None:
        """Numero dell'utente e impronta della password."""
        return self._db.execute("SELECT id, password FROM user WHERE name = ?", (name,)).fetchone()

    def user_name(self, user_id: int) -> str:
        return self._db.execute("SELECT name FROM user WHERE id = ?", (user_id,)).fetchone()[0]

    def open_session(self, user_id: int, now: int) -> str:
        token = secrets.token_urlsafe(32)
        with self._db:
            self._db.execute("DELETE FROM session WHERE expires <= ?", (now,))
            self._db.execute("INSERT INTO session VALUES (?, ?, ?)", (_print_of(token), user_id, now + SESSION_MS))
        return token

    def user_of_session(self, token: str | None, now: int) -> int | None:
        if not token:
            return None
        row = self._db.execute("SELECT user_id FROM session WHERE token = ? AND expires > ?", (_print_of(token), now)).fetchone()
        return row and row[0]

    def close_session(self, token: str) -> None:
        with self._db:
            self._db.execute("DELETE FROM session WHERE token = ?", (_print_of(token),))

    def link_network(self, user_id: int, name: str) -> tuple[str, str]:
        """Numero e chiave della rete. Ricollegandone una con lo stesso nome, la chiave precedente smette di valere."""
        token = secrets.token_urlsafe(32)
        with self._db:
            self._db.execute(
                "INSERT INTO network VALUES (?, ?, ?, ?) ON CONFLICT (user_id, name) DO UPDATE SET token = excluded.token",
                (secrets.token_urlsafe(9), user_id, name, _print_of(token)),
            )
        id_ = self._db.execute("SELECT id FROM network WHERE user_id = ? AND name = ?", (user_id, name)).fetchone()[0]
        return id_, token

    def network_of_token(self, token: str) -> str | None:
        row = self._db.execute("SELECT id FROM network WHERE token = ?", (_print_of(token),)).fetchone()
        return row and row[0]

    def networks(self, user_id: int) -> list[LinkedNetwork]:
        rows = self._db.execute("SELECT id, name FROM network WHERE user_id = ? ORDER BY name COLLATE NOCASE", (user_id,))
        return [LinkedNetwork(*row) for row in rows]

    def close(self) -> None:
        self._db.close()
