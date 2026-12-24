"""Come si interroga la rete: ping e ARP con le funzioni di Windows, senza permessi di amministratore."""

import ctypes
import http.client
import ipaddress
import os
import socket
import ssl
import struct
import time
from ctypes import wintypes
from dataclasses import dataclass

import psutil

from .identify import clean_mac, short_hostname

_api = ctypes.WinDLL("iphlpapi", use_last_error=True)

_IF_TYPE_WIFI = 71
_IF_TYPE_ETHERNET = 6


class _IpOptions(ctypes.Structure):
    _fields_ = [
        ("ttl", ctypes.c_ubyte), ("tos", ctypes.c_ubyte), ("flags", ctypes.c_ubyte),
        ("size", ctypes.c_ubyte), ("data", ctypes.c_void_p),
    ]


class _EchoReply(ctypes.Structure):
    _fields_ = [
        ("address", wintypes.DWORD), ("status", wintypes.DWORD), ("rtt", wintypes.DWORD),
        ("data_size", wintypes.WORD), ("reserved", wintypes.WORD), ("data", ctypes.c_void_p), ("options", _IpOptions),
    ]


class _Route(ctypes.Structure):
    _fields_ = [
        (name, wintypes.DWORD)
        for name in ("dest", "mask", "policy", "next_hop", "if_index", "type", "proto", "age", "next_as", "m1", "m2", "m3", "m4", "m5")
    ]


class _Interface(ctypes.Structure):
    _fields_ = [
        ("name", wintypes.WCHAR * 256), ("index", wintypes.DWORD), ("type", wintypes.DWORD), ("mtu", wintypes.DWORD),
        ("speed", wintypes.DWORD), ("mac_length", wintypes.DWORD), ("mac", ctypes.c_ubyte * 8), ("rest", wintypes.DWORD * 14),
        ("description", ctypes.c_ubyte * 256),
    ]


_api.IcmpCreateFile.restype = wintypes.HANDLE
_api.IcmpCloseHandle.argtypes = [wintypes.HANDLE]
_api.IcmpSendEcho.argtypes = [
    wintypes.HANDLE, wintypes.DWORD, ctypes.c_char_p, wintypes.WORD, ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD,
]
_api.SendARP.argtypes = [wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, ctypes.POINTER(wintypes.ULONG)]
_api.GetBestRoute.argtypes = [wintypes.DWORD, wintypes.DWORD, ctypes.POINTER(_Route)]
_api.GetIfEntry.argtypes = [ctypes.POINTER(_Interface)]

_PAYLOAD = b"vedetta"


def _pack(ip: str) -> int:
    return struct.unpack("<I", socket.inet_aton(ip))[0]


def ping(ip: str, timeout_ms: int = 1000) -> float | None:
    """Millisecondi per la risposta, None se non arriva."""
    handle = _api.IcmpCreateFile()
    buffer = ctypes.create_string_buffer(ctypes.sizeof(_EchoReply) + len(_PAYLOAD) + 24)
    try:
        start = time.perf_counter()
        count = _api.IcmpSendEcho(handle, _pack(ip), _PAYLOAD, len(_PAYLOAD), None, buffer, len(buffer), timeout_ms)
        elapsed = (time.perf_counter() - start) * 1000
    finally:
        _api.IcmpCloseHandle(handle)
    reply = _EchoReply.from_buffer(buffer)
    if not count or reply.status != 0 or reply.address != _pack(ip):
        return None
    # Il cronometro ha i decimali ma include l'attesa del thread. Windows dà solo millisecondi interi, tagliati:
    # se il cronometro li supera si usa il centro di quel millisecondo.
    return round(elapsed if elapsed < reply.rtt + 1 else reply.rtt + 0.5, 1)


def arp(ip: str) -> str | None:
    """Il MAC di chi risponde a quell'indirizzo, None se non risponde nessuno. Può impiegare qualche secondo."""
    mac = (ctypes.c_ubyte * 8)()
    length = wintypes.ULONG(8)
    if _api.SendARP(_pack(ip), 0, mac, ctypes.byref(length)) != 0 or length.value != 6:
        return None
    return clean_mac(bytes(mac[:6]).hex())


