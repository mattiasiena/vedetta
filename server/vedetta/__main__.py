"""Avvio da terminale: vedetta, oppure python -m vedetta."""

import argparse
import logging
import sys
from pathlib import Path

PAGES = Path(__file__).parents[2] / "dist-live"
DEV_PORT = 5180


def main() -> None:
    parser = argparse.ArgumentParser(prog="vedetta", description="Controlla i dispositivi della rete a cui sei collegato.")
    parser.add_argument("--port", type=int, default=8321, help="porta della dashboard (8321)")
    parser.add_argument("--data", type=Path, default=Path.home() / ".vedetta", help="cartella dei database (.vedetta nella cartella utente)")
    parser.add_argument("--yes", action="store_true", help="controlla la rete attuale senza chiedere conferma")
    options = parser.parse_args()

    if sys.platform != "win32":
        sys.exit("Per ora Vedetta controlla la rete solo da Windows.")
    if not (PAGES / "index.html").exists():
        sys.exit("Manca la dashboard. Creala con: npm run build:live")

    import uvicorn

    from . import windows
    from .api import create_app
    from .service import Service
    from .store import Store

    try:
        network = windows.current_network()
    except windows.NoNetwork as problem:
        sys.exit(str(problem))

    # Un database per rete, riconosciuta dal MAC del modem: se c'è già, il permesso è stato dato.
    options.data.mkdir(parents=True, exist_ok=True)
    database = options.data / f"{network.gateway_mac.replace(':', '').lower()}.db"
    if not database.exists() and not options.yes:
        print(f"Non ho mai controllato questa rete: {network.subnet}, modem {network.gateway}.")
        print("Vedetta cercherà ogni minuto i dispositivi collegati. Fallo solo se la rete è tua o hai il permesso.")
        if input("Vuoi controllarla? [s/N] ").strip().lower() not in ("s", "si", "sì"):
            sys.exit("Niente di fatto.")

    hosts = [f"{name}:{port}" for name in ("127.0.0.1", "localhost") for port in (options.port, DEV_PORT)]
    app = create_app(lambda: Service(network, windows, Store(database)), hosts, PAGES)
    logging.basicConfig(level=logging.WARNING, format="%(asctime)s %(levelname)s %(message)s")
    print(f"Controllo la rete {network.subnet}. Dashboard: http://127.0.0.1:{options.port}")
    print("Per fermare premi Ctrl+C.", flush=True)
    uvicorn.run(app, host="127.0.0.1", port=options.port, log_level="warning")


if __name__ == "__main__":
    main()
