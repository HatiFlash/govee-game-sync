"""Screen -> Govee sync. Captures the screen and streams colour to your Govee
bars over the LAN API. Works with ANY game or content (no telemetry needed).

Two modes (set "mode" in config.json):
  - "segments": per-segment DreamView control. Map a screen rectangle to each
    LED segment (e.g. 3 per bar x 2 bars = 6 regions). This is the DNR-style mode.
  - "ambient":  one averaged colour per whole bar (basic LAN API).

    python sync.py        (Ctrl+C to stop)
"""
import colorsys
import json
import os
import sys
import time

import numpy as np
import mss

from capture import list_monitors
from govee_lan import discover, GoveeDevice

CONFIG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json")

DEFAULTS = {
    "mode": "segments",     # "segments" or "ambient"
    "fps": 30,
    "brightness": 80,
    "smoothing": 0.5,       # 0 = instant, 0.9 = very smooth/laggy
    "saturation": 1.3,
    "min_delta": 5,         # ambient only: skip send if colour barely changed
    "keepalive_sec": 2.0,   # segments: re-arm DreamView mode this often
    "monitor": 1,
    "edge_fraction": 0.45,  # ambient L/R split width
    "default_segments_per_device": 3,
    "devices": [],          # see README; each: {"ip", "zone"|"segments"|"seg_count"}
}


def load_config():
    cfg = dict(DEFAULTS)
    if os.path.exists(CONFIG_PATH):
        try:
            with open(CONFIG_PATH) as f:
                cfg.update(json.load(f))
        except ValueError as e:
            print(f"config.json is invalid JSON ({e}); using defaults.")
    return cfg


def average_color(region, saturation):
    """Average a BGRA region (H,W,4) -> (r, g, b) with a saturation boost."""
    if region.size == 0:
        return 0.0, 0.0, 0.0
    sample = region[::4, ::4, :3]
    b, g, r = (float(x) for x in sample.reshape(-1, 3).mean(axis=0))
    if saturation != 1.0:
        h, s, v = colorsys.rgb_to_hsv(r / 255.0, g / 255.0, b / 255.0)
        s = min(1.0, s * saturation)
        r, g, b = (c * 255.0 for c in colorsys.hsv_to_rgb(h, s, v))
    return r, g, b


def rect_slice(frame, rect):
    """Slice a fractional rect {x,y,w,h} (0..1) out of a captured frame."""
    h, w = frame.shape[:2]
    x0 = int(rect["x"] * w)
    y0 = int(rect["y"] * h)
    x1 = int((rect["x"] + rect["w"]) * w)
    y1 = int((rect["y"] + rect["h"]) * h)
    return frame[max(0, y0):y1, max(0, x0):x1]


def auto_segments(count, tile_x, tile_w, y=0.55, h=0.45):
    """Evenly tile `count` segments horizontally across a screen column."""
    seg_w = tile_w / count
    return [{"x": tile_x + i * seg_w, "y": y, "w": seg_w, "h": h} for i in range(count)]


def build_segment_targets(cfg):
    """Return [(GoveeDevice, [rect, ...]), ...] for segment mode."""
    entries = cfg["devices"]
    if not entries:
        print("Discovering Govee devices...")
        found = sorted(discover(timeout=2.0), key=lambda d: d["ip"])
        if not found:
            print("No devices found - see discover.py for the checklist.")
            sys.exit(1)
        entries = [{"ip": d["ip"], "sku": d.get("sku")} for d in found]

    n = len(entries)
    targets = []
    for i, e in enumerate(entries):
        dev = GoveeDevice(e["ip"], e.get("sku"))
        if e.get("segments"):
            segs = e["segments"]
        else:
            # Auto-tile: this device owns column i of n; default count covers a
            # single bar (one device that is actually both bars gets more).
            count = e.get("seg_count", cfg["default_segments_per_device"] * (2 if n == 1 else 1))
            segs = auto_segments(count, tile_x=i / n, tile_w=1.0 / n)
        print(f"  {dev.ip} -> {len(segs)} segment(s)")
        targets.append((dev, segs))
    return targets


