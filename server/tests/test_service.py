import asyncio
import sqlite3

import pytest

from vedetta.service import LEFT_AFTER, SILENT_AFTER, SLOW_EVERY, Refused
from vedetta.store import Store

ROUTER, PHONE, ECHO = "20b001000001", "dead30000010", "74d423000011"


def run(scenario):
    asyncio.run(scenario)


def test_first_sweep_finds_everyone_without_alarms(bench):
    async def scenario():
        await bench.rounds(1)
        await bench.service.sweep()
        await bench.rounds(10)

    run(scenario())
    assert len(bench.service.monitor.devices) == 5
    assert bench.events == []
    phone, echo = bench.device("192.168.1.10"), bench.device("192.168.1.11")
    assert (phone.hostname, phone.kind, phone.known, phone.via) == ("iPhone", "phone", True, ROUTER)
    assert (echo.vendor, echo.silent, echo.status, echo.loss) == ("Amazon", True, "online", 0)
    assert bench.service.read_history(ECHO, "10m") == []


def test_later_arrivals_are_strangers(bench):
    async def scenario():
        await bench.rounds(1)
        await bench.service.sweep()
        bench.prober.hosts["192.168.1.20"] = ["24:0A:C4:00:00:20", 6.0]
        await bench.service.sweep()
        await bench.service.sweep()

    run(scenario())
    assert bench.events == ["240ac4000020 new"]
    assert not bench.device("192.168.1.20").known


def test_resting_phone_stays_and_gone_phone_leaves(bench):
    async def scenario():
        await bench.rounds(1)
        await bench.service.sweep()
        await bench.rounds(SLOW_EVERY)
        phone = bench.prober.hosts.pop("192.168.1.10")
        await bench.rounds(SLOW_EVERY * (LEFT_AFTER - 1))
        assert bench.events == []
        await bench.rounds(SLOW_EVERY)
        assert bench.events == [f"{PHONE} left"]
        bench.prober.hosts["192.168.1.10"] = phone
        await bench.rounds(SLOW_EVERY * 2)

    run(scenario())
    assert bench.events == [f"{PHONE} left", f"{PHONE} back"]


def test_device_that_stops_answering_pings_is_followed_by_arp(bench):
    async def scenario():
        await bench.rounds(1)
        await bench.service.sweep()
        bench.prober.hosts["192.168.1.10"][1] = None
        await bench.rounds(SLOW_EVERY * SILENT_AFTER)
        await bench.service.sweep()
        await bench.rounds(SLOW_EVERY * LEFT_AFTER)
        assert bench.device("192.168.1.10").silent
        assert bench.events == []
        bench.prober.hosts["192.168.1.10"][1] = 9.0
        await bench.rounds(SLOW_EVERY)

    run(scenario())
    assert not bench.device("192.168.1.10").silent


def test_new_address_is_the_same_device(bench):
    async def scenario():
        await bench.rounds(1)
        await bench.service.sweep()
        bench.prober.hosts["192.168.1.15"] = bench.prober.hosts.pop("192.168.1.10")
        await bench.service.sweep()

    run(scenario())
    assert bench.device("192.168.1.15").id == PHONE
    assert bench.events == []


def test_reused_address_does_not_keep_the_old_device_alive(bench):
    async def scenario():
        await bench.rounds(1)
        await bench.service.sweep()
        bench.prober.hosts["192.168.1.10"] = ["24:0A:C4:00:00:20", 6.0]
        await bench.service.sweep()
        await bench.rounds(SLOW_EVERY * LEFT_AFTER)

    run(scenario())
    assert bench.service.monitor.devices[PHONE].status == "offline"
    assert bench.service.monitor.devices["240ac4000020"].status == "online"


def test_two_devices_behind_a_repeater_share_a_mac(bench):
    async def scenario():
        bench.prober.hosts["192.168.1.12"] = ["DE:AD:30:00:00:10", 20.0]
        await bench.rounds(1)
        await bench.service.sweep()
        await bench.service.sweep()

    run(scenario())
    assert {bench.device("192.168.1.10").id, bench.device("192.168.1.12").id} == {PHONE, f"{PHONE}-12"}


