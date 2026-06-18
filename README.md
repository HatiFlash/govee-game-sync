# Govee Game Sync

A **free, local** screen-to-light sync for Govee bars — no cloud, no subscription.
It captures your screen and streams matching colours to your Govee light bars over
Govee's **LAN API**, so the lights react to *any* game or content.

## The app (recommended)

Run the GUI — it does discovery, monitor selection, segment calibration, layout,
tuning, and Start/Stop all in one window:

```
pip install -r requirements.txt
python app.py
```

**In-app setup:**
1. **Discover lights** — finds your Govee bar on the LAN.
2. **Capture monitor** — pick the screen to sync from.
3. **Segments & layout** — set total segments; use **Test a segment** to see which
   physical LED each index is, type the **left-to-right order**, set the strip
   position, then **Apply layout**.
4. **Feel** — brightness / smoothing / saturation / FPS.
5. **Start**. The live preview shows what's being sent.

### Build a standalone EXE

Double-click **`build_exe.bat`** (or run the PyInstaller line inside it). The result
is `dist\GoveeGameSync.exe` — a single file your daughter can run with no Python
installed. Its `config.json` is saved next to the EXE.

## Command-line scripts (optional)

The original scripts still work without the GUI:

A free alternative to subscription tools (e.g. DNR's Govee service). It uses the
same **DreamView LAN** mechanism DNR/SimHub use, so it can drive **individual LED
segments** — and it's local UDP, avoiding the multi-second lag of Govee's *cloud*.

## Modes

### `segments` (default) — per-segment, DNR-style
Maps a **screen rectangle to each LED segment**. Your bars have 3 segments each,
so 2 bars = **6 regions** you place anywhere on screen. Uses Govee's DreamView
("razer") LAN protocol. Up to 10 segments per device (a Govee firmware cap).

### `ambient` — one colour per whole bar
Simpler fallback using the basic LAN API: a single averaged colour per bar (or a
left/right split across two bars). No per-segment control.

> **The packet protocol is verified byte-for-byte against LedFx's working
> implementation** — enable `BB 00 01 B1 01 0A`, colours
> `BB 00 FA B0 <mode> <count> <RGB…> <XOR>`.

## Setup

1. **Enable LAN Control** on each bar: Govee Home app → device → Settings →
   **LAN Control** (on). PC and lights on the same Wi-Fi/subnet.
2. Install Python 3.10+ and deps: `pip install -r requirements.txt`
3. **Find your lights:** `python discover.py`
   - This shows each device's IP and **whether your two bars are one LAN device
     or two** — which decides how segments are addressed (see below).
   - Give each light a **DHCP reservation** in your router so its IP is stable.

## Run

```
python sync.py
```
Ctrl+C stops and releases DreamView mode (bars return to normal app control).

## Configuring the 6 regions

By default (`"devices": []`) the app auto-discovers and lays out segments evenly
across the bottom of the screen. To **place each segment precisely**, list your
device(s) and a rectangle per segment. Rectangles are fractions of the screen
(`x`,`y` = top-left, `w`,`h` = size, all 0..1).

**If your two bars are ONE LAN device** (one IP) — 6 segments in one packet:
```json
"devices": [
  { "ip": "192.168.1.23", "segments": [
    {"x":0.00,"y":0.6,"w":0.166,"h":0.4},
    {"x":0.166,"y":0.6,"w":0.166,"h":0.4},
    {"x":0.333,"y":0.6,"w":0.166,"h":0.4},
    {"x":0.50,"y":0.6,"w":0.166,"h":0.4},
    {"x":0.666,"y":0.6,"w":0.166,"h":0.4},
    {"x":0.833,"y":0.6,"w":0.166,"h":0.4}
  ]}
]
```

**If they are TWO LAN devices** (two IPs) — 3 segments each:
```json
"devices": [
  { "ip": "192.168.1.23", "segments": [ {"x":0.0,"y":0.6,"w":0.166,"h":0.4}, {"x":0.166,"y":0.6,"w":0.166,"h":0.4}, {"x":0.333,"y":0.6,"w":0.166,"h":0.4} ] },
  { "ip": "192.168.1.24", "segments": [ {"x":0.5,"y":0.6,"w":0.166,"h":0.4}, {"x":0.666,"y":0.6,"w":0.166,"h":0.4}, {"x":0.833,"y":0.6,"w":0.166,"h":0.4} ] }
]
```

**Segment order matters** and is physical: segment 0 is one end of the bar, the
last is the other. If a region lights the wrong LED, reorder the `segments` list
until on-screen position matches the bar. (Easiest calibration: set each segment
to a solid colour and see which LED lights — a calibration helper is on the roadmap.)

## config.json keys

| Key | Meaning |
|-----|---------|
| `mode` | `segments` (per-LED) or `ambient` (one colour per bar). |
| `fps` | Capture/update rate (30 is a good start). |
| `brightness` | 0–100, set at startup. |
| `smoothing` | 0 = instant/snappy, 0.9 = very smooth (more lag). |
| `saturation` | >1 boosts colour punch (1.3 default). |
| `keepalive_sec` | How often to re-arm DreamView mode (segments). |
| `monitor` | Which display to capture (1 = primary). |
| `default_segments_per_device` | Auto-layout segment count per bar when `segments` not given. |
| `devices` | Manual device + region map (see above). Empty = auto. |

## Troubleshooting

- **No devices found:** LAN Control on? Same subnet? Router blocking multicast
  (disable "AP/client isolation")?
- **Nothing changes in segment mode:** confirm the model is DreamView-capable
  (it streams in the Govee app's DreamView/Music mode). Try `mode: "ambient"` to
  confirm basic control works first.
- **Wrong LED lights:** reorder the `segments` list (physical order).
- **Laggy:** lower `smoothing`, raise `fps`. **Flickery:** raise `smoothing`.

## Roadmap

- Calibration helper (light each segment in turn to map physical order).
- Optional **telemetry mode** for sims (iRacing shared memory → flags/RPM colours).
- Tiny tray UI / one-click launcher for non-technical users.
