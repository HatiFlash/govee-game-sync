<p align="right"><b>English</b> · <a href="README.fr.md">Français</a></p>

# Govee Game Sync

**Free, 100% local screen-to-light sync for Govee RGBIC light bars.**
Your lights follow what's on your screen (games, movies, anything) — with **no cloud,
no account, no subscription**, and a tiny footprint.

<p align="center"><img src="docs/screenshot.png" alt="Govee Game Sync window" width="360"></p>

## Why use it instead of the official Govee app?

| | **Govee Game Sync** | Official Govee desktop app |
|---|---|---|
| Runs **100% locally** (UDP on your LAN) | ✅ | depends on the feature / account |
| Needs a Govee account, cloud or internet | ❌ never | account needed |
| Size on disk | **~30 MB** (single EXE, no install) | ~330 MB installed |
| Per-**segment** control (DreamView), up to 10 segments | ✅ one screen zone per LED segment | ✅ |
| Choose exactly which screen area each segment follows | ✅ | limited |
| Smoothing / saturation / brightness / FPS tuning | ✅ | partial |
| Free and open source (MIT) | ✅ | ❌ |
| Sim racing mode (iRacing flags + rev bar) | ✅ | ❌ |

*Local* means low latency (no round trip to a server) and everything keeps working
without internet. Nothing leaves your network — no telemetry, no screen content uploaded.

## Features

- 🔍 **Auto-discovery** of your Govee lights on the LAN
- 🖥️ **Pick the monitor** to follow (works on 4K / high-refresh screens)
- 🎨 **Per-segment layout**: map a screen rectangle to each LED segment, with a calibration helper ("Light it") to find the physical order
- 🎚️ **Tune the feel**: brightness, smoothing, saturation, FPS, with a **live preview** of the colours being sent
- 🧰 **Tray icon**: close the window and it **keeps syncing in the background**; right-click the icon to show / start / stop / quit
- 🚀 **Launch at Windows startup** (one checkbox) — starts hidden and syncs by itself
- 🔒 **Survives lock/unlock** of the Windows session (pauses, then resumes)
- 🏎️ **iRacing mode**: race flags + a rev/shift bar on your lights (optional, needs `pyirsdk`)
- ⚡ **DXGI screen capture** (GPU): **no mouse-cursor flicker and no loss of desktop smoothness** on 144/240 Hz monitors. The older GDI-based capture (`mss`) made the cursor flicker and dropped window dragging to 30–60 fps. After a lock, a sleep or a display change it waits for DXGI to come back; `mss` is only used on PCs where DXGI never works, and the status line says so.

## Quick start

1. In the **Govee Home** app: device → Settings → **LAN Control = ON**. PC and lights on the same network.
2. **[Download GoveeGameSync.exe](https://github.com/HatiFlash/govee-game-sync/releases/latest)** (Windows, no install) — or run from source: `pip install -r requirements.txt` then `python app.py` (or build the EXE, see below)
3. In the app: **Discover lights** → choose the **capture monitor** → set segments/layout → **Apply layout** → **Start**.
4. (Optional) tick **Launch at Windows startup**.

Build your own EXE: double-click `build_exe.bat` → `dist\GoveeGameSync.exe` (its `config.json` is saved next to the EXE).

## Command-line scripts (optional)

The original scripts still work without the GUI:
- `python sync.py` — run the sync using `config.json`
- `python discover.py` — find your lights on the LAN
- `python calibrate.py` — light each segment in turn to map physical order
- `python debug_capture.py` — check which monitor the capture sees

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

### `iracing` — sim telemetry (DNR-style rev bar + flags)

Drives your bars straight from **iRacing's live telemetry** (shared memory)
instead of the screen — a free take on DNR's sim lighting.

**Requirements:**
- iRacing installed and **running** (in a session, on track).
- `pip install pyirsdk` — this is **optional**; the rest of the app works
  without it. iRacing mode just reports it's missing and idles until installed.

**What it shows (same segment layout as screen sync):**
- **Race flags** override everything and paint the whole bar:
  green = green, yellow/caution = flashing amber, blue = blue, white = white,
  black = red, checkered = alternating black/white.
- **Rev / shift bar** otherwise: segments light left-to-right (your physical
  order) as RPM rises, ramping **green → yellow → red**, and **flash all-red**
  at/over the shift point. Shift RPM comes from the car
  (`DriverCarSLShiftRPM`); if unavailable it falls back to
  `shift_rpm_fallback` (default 7500).
- **Not on track / on pit road** -> a dim idle glow.

**How to select it:** in the app, pick **Mode: iRacing** (top of the window),
then **Start**. You still need a device + **Apply layout** done first (the rev
bar uses those segments). Or set `"mode": "iracing"` in `config.json`.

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
| `mode` | `segments` (per-LED), `ambient` (one colour per bar), or `iracing` (sim telemetry). |
| `shift_rpm_fallback` | iRacing mode: shift RPM used when the car's value is unavailable (default 7500). |
| `flag_colors` | iRacing mode: optional RGB overrides per flag (`green`, `yellow`, `blue`, `white`, `black`, `checkered_a`, `checkered_b`). |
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