@pytest.mark.parametrize("where", ["scollegato", "altra rete", "stessi indirizzi, altro modem"])
def test_pauses_away_from_home(bench, where):
    async def scenario():
        await bench.rounds(1)
        await bench.service.sweep()
        await bench.rounds(5)
        at = bench.service.at
        if where == "scollegato":
            bench.prober.address = None
        elif where == "altra rete":
            bench.prober.address = "10.0.0.7"
        else:
            bench.clock.ms += 3_600_000  # il computer era sospeso
            bench.prober.hosts = {"192.168.1.1": ["00:11:22:00:00:99", 3.0], "192.168.1.30": ["00:11:22:00:00:30", 3.0]}
        await bench.rounds(30)
        await bench.service.sweep()
        assert bench.service.snapshot()["paused"]
        assert bench.service.at == at
        assert bench.events == []
        assert len(bench.service.monitor.devices) == 5

    run(scenario())


def test_internet_down_is_one_alarm(bench):
    async def scenario():
        await bench.rounds(1)
        await bench.service.sweep()
        await bench.rounds(3)
        bench.prober.internet = None
        await bench.rounds(4)
        bench.prober.internet = 16.0
        await bench.rounds(3)

    run(scenario())
    assert bench.events == ["internet down", "internet up"]


def test_restart_keeps_names_events_and_history(bench):
    async def scenario():
        await bench.rounds(1)
        await bench.service.sweep()
        bench.service.change(PHONE, {"name": "Telefono Anna", "tag": "Anna", "watched": True})
        bench.prober.internet = None
        await bench.rounds(40)
        bench.service.close()
        bench.start()
        assert bench.events == ["internet down"]
        bench.prober.internet = 16.0
        await bench.rounds(2)

    run(scenario())
    phone = bench.device("192.168.1.10")
    assert (phone.name, phone.tag, phone.watched, phone.status) == ("Telefono Anna", "Anna", True, "online")
    assert bench.events == ["internet down", "internet up"]
    hour = bench.service.read_history(PHONE, "1h")
    # Uno quando è stato trovato, poi uno per giro.
    assert sum(p["sent"] for p in hour) == 1 + 40 + 2 and hour[0]["avg"] == 12.0
    assert not bench.service._first_sweep


def test_forgotten_device_is_gone_for_good_and_comes_back_a_stranger(bench):
    async def scenario():
        await bench.rounds(1)
        await bench.service.sweep()
        with pytest.raises(Refused):
            bench.service.forget(PHONE)
        phone = bench.prober.hosts.pop("192.168.1.10")
        await bench.rounds(SLOW_EVERY * (LEFT_AFTER + 1))
        assert bench.events == [f"{PHONE} left"]
        bench.service.forget(PHONE)
        assert bench.events == [] and bench.service.read_history(PHONE, "1h") == []
        bench.service.close()
        bench.start()
        assert PHONE not in bench.service.monitor.devices
        assert bench.events == [] and bench.service.read_history(PHONE, "1h") == []
        bench.prober.hosts["192.168.1.10"] = phone
        await bench.rounds(1)
        await bench.service.sweep()

    run(scenario())
    assert not bench.device("192.168.1.10").known
    assert bench.events == [f"{PHONE} new"]


def test_answer_in_flight_does_not_bring_back_a_forgotten_device(bench):
    async def scenario():
        await bench.rounds(1)
        await bench.service.sweep()
        phone = bench.service.monitor.devices[PHONE]
        phone.status = "offline"
        ask = bench.service._probe

        async def slow(target):
            ping = await ask(target)
            if target.id == PHONE and PHONE in bench.service.monitor.devices:
                bench.service.forget(PHONE)
            return ping

        bench.service._probe = slow
        await bench.rounds(SLOW_EVERY)

    run(scenario())
    assert PHONE not in bench.service.monitor.devices


def test_uplinks_can_be_chosen_but_not_in_circles(bench):
    async def scenario():
        bench.prober.hosts["192.168.1.12"] = ["24:0A:C4:00:00:12", 6.0]
        await bench.rounds(1)
        await bench.service.sweep()

    run(scenario())
    service, ap = bench.service, "240ac4000012"
    with pytest.raises(Refused):
        service.change(PHONE, {"via": ap})
    service.change(ap, {"name": "AP salotto", "kind": "ap"})
    service.change(PHONE, {"via": ap, "link": "wifi"})
    service.change(PHONE, {"kind": "ap"})
    for device_id, change in ((ap, {"via": PHONE}), (ap, {"via": ap}), (ROUTER, {"via": ap}), ("internet", {"kind": "ap"}), (PHONE, {"via": "nessuno"})):
        with pytest.raises(Refused):
            service.change(device_id, change)
    assert (service.monitor.devices[PHONE].via, service.monitor.devices[PHONE].link) == (ap, "wifi")


