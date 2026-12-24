import json
from pathlib import Path

import pytest

from vedetta.model import Identity, to_json
from vedetta.monitor import Monitor, Ping

CASES = json.loads((Path(__file__).parents[2] / "shared/monitor-cases.json").read_text("utf-8"))["cases"]


@pytest.mark.parametrize("case", CASES, ids=[c["name"] for c in CASES])
def test_shared_cases(case):
    monitor = Monitor(**({"left_after": case["leftAfter"]} if "leftAfter" in case else {}))
    net = [Identity(**({"ip": "10.0.0.1", "name": d["id"], "watched": True} | d)) for d in case["devices"]]
    at = 0
    for step in case["steps"]:
        before = len(monitor.events)
        for times, answers in step["rounds"]:
            for _ in range(times):
                at += 1000
                monitor.observe(at, [
                    Ping(d, a if isinstance(a := answers.get(d.id), int | float) else None, silent=a == "arp")
                    for d in net if answers.get(d.id) != "skip"
                ])
        fresh = [to_json(e) for e in monitor.events][: len(monitor.events) - before][::-1]
        assert [{k: v for k, v in e.items() if k not in ("id", "at")} for e in fresh] == step["events"]
        for id_, expected in step.get("devices", {}).items():
            device = to_json(monitor.devices[id_])
            assert {k: device[k] for k in expected} == expected


def test_change_and_unwatch():
    monitor = Monitor()
    plug = Identity("plug", "10.0.0.9", known=False, watched=True)
    for at in range(20):
        monitor.observe(at, [Ping(plug, 5)])
    monitor.change("plug", {"tag": "Cucina"}, 29)
    assert not monitor.devices["plug"].known
    monitor.change("plug", {"name": "Presa"}, 30)
    monitor.change("plug", {"name": "Presa cucina", "kind": "speaker"}, 31)
    plug_now = monitor.devices["plug"]
    assert (plug_now.name, plug_now.kind, plug_now.tag, plug_now.known) == ("Presa cucina", "speaker", "Cucina", True)
    assert [e.kind for e in monitor.events] == ["recognised", "new"]
    for at in range(40, 50):
        monitor.observe(at, [Ping(plug, 300)])
    assert monitor.devices["plug"].status == "degraded"
    monitor.change("plug", {"watched": False}, 51)
    assert monitor.devices["plug"].status == "online"


def test_chosen_uplinks_win_over_the_first_ones():
    net = [
        Identity("switch", "10.0.0.2", watched=True), Identity("ap", "10.0.0.3", via="switch", watched=True),
        Identity("tv", "10.0.0.4", via="switch", watched=True),
    ]
    monitor = Monitor()

    def rounds(start, up):
        for at in range(start, start + 5):
            monitor.observe(at, [Ping(d, 1 if d.id in up else None) for d in net])

    rounds(0, ("switch", "ap", "tv"))
    monitor.change("tv", {"via": "ap"}, 5)
    rounds(5, ("switch",))
    assert [(e.device_id, e.kind, e.isolated) for e in monitor.events] == [("ap", "down", 1)]


def test_forgotten_carrier_leaves_the_others_connected():
    monitor = Monitor()
    net = [Identity("switch", "10.0.0.2"), Identity("ap", "10.0.0.3", via="switch", known=False), Identity("tv", "10.0.0.4", via="ap")]
    monitor.observe(1, [Ping(d, 1) for d in net])
    monitor.forget("ap")
    assert {d.id: d.via for d in monitor.devices.values()} == {"switch": None, "tv": "switch"}
    assert not monitor.events
