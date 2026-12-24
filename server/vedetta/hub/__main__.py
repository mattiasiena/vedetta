"""Avvio del server online: vedetta-hub user NOME per creare un accesso, vedetta-hub run per accenderlo."""

import argparse
import getpass
import logging
import os
import sys
from pathlib import Path

from .accounts import SHORTEST_PASSWORD, Accounts

PAGES = Path(__file__).parents[3] / "dist-hub"


def main() -> None:
    parser = argparse.ArgumentParser(prog="vedetta-hub", description="Il server online di Vedetta.")
    parser.add_argument(
        "--data", type=Path, default=Path(os.environ.get("VEDETTA_HUB_DATA", Path.home() / ".vedetta-hub")),
        help="cartella del database (variabile VEDETTA_HUB_DATA, oppure .vedetta-hub nella cartella utente)",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    user = commands.add_parser("user", help="crea un utente, o ne cambia la password")
    user.add_argument("name")
    run = commands.add_parser("run", help="accende il server")
    run.add_argument("--url", default="http://127.0.0.1:8400", help="indirizzo pubblico del sito, con https://")
    run.add_argument("--host", default="127.0.0.1", help="su quale indirizzo ascoltare (0.0.0.0 dentro un contenitore)")
    run.add_argument("--port", type=int, default=8400)
    options = parser.parse_args()

    options.data.mkdir(parents=True, exist_ok=True)
    database = options.data / "hub.db"
    if options.command == "user":
        _set_user(database, options.name.strip())
        return

    if not (PAGES / "index.html").exists():
        sys.exit("Mancano le pagine. Creale con: npm run build:hub")
    import uvicorn

    from .app import create_hub

    logging.basicConfig(level=logging.WARNING, format="%(asctime)s %(levelname)s %(message)s")
    print(f"Server acceso: {options.url}", flush=True)
    uvicorn.run(create_hub(database, options.url.rstrip("/"), PAGES), host=options.host, port=options.port, log_level="warning", ws_max_size=2**20)


def _set_user(database: Path, name: str) -> None:
    if not 1 <= len(name) <= 40:
        sys.exit("Il nome deve avere da 1 a 40 caratteri.")
    password = getpass.getpass(f"Password per {name}, almeno {SHORTEST_PASSWORD} caratteri (non si vede mentre scrivi): ")
    if len(password) < SHORTEST_PASSWORD:
        sys.exit("Troppo corta.")
    if getpass.getpass("Ripetila: ") != password:
        sys.exit("Le due password sono diverse.")
    accounts = Accounts(database)
    accounts.set_user(name, password)
    accounts.close()
    print(f"Fatto: {name} può accedere.")


if __name__ == "__main__":
    main()