def run_segments(cfg):
    targets = build_segment_targets(cfg)
    for dev, _segs in targets:
        dev.turn(True)
        dev.brightness(cfg["brightness"])
        dev.dreamview(True)

    smoothing = float(cfg["smoothing"])
    frame_time = 1.0 / max(1, cfg["fps"])
    keepalive = float(cfg["keepalive_sec"])
    sat = cfg["saturation"]
    smoothed = {}   # (ip, idx) -> (r,g,b)
    last_arm = time.time()

    total = sum(len(s) for _d, s in targets)
    print(f"\nSegment sync: {len(targets)} device(s), {total} segments at {cfg['fps']} fps. Ctrl+C to stop.\n")
    with mss.mss() as sct:
        monitor = list_monitors()[cfg["monitor"]]
        try:
            while True:
                t0 = time.time()
                frame = np.asarray(sct.grab(monitor))

                if t0 - last_arm >= keepalive:   # keep DreamView mode alive
                    for dev, _segs in targets:
                        dev.dreamview(True)
                    last_arm = t0

                for dev, segs in targets:
                    colors = []
                    for idx, rect in enumerate(segs):
                        r, g, b = average_color(rect_slice(frame, rect), sat)
                        key = (dev.ip, idx)
                        pr, pg, pb = smoothed.get(key, (r, g, b))
                        r = pr * smoothing + r * (1 - smoothing)
                        g = pg * smoothing + g * (1 - smoothing)
                        b = pb * smoothing + b * (1 - smoothing)
                        smoothed[key] = (r, g, b)
                        colors.append((r, g, b))
                    dev.segments(colors)

                dt = time.time() - t0
                if dt < frame_time:
                    time.sleep(frame_time - dt)
        except KeyboardInterrupt:
            print("\nStopping; releasing DreamView mode.")
            for dev, _segs in targets:
                dev.dreamview(False)


def run_ambient(cfg):
    # One averaged colour per whole bar (basic LAN API; no segments).
    found = sorted(discover(timeout=2.0), key=lambda d: d["ip"]) if not cfg["devices"] else None
    if cfg["devices"]:
        pairs = [(GoveeDevice(d["ip"]), d.get("zone", "full")) for d in cfg["devices"]]
    else:
        if not found:
            print("No devices found - see discover.py.")
            sys.exit(1)
        zones = ["full"] if len(found) == 1 else (["left", "right"] + ["full"] * (len(found) - 2))
        pairs = [(GoveeDevice(d["ip"], d.get("sku")), z) for d, z in zip(found, zones)]
        for d, z in zip(found, zones):
            print(f"  {d['ip']} -> {z}")

    for dev, _z in pairs:
        dev.turn(True)
        dev.brightness(cfg["brightness"])

    smoothing, min_delta = float(cfg["smoothing"]), float(cfg["min_delta"])
    frame_time, ef, sat = 1.0 / max(1, cfg["fps"]), cfg["edge_fraction"], cfg["saturation"]
    smoothed, last_sent = {}, {}

    print(f"\nAmbient sync at {cfg['fps']} fps. Ctrl+C to stop.\n")
    with mss.mss() as sct:
        monitor = list_monitors()[cfg["monitor"]]
        try:
            while True:
                t0 = time.time()
                frame = np.asarray(sct.grab(monitor))
                w = frame.shape[1]
                for dev, zone in pairs:
                    if zone == "left":
                        region = frame[:, : int(w * ef)]
                    elif zone == "right":
                        region = frame[:, int(w * (1 - ef)):]
                    else:
                        region = frame
                    r, g, b = average_color(region, sat)
                    pr, pg, pb = smoothed.get(dev.ip, (r, g, b))
                    r, g, b = pr * smoothing + r * (1 - smoothing), pg * smoothing + g * (1 - smoothing), pb * smoothing + b * (1 - smoothing)
                    smoothed[dev.ip] = (r, g, b)
                    lr, lg, lb = last_sent.get(dev.ip, (-99, -99, -99))
                    if max(abs(r - lr), abs(g - lg), abs(b - lb)) >= min_delta:
                        dev.color(r, g, b)
                        last_sent[dev.ip] = (r, g, b)
                dt = time.time() - t0
                if dt < frame_time:
                    time.sleep(frame_time - dt)
        except KeyboardInterrupt:
            print("\nStopped. (Lights left as-is.)")


def main():
    cfg = load_config()
    if cfg["mode"] == "ambient":
        run_ambient(cfg)
    else:
        run_segments(cfg)


if __name__ == "__main__":
    main()
