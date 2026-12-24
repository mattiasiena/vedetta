"""Tiene d'occhio la rete: cerca i dispositivi, li controlla, salva e avvisa la dashboard."""

import asyncio
import contextlib
import logging
import time
from collections import defaultdict
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from ipaddress import IPv4Address
from typing import TYPE_CHECKING, Any, Protocol

from .identify import guess_kind, short_hostname, vendor_of
from .model import CARRIERS, FIXED, Device, Identity, Range, to_json
from .monitor import EVENTS_KEPT, Monitor, Ping, is_up
from .store import Store

if TYPE_CHECKING:
    from .windows import Network

log = logging.getLogger("vedetta")

TICK_MS = 2_000
# Chi non è sorvegliato si controlla un giro ogni cinque: un ping ogni due secondi terrebbe svegli i telefoni.
SLOW_EVERY = 5
# Un telefono che riposa salta molte risposte: è uscito solo dopo 18 controlli a vuoto, cioè tre minuti.
LEFT_AFTER = 18
# Dopo tanti ping a vuoto, se ARP lo trova ancora, il dispositivo c'è ma ignora i ping.
SILENT_AFTER = 9
SWEEP_EVERY_S = 60
SAVE_HISTORY_EVERY_MS = 30_000
# Quanto si aspettano le risposte prima di chiudere il giro. Chi è più lento conta nel giro dopo.
ROUND_WAIT_S = 1.5
# Oltre questa pausa il computer era sospeso: potrebbe essersi svegliato altrove.
GAP_MS = 10_000

INTERNET = "internet"
INTERNET_IP = "1.1.1.1"
# Solo per un router che in rete non ha un nome.
ROUTER_NAME = "Router"


class Prober(Protocol):
    """Come si interroga la rete. Lo rispettano il modulo windows e la rete finta dei test."""

    def ping(self, ip: str) -> float | None: ...
    def arp(self, ip: str) -> str | None: ...
    def hostname(self, ip: str) -> str | None: ...
    def address_towards(self, ip: str) -> str | None: ...
    def web_page(self, ip: str) -> str | None: ...
    def wake(self, mac: str, broadcast: str) -> None: ...


class Refused(Exception):
    """La richiesta è chiara, ma in questo momento o per questo dispositivo non si può fare."""


