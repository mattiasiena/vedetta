import pytest

from vedetta.identify import guess_kind, short_hostname, vendor_of


@pytest.mark.parametrize(("hostname", "vendor", "kind"), [
    ("espressif", "iRobot", "vacuum"),
    ("dreame_vacuum_r1234", None, "vacuum"),
    ("Modem-AP-A1B2C3", None, "ap"),
    ("iPhone", None, "phone"),
    ("A22-di-Anna", None, "phone"),
    (None, "TPVision", "tv"),
    (None, "Amazon", "speaker"),
    ("HPA1B2C3", "HP", "printer"),
    ("DESKTOP-4F2K", "Intel", "desktop"),
    ("esp-a1b2c3", "Espressif", "unknown"),
    (None, None, "unknown"),
])
def test_guess_kind(hostname, vendor, kind):
    assert guess_kind(hostname, vendor) == kind


def test_vendor():
    assert vendor_of("20:B0:01:00:00:01") == "Technicolor"
    assert vendor_of("74:D4:23:00:00:01") == "Amazon"
    assert vendor_of("F6:7F:AA:00:00:01") is None, "MAC casuale"
    assert vendor_of("22:B0:01:00:00:01") == "Technicolor", "seconda rete dello stesso modem"
    assert vendor_of("00:AE:F7:00:00:01") is None, "assente dal registro"


def test_short_hostname():
    assert short_hostname("iPhone.homenet.example.it", "192.168.1.5") == "iPhone"
    assert short_hostname("192.168.1.5", "192.168.1.5") is None
    assert short_hostname(None, "192.168.1.5") is None
