"""Il giro completo: programma di casa, server online e dashboard, collegati davvero ma con una rete finta."""

import asyncio
import contextlib
import json
import socket

import httpx
import pytest
import uvicorn
import websockets

from vedetta import link as link_module
from vedetta.api import create_app
from vedetta.hub.accounts import Accounts
from vedetta.hub.app import HOME_AWAY, NOT_ALLOWED, TRIES, TRIES_WINDOW_MS, create_hub
from vedetta.link import LinkRefused, clean_url, keep_linked, link

PASSWORD = "solo per le prove"
PHONE = "dead30000010"


class Site:
    """Il server online acceso su una porta libera, con due utenti."""

    def __init__(self, tmp_path):
        with socket.socket() as free:
            free.bind(("127.0.0.1", 0))
            self.host = f"127.0.0.1:{free.getsockname()[1]}"
        self.url = f"http://{self.host}"
        self.database = tmp_path / "hub.db"
        self.ms = 1_760_000_000_000
        accounts = Accounts(self.database)
        accounts.set_user("Anna", PASSWORD)
        accounts.set_user("Bruno", PASSWORD)
        accounts.close()

    @contextlib.asynccontextmanager
    async def open(self):
        app = create_hub(self.database, self.url, clock=lambda: self.ms / 1000)
        server = uvicorn.Server(uvicorn.Config(app, port=int(self.host.split(":")[1]), log_level="error"))
        running = asyncio.create_task(server.serve())
        while not server.started:
            await asyncio.sleep(0.01)
        try:
            yield
        finally:
            server.should_exit = True
            await running

    def browser(self, **headers):
        return httpx.AsyncClient(base_url=f"{self.url}/api/", headers={"Origin": self.url, **headers}, timeout=10)

    async def sign_in(self, browser, name="Anna", password=PASSWORD):
        return await browser.post("login", json={"name": name, "password": password})

    def live(self, browser, network_id):
        cookie = "; ".join(f"{k}={v}" for k, v in browser.cookies.items())
        return websockets.connect(f"ws://{self.host}/api/networks/{network_id}/live", origin=self.url, additional_headers={"Cookie": cookie})


@contextlib.asynccontextmanager
async def home(bench, site, hub_link):
    """Il programma di casa acceso e collegato."""
    host = "127.0.0.1:8321"

    async def idle():
        await bench.rounds(1)
        await bench.service.sweep()

    bench.service.run = idle
    app = create_app(lambda: bench.service, [host], beside=lambda service, app: keep_linked(service, app, host, hub_link))
    bench.service.close = lambda: None
    async with app.router.lifespan_context(app):
        yield app


async def connected(browser, network_id):
    for _ in range(300):
        if (await browser.get(f"networks/{network_id}/devices/internet/history?range=10m")).status_code == 200:
            return
        await asyncio.sleep(0.02)
    raise AssertionError("casa non collegata")


@pytest.fixture
def site(tmp_path, monkeypatch):
    monkeypatch.setattr(link_module, "RETRY_MIN_S", 0.05)
    return Site(tmp_path)


def run(scenario):
    async def limited():
        async with asyncio.timeout(20):
            await scenario()

    asyncio.run(limited())


async def linked(site, name="Anna"):
    hub_link = await asyncio.to_thread(link, site.url, name, PASSWORD, "Casa")
    async with site.browser() as browser:
        await site.sign_in(browser, name)
        return hub_link, (await browser.get("me")).json()["networks"][0]["id"]


