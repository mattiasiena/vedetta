from ipaddress import IPv4Network

import pytest

from vedetta.service import Service
from vedetta.store import Store

GATEWAY_MAC = "20:B0:01:00:00:01"


class FakeNetwork:
    """Una rete finta con la stessa forma di windows.Network."""

    subnet = IPv4Network("192.168.1.0/27")
    gateway = "192.168.1.1"
    gateway_mac = GATEWAY_MAC
    gateway_name: str | None = "modem-casa"
    address = "192.168.1.5"
    mac = "A8:4F:A4:00:00:05"
    link = "wifi"
    hostname = "PORTATILE"
    portable = True


class FakeProber:
    """Chi c'è in rete: ip → [mac, latenza]. Latenza None: ignora i ping."""

    def __init__(self):
        self.hosts = {
            "192.168.1.1": [GATEWAY_MAC, 4.0],
            "192.168.1.5": [FakeNetwork.mac, 0.3],
            "192.168.1.10": ["DE:AD:30:00:00:10", 12.0],
            "192.168.1.11": ["74:D4:23:00:00:11", None],
        }
        self.names = {"192.168.1.10": "iPhone.homenet.example.it"}
        self.internet: float | None = 16.0
        self.address: str | None = FakeNetwork.address
        self.pages = {"192.168.1.1": "http://192.168.1.1/"}
        self.woken: list[tuple[str, str]] = []

    def ping(self, ip):
        return self.internet if ip == "1.1.1.1" else self.hosts.get(ip, [None, None])[1]

    def arp(self, ip):
        return self.hosts.get(ip, [None])[0]

    def hostname(self, ip):
        return self.names.get(ip)

    def address_towards(self, ip):
        return self.address

    def web_page(self, ip):
        return self.pages.get(ip)

    def wake(self, mac, broadcast):
        self.woken.append((mac, broadcast))


class Clock:
    def __init__(self):
        self.ms = 1_760_000_000_000

    def __call__(self):
        return self.ms / 1000


class Bench:
    """Fa girare il programma senza aspettare il tempo vero."""

    def __init__(self, path):
        self.path = path
        self.prober = FakeProber()
        self.clock = Clock()
        self.network = FakeNetwork()
        self.start()

    def start(self):
        self.service = Service(self.network, self.prober, Store(self.path), self.clock)

    async def rounds(self, count):
        for _ in range(count):
            self.clock.ms += 2_000
            await self.service.round(self.clock.ms)

    def device(self, ip):
        return next(d for d in self.service.monitor.devices.values() if d.ip == ip)

    @property
    def events(self):
        return [f"{e.device_id} {e.kind}" for e in reversed(self.service.monitor.events)]


@pytest.fixture
def bench(tmp_path):
    bench = Bench(tmp_path / "rete.db")
    yield bench
    bench.service.close()


@pytest.fixture(autouse=True)
def quick_passwords(monkeypatch):
    """La lentezza voluta delle password renderebbe lente anche le prove."""
    from vedetta.hub import accounts

    monkeypatch.setattr(accounts, "_N", 2**4)
    monkeypatch.setattr(accounts, "_NOBODY", accounts.hash_password("nessuno"))
