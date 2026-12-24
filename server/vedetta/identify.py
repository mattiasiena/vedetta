"""Capisce che cos'è un dispositivo da indirizzo MAC e nome in rete. Non chiede niente a servizi esterni."""

import re

from netaddr import EUI
from netaddr.core import AddrFormatError, NotRegisteredError

# Parole che nel registro dei produttori seguono il nome vero e proprio.
_COMPANY_WORDS = {
    "inc", "ltd", "llc", "co", "corp", "corporation", "company", "limited", "gmbh", "ag", "bv", "nv", "sa", "spa", "ab", "oy",
    "technologies", "technology", "tech", "electronics", "electronic", "delivery", "europe", "belgium", "international",
    "communications", "communication", "industries", "industrial", "systems", "trading", "digital", "mobile", "group",
}

# In ordine: vince la prima regola che corrisponde a nome in rete e produttore, scritti insieme in minuscolo.
_KIND_RULES = [
    ("ap", r"\bap\b|access.?point|repeater|extender"),
    ("vacuum", r"vacuum|roomba|irobot|roborock|dreame|ecovacs"),
    ("phone", r"iphone|ipad|android|galaxy|pixel|redmi|realme|xiaomi.?\d|oppo|oneplus|huawei.?p|\ba\d{2}\b|\bs\d{2}\b"),
    ("tv", r"\btv\b|tpvision|bravia|chromecast|roku|smart.?tv|firetv"),
    ("printer", r"printer|brother|epson|canon|lexmark|^hp[0-9a-f]{6}\b|officejet|laserjet|deskjet"),
    ("nas", r"\bnas\b|synology|qnap|diskstation"),
    ("camera", r"camera|ipcam|reolink|hikvision|dahua|arlo|ezviz|foscam"),
    ("thermostat", r"thermostat|termostato|\btado|netatmo|ecobee"),
    ("speaker", r"amazon|\becho\b|alexa|sonos|homepod|google.?home"),
    ("server", r"raspberry|\bserver\b|proxmox|homeassistant"),
    ("laptop", r"macbook|laptop|notebook|portatile|thinkpad"),
    ("desktop", r"desktop|\bpc\b|workstation|imac"),
    ("switch", r"\bswitch\b"),
]


def clean_mac(mac: str) -> str:
    return ":".join(re.findall("..", re.sub("[^0-9A-F]", "", mac.upper())))


def is_random(mac: str) -> bool:
    """I telefoni usano un MAC inventato per ogni rete: non dice chi li ha prodotti."""
    return bool(int(mac[:2], 16) & 2)


def vendor_of(mac: str) -> str | None:
    if is_random(mac):
        # Modem e access point usano per le reti in più il proprio MAC con quel bit acceso: spegnendolo torna il produttore.
        # Un MAC davvero casuale corrisponde a un produttore meno di una volta su cento.
        mac = f"{int(mac[:2], 16) & ~2:02X}{mac[2:]}"
    try:
        words = EUI(mac).oui.registration().org.replace(",", " ").split()
    except (NotRegisteredError, AddrFormatError):
        return None
    while len(words) > 1 and words[-1].lower().replace(".", "") in _COMPANY_WORDS:
        words.pop()
    return " ".join(words)


def short_hostname(hostname: str | None, ip: str) -> str | None:
    """Solo la prima parte: il resto è il dominio che aggiunge il modem."""
    if not hostname or hostname == ip:
        return None
    return hostname.split(".")[0] or None


def guess_kind(hostname: str | None, vendor: str | None) -> str:
    text = " ".join(filter(None, (hostname, vendor))).lower().replace("_", " ").replace("-", " ")
    return next((kind for kind, pattern in _KIND_RULES if re.search(pattern, text)), "unknown")