def test_the_home_network_is_seen_and_managed_from_outside(bench, site):
    async def scenario():
        async with site.open():
            hub_link, network_id = await linked(site)
            async with home(bench, site, hub_link), site.browser() as browser:
                await site.sign_in(browser)
                assert (await browser.get("me")).json() == {"name": "Anna", "networks": [{"id": network_id, "name": "Casa"}]}
                await connected(browser, network_id)
                async with site.live(browser, network_id) as dashboard:
                    first = json.loads(await dashboard.recv())
                    assert {d["id"] for d in first["devices"]} >= {"internet", PHONE}
                    device = f"networks/{network_id}/devices/{PHONE}"
                    assert (await browser.patch(device, json={"name": "Telefono Anna"})).status_code == 204
                    while next(d for d in first["devices"] if d["id"] == PHONE)["name"] != "Telefono Anna":
                        first = json.loads(await dashboard.recv())
                    # I controlli sono quelli del programma di casa, con le stesse spiegazioni.
                    refused = await browser.delete(device)
                    assert (refused.status_code, refused.json()["detail"]) == (409, "Si può dimenticare solo chi non è in rete.")
                    assert (await browser.patch(device, json={"kind": "drago"})).status_code == 422

    run(scenario)
    assert bench.service.monitor.devices[PHONE].name == "Telefono Anna"


def test_nothing_leaves_home_while_nobody_watches(bench, site):
    async def scenario():
        sent = []
        async with site.open():
            hub_link, network_id = await linked(site)
            async with home(bench, site, hub_link), site.browser() as browser:
                await site.sign_in(browser)
                await connected(browser, network_id)
                real = websockets.ClientConnection.send

                async def spy(self, message, *more):
                    sent.append(message)
                    await real(self, message, *more)

                websockets.ClientConnection.send = spy
                try:
                    await bench.rounds(3)
                    await asyncio.sleep(0.1)
                    assert sent == []
                    async with site.live(browser, network_id) as dashboard:
                        await dashboard.recv()
                    await asyncio.sleep(0.2)
                    sent.clear()
                    await bench.rounds(3)
                    await asyncio.sleep(0.1)
                    assert sent == []
                finally:
                    websockets.ClientConnection.send = real

    run(scenario)


def test_others_cannot_see_or_touch_the_network(bench, site):
    async def scenario():
        async with site.open():
            hub_link, network_id = await linked(site)
            async with home(bench, site, hub_link), site.browser() as anna, site.browser() as bruno, site.browser() as nobody:
                await site.sign_in(anna)
                await connected(anna, network_id)
                assert (await site.sign_in(bruno, "Bruno")).status_code == 204
                assert (await bruno.get("me")).json()["networks"] == []
                for visitor, status in ((bruno, 404), (nobody, 401)):
                    assert (await visitor.get(f"networks/{network_id}/devices/internet/history?range=1h")).status_code == status
                    assert (await visitor.patch(f"networks/{network_id}/devices/{PHONE}", json={"name": "Mio"})).status_code == status
                    assert (await visitor.post(f"networks/{network_id}/search")).status_code == status
                    async with site.live(visitor, network_id) as dashboard:
                        with pytest.raises(websockets.ConnectionClosed):
                            await dashboard.recv()
                        assert dashboard.close_code == NOT_ALLOWED
                assert (await nobody.get("me")).status_code == 401
                # Dalla dashboard si arriva solo ai dispositivi, non al resto del programma di casa.
                assert (await anna.get(f"networks/{network_id}/live")).status_code == 404
                # Un altro sito aperto nel browser di chi è entrato.
                evil = {"Origin": "https://sito-qualunque.example"}
                assert (await anna.post(f"networks/{network_id}/search", headers=evil)).status_code == 403
                assert (await anna.post("logout", headers=evil)).status_code == 403

    run(scenario)
    assert bench.service.monitor.devices[PHONE].name is None


