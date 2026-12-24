"""Avvio da terminale: vedetta, oppure python -m vedetta."""

import argparse
import functools
import getpass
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
    parser.add_argument("--hub", metavar="INDIRIZZO", help="collega questa rete al server online, per vederla anche da fuori casa")
    parser.add_argument("--no-hub", action="store_true", help="dimentica il collegamento con il server online")
    options = parser.parse_args()

    if sys.platform != "win32":
        sys.exit("Per ora Vedetta controlla la rete solo da Windows.")
    if not (PAGES / "index.html").exists():
        sys.exit("Manca la dashboard. Creala con: npm run build")

    import uvicorn

    from . import windows
    from .api import create_app
    from .link import HubLink, LinkRefused, clean_url, keep_linked, link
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

    link_file = database.with_suffix(".hub.json")
    if options.no_hub:
        link_file.unlink(missing_ok=True)
    elif options.hub:
        try:
            url = clean_url(options.hub)
            print(f"Accedi a {url} per collegare questa rete.")
            name, password = input("Nome utente: ").strip(), getpass.getpass("Password (non si vede mentre scrivi): ")
            network_name = input("Come chiami questa rete? [Casa] ").strip() or "Casa"
            link(url, name, password, network_name).save(link_file)
        except LinkRefused as problem:
            sys.exit(str(problem))
    hub = HubLink.load(link_file)

    hosts = [f"{name}:{port}" for name in ("127.0.0.1", "localhost") for port in (options.port, DEV_PORT)]
    beside = functools.partial(keep_linked, host=hosts[0], hub=hub) if hub else None
    app = create_app(lambda: Service(network, windows, Store(database)), hosts, PAGES, beside)
    logging.basicConfig(level=logging.WARNING, format="%(asctime)s %(levelname)s %(message)s")
    print(f"Controllo la rete {network.subnet}. Dashboard: http://127.0.0.1:{options.port}")
    if hub:
        print(f"Collegata a {hub.url}: dopo l'accesso la vedi anche da fuori casa. Per scollegarla usa --no-hub.")
    print("Per fermare premi Ctrl+C.", flush=True)
    uvicorn.run(app, host="127.0.0.1", port=options.port, log_level="warning")


if __name__ == "__main__":
    main()
