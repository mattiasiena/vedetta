import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from vedetta.api import create_app

HOST = "127.0.0.1:8321"
HERE = {"origin": f"http://{HOST}"}


@pytest.fixture
def client(tmp_path, monkeypatch):
    from conftest import Bench

    # Le ricerche vere partono da sole: qui bastano i tre dispositivi fissi.
    made = []

    def make():
        bench = Bench(tmp_path / "api.db")
        made.append(bench)

        async def idle():
            await bench.rounds(2)

        bench.service.run = idle
        return bench.service

    with TestClient(create_app(make, [HOST]), base_url=f"http://{HOST}") as client:
        with client.websocket_connect("/api/live", headers={"host": HOST, **HERE}) as socket:
            while not socket.receive_json()["devices"]:
                pass
        yield client


def snapshot(client):
    with client.websocket_connect("/api/live", headers={"host": HOST, **HERE}) as socket:
        return socket.receive_json()


def test_snapshot_has_the_names_the_dashboard_expects(client):
    data = snapshot(client)
    assert set(data) == {"at", "network", "paused", "searching", "devices", "events"}
    assert set(data["devices"][0]) == {
        "id", "name", "hostname", "ip", "mac", "vendor", "kind", "via", "link", "known", "watched",
        "status", "cause", "since", "firstSeen", "rtt", "silent", "loss", "tag", "web",
    }


def test_change_and_history(client):
    assert client.patch("/api/devices/internet", json={"name": "  Fuori casa ", "watched": False}, headers=HERE).status_code == 204
    internet = next(d for d in snapshot(client)["devices"] if d["id"] == "internet")
    assert (internet["name"], internet["watched"], internet["kind"]) == ("Fuori casa", False, "internet")
    points = client.get("/api/devices/internet/history?range=10m").json()
    assert points[0] == {"at": points[0]["at"], "avg": 16.0, "min": 16.0, "max": 16.0, "sent": 1, "lost": 0}


@pytest.mark.parametrize(("path", "body", "status"), [
    ("/api/devices/nessuno", {"watched": True}, 404),
    ("/api/devices/internet", {"name": "   "}, 422),
    ("/api/devices/internet", {"name": "x" * 41}, 422),
    ("/api/devices/internet", {"kind": "drago"}, 422),
    ("/api/devices/internet", {"kind": "router"}, 422),
    ("/api/devices/internet", {"name": None}, 422),
    ("/api/devices/internet", {"tag": "x" * 25}, 422),
    ("/api/devices/internet", {"via": "nessuno"}, 409),
])
def test_refuses_nonsense(client, path, body, status):
    assert client.patch(path, json=body, headers=HERE).status_code == status


def test_tag_can_be_removed(client):
    for sent, kept in ((" Studio ", "Studio"), ("", None), ("Studio", "Studio"), (None, None)):
        assert client.patch("/api/devices/internet", json={"tag": sent}, headers=HERE).status_code == 204
        assert next(d for d in snapshot(client)["devices"] if d["id"] == "internet")["tag"] == kept


def test_actions(client):
    assert client.post("/api/search", headers=HERE).status_code == 204
    assert snapshot(client)["searching"]
    refused = client.delete("/api/devices/internet", headers=HERE)
    assert (refused.status_code, refused.json()) == (409, {"detail": "Si può dimenticare solo chi non è in rete."})
    assert client.post("/api/devices/20b001000001/wake", headers=HERE).status_code == 204
    assert client.post("/api/devices/nessuno/wake", headers=HERE).status_code == 404


def test_other_sites_are_kept_out(client):
    evil = {"origin": "https://sito-qualunque.example"}
    for headers in (evil, {}):
        assert client.post("/api/search", headers=headers).status_code == 403
        assert client.post("/api/devices/internet/wake", headers=headers).status_code == 403
        assert client.delete("/api/devices/internet", headers=headers).status_code == 403
    assert client.patch("/api/devices/internet", json={"watched": False}, headers=evil).status_code == 403
    assert client.patch("/api/devices/internet", json={"watched": False}).status_code == 403
    assert client.get("/api/devices/internet/history?range=1h", headers=evil).status_code == 403
    # Un dominio altrui che punta a questo computer.
    assert client.get("/api/devices/internet/history?range=1h", headers={"host": "sito-qualunque.example"}).status_code == 403
    for headers in ({"host": HOST, **evil}, {"host": HOST}):
        with pytest.raises(WebSocketDisconnect), client.websocket_connect("/api/live", headers=headers) as socket:
            socket.receive_json()