def test_pages_are_found_once_and_follow_the_address(bench):
    async def scenario():
        await bench.rounds(1)
        await bench.service.sweep()
        bench.prober.pages["192.168.1.10"] = "http://192.168.1.10/"
        await bench.service.look_for_pages()
        assert bench.device("192.168.1.1").web == "http://192.168.1.1/"
        assert bench.device("192.168.1.10").web == "http://192.168.1.10/"
        bench.prober.pages = {"192.168.1.15": "https://192.168.1.15/"}
        bench.prober.hosts["192.168.1.15"] = bench.prober.hosts.pop("192.168.1.10")
        await bench.service.sweep()
        assert bench.device("192.168.1.15").web is None
        await bench.service.look_for_pages()

    run(scenario())
    assert bench.device("192.168.1.15").web == "https://192.168.1.15/"
    assert bench.device("192.168.1.1").web == "http://192.168.1.1/"


def test_wakes_only_on_its_own_network(bench):
    async def scenario():
        await bench.rounds(1)
        await bench.service.sweep()
        await bench.service.wake(PHONE)
        with pytest.raises(Refused):
            await bench.service.wake("internet")
        bench.prober.address = None
        await bench.rounds(1)
        with pytest.raises(Refused):
            await bench.service.wake(PHONE)
        with pytest.raises(Refused):
            bench.service.search()

    run(scenario())
    assert bench.prober.woken == [("DE:AD:30:00:00:10", "192.168.1.31")]


def test_a_search_can_be_asked_for(bench):
    async def scenario():
        await bench.rounds(1)
        searching = asyncio.create_task(bench.service._keep_sweeping())
        async with asyncio.timeout(5):
            while PHONE not in bench.service.monitor.devices:
                await asyncio.sleep(0.01)
            bench.prober.hosts["192.168.1.20"] = ["24:0A:C4:00:00:20", 6.0]
            bench.service.search()
            assert bench.service.snapshot()["searching"]
            while bench.service.searching:
                await asyncio.sleep(0.01)
        searching.cancel()

    run(scenario())
    assert bench.events == ["240ac4000020 new"]


def test_router_has_its_own_name_until_someone_chooses_another(bench):
    def names_after(gateway_name):
        bench.service.close()
        bench.network.gateway_name = gateway_name
        bench.start()
        run(bench.rounds(1))
        router = bench.service.monitor.devices[ROUTER]
        return router.name, router.hostname

    assert names_after(None) == ("Router", None)
    assert names_after("modem-casa") == (None, "modem-casa")
    assert names_after(None) == (None, "modem-casa")
    bench.service.change(ROUTER, {"name": "Router"})
    assert names_after("modem-nuovo") == ("Router", "modem-nuovo")


def test_closing_before_the_first_search_ends_makes_nobody_a_stranger(bench):
    async def scenario():
        await bench.rounds(SLOW_EVERY)
        bench.service.close()
        bench.start()
        await bench.rounds(1)
        await bench.service.sweep()
        bench.service.close()
        bench.start()
        await bench.rounds(1)
        bench.prober.hosts["192.168.1.20"] = ["24:0A:C4:00:00:20", 6.0]
        await bench.service.sweep()

    run(scenario())
    assert bench.device("192.168.1.10").known
    assert bench.events == ["240ac4000020 new"]


def test_older_databases_are_upgraded(tmp_path):
    path = tmp_path / "vecchio.db"
    Store(path).close()
    with sqlite3.connect(path) as db:
        db.executescript("ALTER TABLE device DROP COLUMN tag; ALTER TABLE device DROP COLUMN web; DROP TABLE first_sweep; PRAGMA user_version = 1;")
        db.execute("INSERT INTO device VALUES ('a', '10.0.0.1', 'NAS', NULL, NULL, NULL, 'nas', NULL, NULL, 1, 1, 'online', NULL, 5, 5, 0)")
    db.close()
    store = Store(path)
    assert [(d.name, d.tag, d.web) for d in store.devices()] == [("NAS", None, None)]
    assert store.is_first_sweep_done()
    store.close()