def hostname(ip: str) -> str | None:
    try:
        return socket.gethostbyaddr(ip)[0]
    except OSError:
        return None


def address_towards(ip: str) -> str | None:
    """L'indirizzo di questo computer sulla rete da cui si raggiunge ip. Non manda nessun pacchetto."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        try:
            probe.connect((ip, 9))
            return probe.getsockname()[0]
        except OSError:
            return None


# Modem e stampanti firmano da soli il proprio certificato. Qui si guarda solo se una pagina c'è, senza mandare niente.
_ANY_CERTIFICATE = ssl._create_unverified_context()
_PAGE_WAIT_S = 2


def web_page(ip: str) -> str | None:
    """L'indirizzo della pagina con cui si configura il dispositivo, se ne ha una."""
    for scheme in ("http", "https"):
        if scheme == "http":
            connection = http.client.HTTPConnection(ip, timeout=_PAGE_WAIT_S)
        else:
            connection = http.client.HTTPSConnection(ip, timeout=_PAGE_WAIT_S, context=_ANY_CERTIFICATE)
        try:
            connection.request("GET", "/")
            answer = connection.getresponse()
            # Un accesso negato o un rimando sono comunque una pagina da aprire; un errore no.
            is_page = answer.status < 400 and "html" in answer.getheader("Content-Type", "")
            if is_page or answer.status in (301, 302, 303, 307, 308, 401):
                return f"{scheme}://{ip}/"
        except (OSError, http.client.HTTPException):
            continue
        finally:
            connection.close()
    return None


def wake(mac: str, broadcast: str) -> None:
    """Il segnale di accensione (Wake-on-LAN): sei byte FF e sedici volte il MAC, a tutta la rete."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sender:
        sender.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        sender.sendto(b"\xff" * 6 + bytes.fromhex(mac.replace(":", "")) * 16, (broadcast, 9))


@dataclass(frozen=True, slots=True)
class Network:
    """La rete da controllare, vista da questo computer."""

    subnet: ipaddress.IPv4Network
    gateway: str
    gateway_mac: str
    gateway_name: str | None
    address: str
    mac: str
    link: str | None
    hostname: str
    portable: bool


class NoNetwork(Exception):
    pass


# Più di mille indirizzi non è una rete di casa, e cercarli tutti ogni minuto sarebbe troppo.
_LARGEST_PREFIX = 22


def current_network() -> Network:
    route = _Route()
    if _api.GetBestRoute(_pack("1.1.1.1"), 0, ctypes.byref(route)) != 0 or route.next_hop == 0:
        raise NoNetwork("Non trovo il modem. Controlla di essere collegato alla rete; se usi una VPN, spegnila.")
    gateway = socket.inet_ntoa(struct.pack("<I", route.next_hop))
    address = address_towards(gateway)
    masks = [a.netmask for group in psutil.net_if_addrs().values() for a in group if a.family == socket.AF_INET and a.address == address]
    if not address or not masks:
        raise NoNetwork("Non riesco a leggere l'indirizzo di questo computer sulla rete.")
    subnet = ipaddress.IPv4Network(f"{address}/{masks[0]}", strict=False)
    if subnet.prefixlen < _LARGEST_PREFIX:
        subnet = ipaddress.IPv4Network(f"{address}/24", strict=False)
    gateway_mac = arp(gateway)
    if not gateway_mac:
        raise NoNetwork(f"Il modem {gateway} non risponde.")

    interface = _Interface(index=route.if_index)
    known = _api.GetIfEntry(ctypes.byref(interface)) == 0
    link = {_IF_TYPE_WIFI: "wifi", _IF_TYPE_ETHERNET: "wired"}.get(interface.type) if known else None
    return Network(
        subnet=subnet, gateway=gateway, gateway_mac=gateway_mac, gateway_name=short_hostname(hostname(gateway), gateway),
        address=address,
        mac=clean_mac(bytes(interface.mac[:6]).hex()) if known else "",
        link=link, hostname=os.environ.get("COMPUTERNAME", socket.gethostname()), portable=psutil.sensors_battery() is not None,
    )
