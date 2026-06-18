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


def discover(timeout=2.0):
    """Broadcast a scan and collect replying Govee devices.

    Returns a list of dicts like {"ip", "sku", "device", ...}, de-duped by IP.
    """
    recv = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    recv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    recv.bind(("", RECV_PORT))
    # Join the multicast group so we receive the devices' replies.
    mreq = struct.pack("=4sl", socket.inet_aton(MCAST_GRP), socket.INADDR_ANY)
    recv.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, mreq)
    recv.settimeout(0.4)

    send = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    send.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 2)
    scan = json.dumps({"msg": {"cmd": "scan", "data": {"account_topic": "reserve"}}}).encode()
    send.sendto(scan, (MCAST_GRP, SCAN_PORT))

    devices = {}
    end = time.time() + timeout
    while time.time() < end:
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
    send.close()
    return list(devices.values())


class GoveeDevice:
    """A single Govee device addressed by its LAN IP."""

    def __init__(self, ip, sku=None, name=None):
        self.ip = ip
        self.sku = sku
        self.name = name or sku or ip
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

    def _send(self, obj):
        self._sock.sendto(json.dumps(obj).encode(), (self.ip, CTRL_PORT))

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