def test_leaving_stops_open_dashboards(bench, site):
    async def scenario():
        async with site.open():
            hub_link, network_id = await linked(site)
            async with home(bench, site, hub_link), site.browser() as browser:
                await site.sign_in(browser)
                await connected(browser, network_id)
                async with site.live(browser, network_id) as dashboard:
                    await dashboard.recv()
                    # Cambiando la password da un altro processo.
                    accounts = Accounts(site.database)
                    accounts.set_user("Anna", PASSWORD + "!")
                    accounts.close()
                    await bench.rounds(1)
                    with pytest.raises(websockets.ConnectionClosed):
                        while True:
                            await dashboard.recv()
                    assert dashboard.close_code == NOT_ALLOWED
                assert (await browser.get("me")).status_code == 401
                await site.sign_in(browser, password=PASSWORD + "!")
                assert (await browser.post("logout")).status_code == 204
                assert (await browser.get("me")).status_code == 401

    run(scenario)


def test_home_away_and_back(bench, site):
    async def scenario():
        hub_link = None
        async with site.open():
            hub_link, network_id = await linked(site)
            async with site.browser() as browser:
                await site.sign_in(browser)
                assert (await browser.post(f"networks/{network_id}/search")).status_code == 503
                async with site.live(browser, network_id) as dashboard:
                    with pytest.raises(websockets.ConnectionClosed):
                        await dashboard.recv()
                    assert dashboard.close_code == HOME_AWAY
        async with home(bench, site, hub_link):
            # Il server si riaccende dopo il programma di casa, che si ricollega da solo.
            await asyncio.sleep(0.2)
            async with site.open(), site.browser() as browser:
                await site.sign_in(browser)
                await connected(browser, network_id)

    run(scenario)


def test_linking_again_cuts_off_the_old_key(bench, site, caplog):
    async def scenario():
        async with site.open():
            old, network_id = await linked(site)
            async with home(bench, site, old), site.browser() as browser:
                await site.sign_in(browser)
                await connected(browser, network_id)
                await linked(site)
                while "non vale più" not in caplog.text:
                    await asyncio.sleep(0.02)
                assert (await browser.post(f"networks/{network_id}/search")).status_code == 503

    run(scenario)


def test_wrong_passwords_run_out(site):
    async def scenario():
        async with site.open(), site.browser() as browser:
            # Tutti insieme: non devono passare più tentativi di quelli concessi.
            answers = await asyncio.gather(*(site.sign_in(browser, "anna", f"sbagliata {i}") for i in range(TRIES + 5)))
            assert sorted(a.status_code for a in answers) == [401] * TRIES + [429] * 5
            assert (await site.sign_in(browser)).status_code == 429
            assert (await site.sign_in(browser, "Bruno")).status_code == 204
            unknown = await site.sign_in(browser, "Carla")
            assert (unknown.status_code, unknown.json()) == (401, answers[0].json())
            with pytest.raises(LinkRefused, match="Troppi"):
                await asyncio.to_thread(link, site.url, "Anna", PASSWORD, "Casa")
            site.ms += TRIES_WINDOW_MS + 1
            assert (await site.sign_in(browser)).status_code == 204

    run(scenario)


def test_cookie_and_headers(tmp_path):
    from fastapi.testclient import TestClient

    accounts = Accounts(tmp_path / "hub.db")
    accounts.set_user("Anna", PASSWORD)
    accounts.close()
    url = "https://vedetta.example"
    with TestClient(create_hub(tmp_path / "hub.db", url), base_url=url) as client:
        answer = client.post("/api/login", json={"name": "Anna", "password": PASSWORD}, headers={"Origin": url})
        cookie = answer.headers["set-cookie"].lower()
        assert all(part in cookie for part in ("httponly", "secure", "samesite=strict"))
        assert "frame-ancestors 'none'" in answer.headers["content-security-policy"]
        assert answer.headers["cache-control"] == "no-store"
        assert client.get("/api/me", headers={"Host": "altro.example"}).status_code == 403


def test_the_password_never_travels_in_the_clear():
    assert clean_url("vedetta.example/") == "https://vedetta.example"
    assert clean_url("http://127.0.0.1:8400") == "http://127.0.0.1:8400"
    with pytest.raises(LinkRefused):
        clean_url("http://vedetta.example")