class Service:
    def __init__(self, network: "Network", prober: Prober, store: Store, clock: Callable[[], float] = time.time):
        self.network = network
        self.prober = prober
        self.store = store
        self.clock = clock
        now = int(clock() * 1000)
        self.monitor = Monitor(LEFT_AFTER, store.devices(), store.events(EVENTS_KEPT))
        self.history = store.history(now)
        self.at = now
        self.paused = False
        # Vero dalla richiesta di una ricerca fino alla sua fine. Quelle automatiche non si annunciano.
        self.searching = False
        self._search_asked = asyncio.Event()
        self._pages_checked: set[str] = set()
        # Chi è in rete alla primissima ricerca si considera già di casa; da lì in poi ogni novità è uno sconosciuto.
        # Se il programma si chiude prima che finisca, la prossima volta è ancora la prima.
        self._first_sweep = not store.is_first_sweep_done()
        self._name_router()
        self._waiting = {i.id: i for i in self._fixed_devices() if i.id not in self.monitor.devices}
        self._holders: dict[str, str] = {}
        self._running: dict[asyncio.Task[Ping], str] = {}
        self._round_number = 0
        self._last_round = 0
        self._address: str | None = None
        self._history_saved = now
        self._listeners: set[asyncio.Queue[dict[str, Any]]] = set()
        # Separati, così una ricerca lenta non ritarda i ping.
        self._pingers = ThreadPoolExecutor(48, "ping")
        self._searchers = ThreadPoolExecutor(96, "arp")

    # ---------- Ciclo di vita ----------

    async def run(self) -> None:
        async with asyncio.TaskGroup() as group:
            group.create_task(self._keep_rounds())
            group.create_task(self._keep_sweeping())

    async def _keep_rounds(self) -> None:
        while True:
            now = self.clock() * 1000
            following = (now // TICK_MS + 1) * TICK_MS
            await asyncio.sleep((following - now) / 1000)
            try:
                await self.round(int(following))
            except Exception:
                log.exception("Giro di controllo non riuscito")

    async def _keep_sweeping(self) -> None:
        while True:
            self._search_asked.clear()
            try:
                if self._address:
                    await self.sweep()
            except Exception:
                log.exception("Ricerca dei dispositivi non riuscita")
            # Chi l'ha chiesta mentre ne finiva un'altra ne aspetta una intera.
            if self.searching and not self._search_asked.is_set():
                self.searching = False
                self._publish()
            try:
                await self.look_for_pages()
            except Exception:
                log.exception("Ricerca delle pagine web non riuscita")
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._search_asked.wait(), SWEEP_EVERY_S if self._address else 1)

    def close(self) -> None:
        self._save(self.at, everything=True)
        self._pingers.shutdown(wait=False, cancel_futures=True)
        self._searchers.shutdown(wait=False, cancel_futures=True)
        self.store.close()

    # ---------- Giro di controllo ----------

    async def round(self, now: int) -> None:
        attached = await self._is_attached(now)
        self._last_round = now
        self.paused = not attached
        if not attached:
            self._publish()
            return

        busy = set(self._running.values())
        for i, target in enumerate(self._targets()):
            due = target.watched or (self._round_number + i) % SLOW_EVERY == 0
            if due and target.id not in busy:
                self._running[asyncio.create_task(self._probe(target))] = target.id
        self._round_number += 1

        pings: list[Ping] = []
        if self._running:
            done, _ = await asyncio.wait(self._running, timeout=ROUND_WAIT_S)
            for task in done:
                del self._running[task]
                pings.append(task.result())
        # Chi è stato dimenticato mentre si aspettava la sua risposta non deve ricomparire.
        current = {t.id for t in self._targets()}
        self._record(now, [p for p in pings if p.identity.id in current])
        self._save(now)
        self._publish()

    async def _probe(self, target: Identity) -> Ping:
        if self._holders.get(target.ip, target.id) != target.id:
            # Il suo indirizzo ora è di un altro: una risposta non sarebbe la sua.
            return Ping(target, None)
        rtt = await self._ask(self._pingers, self.prober.ping, target.ip)
        if rtt is None and isinstance(target, Device) and target.silent:
            mac = await self._ask(self._searchers, self.prober.arp, target.ip)
            return Ping(target, None, silent=mac is not None and mac == target.mac)
        return Ping(target, rtt)

    def _record(self, at: int, pings: list[Ping]) -> None:
        self.at = at
        self.monitor.observe(at, pings)
        for ping in pings:
            id_ = ping.identity.id
            if id_ in self.monitor.devices:
                self._waiting.pop(id_, None)
                if not ping.silent and not self.monitor.devices[id_].silent:
                    self.history.add(id_, at, ping.rtt)

    async def _is_attached(self, now: int) -> bool:
        """Vero se il computer è ancora sulla rete da controllare. Molte reti hanno gli stessi indirizzi: decide il MAC del modem."""
        address = self.prober.address_towards(self.network.gateway)
        if address is None or IPv4Address(address) not in self.network.subnet:
            self._address = None
        elif address != self._address or now - self._last_round > GAP_MS:
            mac = await self._ask(self._searchers, self.prober.arp, self.network.gateway)
            self._address = address if mac == self.network.gateway_mac else None
        return self._address is not None

    # ---------- Ricerca dei dispositivi ----------

    async def sweep(self) -> None:
        hosts = [str(host) for host in self.network.subnet.hosts()]
        macs = await asyncio.gather(*(self._ask(self._searchers, self.prober.arp, host) for host in hosts))
        if not self._address:
            return
        found = {ip: mac for ip, mac in zip(hosts, macs, strict=True) if mac}
        newcomers = self._match(found)
        identified = await asyncio.gather(*(self._identify(ip, mac) for ip, mac in newcomers))
        if identified:
            self._holders |= {ping.identity.ip: ping.identity.id for ping in identified}
            self._record(self.at, [ping for ping in identified if ping.identity.id not in self.monitor.devices])
            self._save(self.at)
            self._publish()
        # Il modem risponde sempre: se non si è trovato nessuno, la rete mancava.
        if self._first_sweep and found:
            self._first_sweep = False
            self.store.first_sweep_done(self.at)

    def _match(self, found: dict[str, str]) -> list[tuple[str, str]]:
        """Abbina gli indirizzi trovati ai dispositivi noti e restituisce quelli nuovi, come (ip, mac)."""
        by_mac: dict[str, list[str]] = defaultdict(list)
        for ip, mac in found.items():
            by_mac[mac].append(ip)

        holders: dict[str, str] = {}
        newcomers: list[tuple[str, str]] = []
        for mac, ips in by_mac.items():
            same_mac = [t for t in self._targets() if t.mac == mac]
            settled = [t for t in same_mac if t.ip in ips]
            moved = [t for t in same_mac if t.ip not in ips]
            free = [ip for ip in ips if ip not in {t.ip for t in settled}]
            for target, ip in zip(moved, free, strict=False):
                target.ip = ip
                if isinstance(target, Device):
                    target.web = None
                    self._pages_checked.discard(target.id)
                settled.append(target)
            # Un ripetitore può presentare più dispositivi con il proprio MAC: gli indirizzi in più sono altri.
            newcomers += [(ip, mac) for ip in free[len(moved):]]
            for target in settled:
                holders[target.ip] = target.id
                if isinstance(target, Device) and self.monitor.lost_in_a_row(target.id) >= SILENT_AFTER:
                    target.silent = True
        self._holders = holders
        return newcomers

    async def _identify(self, ip: str, mac: str) -> Ping:
        hostname = short_hostname(await self._ask(self._searchers, self.prober.hostname, ip), ip)
        # Due tentativi: il primo ping a chi riposa spesso si perde.
        rtt = await self._ask(self._pingers, self.prober.ping, ip) or await self._ask(self._pingers, self.prober.ping, ip)
        vendor = vendor_of(mac)
        id_ = _id_of(mac)
        if any(t.id == id_ for t in self._targets()):
            id_ = f"{id_}-{ip.rsplit('.', 1)[-1]}"
        identity = Identity(
            id=id_, ip=ip, hostname=hostname, mac=mac, vendor=vendor, kind=guess_kind(hostname, vendor),
            via=_id_of(self.network.gateway_mac), known=self._first_sweep,
        )
        return Ping(identity, rtt, silent=rtt is None)

    async def look_for_pages(self) -> None:
        """Cerca una volta per avvio chi ha una pagina web da cui configurarlo."""
        if not self._address:
            return
        own = _id_of(self.network.mac)
        due = [
            d for d in self.monitor.devices.values()
            if d.id not in (INTERNET, own) and d.id not in self._pages_checked and is_up(d.status)
        ]
        asked = [(d, d.ip) for d in due]
        self._pages_checked |= {d.id for d in due}
        pages = await asyncio.gather(*(self._ask(self._searchers, self.prober.web_page, ip) for _, ip in asked))
        for (device, ip), page in zip(asked, pages, strict=True):
            # Una pagina già trovata resta: chi riposa può non rispondere al volo.
            if page and device.ip == ip:
                device.web = page
        if any(pages):
            self._save(self.at)
            self._publish()

    def _name_router(self) -> None:
        """Aggiorna il nome in rete del router già salvato. Quello scelto dalla dashboard resta."""
        router = self.monitor.devices.get(_id_of(self.network.gateway_mac))
        if router is None or not self.network.gateway_name:
            return
        if router.hostname is None and router.name == ROUTER_NAME:
            # Non l'ha scelto nessuno: era il nome di riserva.
            router.name = None
        router.hostname = self.network.gateway_name

    def _fixed_devices(self) -> list[Identity]:
        network = self.network
        router = _id_of(network.gateway_mac)
        return [
            Identity(
                id=router, ip=network.gateway, name=None if network.gateway_name else ROUTER_NAME, hostname=network.gateway_name,
                mac=network.gateway_mac,
                vendor=vendor_of(network.gateway_mac), kind="router", watched=True,
            ),
            Identity(id=INTERNET, ip=INTERNET_IP, name="Internet", kind="internet", via=router, watched=True),
            Identity(
                id=_id_of(network.mac), ip=network.address, name="Questo computer", hostname=network.hostname, mac=network.mac,
                vendor=vendor_of(network.mac), kind="laptop" if network.portable else "desktop", via=router, link=network.link,
            ),
        ]

    # ---------- Per la dashboard ----------

    def snapshot(self) -> dict[str, Any]:
        return {
            "at": self.at,
            "network": f"Rete {self.network.subnet}",
            "paused": self.paused,
            "searching": self.searching,
            "devices": [to_json(d) for d in self.monitor.devices.values()],
            "events": [to_json(e) for e in self.monitor.events],
        }

    def listen(self) -> asyncio.Queue[dict[str, Any]]:
        """Una coda con al massimo lo stato più recente: chi è lento a leggere salta quelli vecchi."""
        queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(1)
        queue.put_nowait(self.snapshot())
        self._listeners.add(queue)
        return queue

    def stop_listening(self, queue: asyncio.Queue[dict[str, Any]]) -> None:
        self._listeners.discard(queue)

    def read_history(self, device_id: str, range_: Range) -> list[dict[str, Any]]:
        return self.history.read(device_id, range_, self.at)

    def change(self, device_id: str, change: dict[str, Any]) -> None:
        """change contiene solo i campi da cambiare, già controllati uno per uno."""
        device = self.monitor.devices[device_id]
        if device.kind in FIXED and change.keys() & {"kind", "via", "link"}:
            raise Refused("Internet e il modem non cambiano tipo né collegamento.")
        if change.get("via", device.via) != device.via:
            self._check_uplink(device, change["via"])
        self.monitor.change(device_id, change, self.at)
        self._save(self.at)
        self._publish()

    def _check_uplink(self, device: Device, via: str) -> None:
        hop = self.monitor.devices.get(via)
        if hop is None or hop.kind not in CARRIERS:
            raise Refused("Ci si può collegare solo a modem, switch e access point.")
        while hop:
            if hop is device:
                raise Refused("Il collegamento girerebbe in tondo.")
            hop = self.monitor.devices.get(hop.via or "")

    def forget(self, device_id: str) -> None:
        device = self.monitor.devices[device_id]
        if device.kind in FIXED or device.status != "offline":
            raise Refused("Si può dimenticare solo chi non è in rete.")
        self.monitor.forget(device_id)
        self.history.forget(device_id)
        self.store.forget(device_id)
        self._pages_checked.discard(device_id)
        self._save(self.at)
        self._publish()

    async def wake(self, device_id: str) -> None:
        mac = self.monitor.devices[device_id].mac
        if self.paused or not mac:
            raise Refused("Da qui non si può accendere.")
        await asyncio.to_thread(self.prober.wake, mac, str(self.network.subnet.broadcast_address))

    def search(self) -> None:
        if self.paused:
            raise Refused("Il controllo è in pausa.")
        self.searching = True
        self._search_asked.set()
        self._publish()

    # ---------- Interni ----------

    def _targets(self) -> list[Identity]:
        return [*self.monitor.devices.values(), *self._waiting.values()]

    def _publish(self) -> None:
        if not self._listeners:
            return
        snapshot = self.snapshot()
        for queue in self._listeners:
            if queue.full():
                queue.get_nowait()
            queue.put_nowait(snapshot)

    def _save(self, now: int, everything: bool = False) -> None:
        self.store.save(self.monitor.devices.values(), self.monitor.events)
        if everything or now - self._history_saved >= SAVE_HISTORY_EVERY_MS:
            self.store.save_history(self.history.take_unsaved(self._history_saved), now)
            self._history_saved = now

    @staticmethod
    async def _ask[T](pool: ThreadPoolExecutor, question: Callable[[str], T], ip: str) -> T:
        return await asyncio.get_running_loop().run_in_executor(pool, question, ip)


def _id_of(mac: str) -> str:
    return mac.replace(":", "").lower()
