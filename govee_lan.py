"""Govee LAN API client - local UDP control, no cloud, no subscription.

Protocol (from Govee's official LAN API guide):
  - Discovery: send a multicast scan to 239.255.255.250:4001; devices reply on
    UDP 4002 with their IP / sku / device id.
  - Control: send commands via UDP to <device-ip>:4003.

Supports both whole-device control (turn/brightness/colorwc) and per-segment
DreamView ("razer") control for addressing individual LEDs of an RGBIC bar.
"""
import base64
import json
import socket
import struct
import time

# DreamView ("razer") mode enable/disable payloads (pre-encoded).
#   enable  = bytes BB 00 01 B1 01 0A
#   disable = bytes BB 00 01 B1 00 0B
_RAZER_ENABLE = "uwABsQEK"
_RAZER_DISABLE = "uwABsQAL"

# 5-byte header for a DreamView segment-colour packet: BB 00 FA B0 <mode>.
_DREAM_HEADER = [0xBB, 0x00, 0xFA, 0xB0]

MCAST_GRP = "239.255.255.250"
SCAN_PORT = 4001   # devices listen here for the multicast scan
RECV_PORT = 4002   # we listen here for scan replies
CTRL_PORT = 4003   # we send control commands here


def _local_ipv4s():
    """All non-loopback, non-APIPA IPv4 addresses of this PC."""
    ips = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ips.add(info[4][0])
    except OSError:
        pass
    try:  # the interface used for the default route
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ips.add(s.getsockname()[0])
        s.close()
    except OSError:
        pass
    return [ip for ip in ips if not ip.startswith(("127.", "169.254."))]


def discover(timeout=2.0, extra_ips=()):
    """Scan for Govee devices on EVERY local interface.

    Windows often sends multicast out of the wrong adapter (VirtualBox,
    Hyper-V, VPN...), so the scan is sent on each interface explicitly, plus a
    subnet broadcast and a direct unicast to any known device IPs.
    Returns a list of dicts like {"ip", "sku", "device", ...}, de-duped by IP.
    """
    recv = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    recv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    recv.bind(("", RECV_PORT))
    local_ips = _local_ipv4s()
    for ip in local_ips or ["0.0.0.0"]:
        try:
            mreq = struct.pack("=4s4s", socket.inet_aton(MCAST_GRP), socket.inet_aton(ip))
            recv.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, mreq)
        except OSError:
            pass
    recv.settimeout(0.4)

    scan = json.dumps({"msg": {"cmd": "scan", "data": {"account_topic": "reserve"}}}).encode()

    def _send_all():
        for ip in local_ips:
            try:
                s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
                s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 2)
                s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, socket.inet_aton(ip))
                s.bind((ip, 0))
                s.sendto(scan, (MCAST_GRP, SCAN_PORT))
                # subnet broadcast (assumes /24, the usual home network)
                s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
                s.sendto(scan, (ip.rsplit(".", 1)[0] + ".255", SCAN_PORT))
                s.close()
            except OSError:
                pass
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
        s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 2)
        try:
            s.sendto(scan, (MCAST_GRP, SCAN_PORT))  # default route, as before
        except OSError:
            pass
        for ip in extra_ips:
            try:
                s.sendto(scan, (ip, SCAN_PORT))
            except OSError:
                pass
        s.close()

    _send_all()
    resent = False
    devices = {}
    end = time.time() + timeout
    while time.time() < end:
        if not resent and time.time() > end - timeout / 2:
            _send_all()  # UDP is lossy: send the scan a second time
            resent = True
        try:
            data, _addr = recv.recvfrom(2048)
        except socket.timeout:
            continue
        try:
            payload = json.loads(data.decode())
            d = payload.get("msg", {}).get("data", {})
            if d.get("ip"):
                devices[d["ip"]] = d
        except (ValueError, KeyError):
            continue

    recv.close()
    return list(devices.values())


class GoveeDevice:
    """A single Govee device addressed by its LAN IP."""

    def __init__(self, ip, sku=None, name=None):
        self.ip = ip
        self.sku = sku
        self.name = name or sku or ip
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.failing = False

    def _send(self, obj):
        """Send one UDP datagram. Never raises on transient network errors
        (WinError 10055 buffer full, 10051/10065 unreachable after sleep or an
        adapter reset...): UDP is lossy by nature and the next frame follows a
        few ms later. Returns True if sent; `self.failing` tells the caller
        the lights are currently unreachable."""
        try:
            self._sock.sendto(json.dumps(obj).encode(), (self.ip, CTRL_PORT))
            self.failing = False
            return True
        except OSError:
            self.failing = True
            return False

    def turn(self, on):
        self._send({"msg": {"cmd": "turn", "data": {"value": 1 if on else 0}}})

    def brightness(self, value):
        v = int(max(0, min(100, value)))
        self._send({"msg": {"cmd": "brightness", "data": {"value": v}}})

    def color(self, r, g, b):
        # colorTemInKelvin must be 0 so the RGB colour is used (a non-zero temp
        # would override the colour with white).
        self._send({"msg": {"cmd": "colorwc", "data": {
            "color": {"r": int(r), "g": int(g), "b": int(b)},
            "colorTemInKelvin": 0,
        }}})

    # -- DreamView / per-segment control (the "razer" LAN protocol) ----------
    # Protocol verified against LedFx's working implementation. Put the device
    # into DreamView mode once (and keep it alive), then stream a packet of
    # per-segment RGB triplets. Segment colour is the only way to address the
    # individual LEDs of an RGBIC bar locally.

    def dreamview(self, on):
        self._send({"msg": {"cmd": "razer", "data": {"pt": _RAZER_ENABLE if on else _RAZER_DISABLE}}})

    def segments(self, colors, stretch=False):
        """Set per-segment colours. `colors` is an ordered list of (r,g,b).

        Packet: BB 00 FA B0 <mode> <count> <R G B per segment...> <XOR>.
        """
        mode = 0x01 if stretch else 0x00
        body = list(_DREAM_HEADER) + [mode, len(colors)]
        for r, g, b in colors:
            body += [int(r) & 0xFF, int(g) & 0xFF, int(b) & 0xFF]
        checksum = 0
        for byte in body:
            checksum ^= byte
        body.append(checksum)
        pt = base64.b64encode(bytes(body)).decode("ascii")
        self._send({"msg": {"cmd": "razer", "data": {"pt": pt}}})
