"""Sync engine: a controllable, threaded wrapper around screen capture +
Govee DreamView output. The GUI drives this; the capture loop runs in a
background thread and never touches the UI (it only updates plain data).
"""
import json
import os
import sys
import threading
import time

import numpy as np
import mss
from capture import open_capture, CaptureError

from govee_lan import discover, GoveeDevice
from sync import average_color, rect_slice

DEFAULTS = {
    "mode": "segments",   # "segments" | "ambient" | "iracing"
    "fps": 30,
    "brightness": 90,
    "smoothing": 0.5,
    "saturation": 1.3,
    "keepalive_sec": 2.0,
    "monitor": 1,
    "segment_y": 0.60,
    "segment_h": 0.40,
    "shift_rpm_fallback": 7500,   # iracing mode: used if the car's value is absent
    "devices": [],   # [{"ip","sku","segments":[{x,y,w,h}...]}]
}


def config_path():
    """Store config next to the EXE when frozen, else next to this file."""
    base = os.path.dirname(sys.executable) if getattr(sys, "frozen", False) \
        else os.path.dirname(os.path.abspath(__file__))
    return os.path.join(base, "config.json")


def generate_segments(count, order, y, h):
    """Build a `segments` list (indexed by physical segment) where `order` is
    the left-to-right arrangement of segment indices on screen."""
    seg_w = 1.0 / max(1, count)
    segs = [None] * count
    for pos, seg_index in enumerate(order):
        if 0 <= seg_index < count:
            segs[seg_index] = {"x": pos * seg_w, "y": y, "w": seg_w, "h": h}
    # Fill any gaps (in case order was incomplete) so we never send None.
    for i, s in enumerate(segs):
        if s is None:
            segs[i] = {"x": i * seg_w, "y": y, "w": seg_w, "h": h}
    return segs


class SyncEngine:
    def __init__(self):
        self.cfg = dict(DEFAULTS)
        self.load()
        self._thread = None
        self._stop = threading.Event()
        self.status = "stopped"
        self.preview = {}     # ip -> list[(r,g,b)]
        self.error = None
        self._test_stop = None   # holds a running segment-test stream

    # ── config ──────────────────────────────────────────────────────────────
    def load(self):
        path = config_path()
        if os.path.exists(path):
            try:
                with open(path) as f:
                    self.cfg.update(json.load(f))
            except ValueError:
                pass
        return self.cfg

    def save(self):
        with open(config_path(), "w", encoding="utf-8", newline="\n") as f:
            json.dump(self.cfg, f, indent=2)

    # ── helpers the UI calls ────────────────────────────────────────────────
    @staticmethod
    def list_monitors():
        with mss.mss() as sct:
            return [dict(m) for m in sct.monitors]

    @staticmethod
    def discover_devices(timeout=2.0):
        return sorted(discover(timeout=timeout), key=lambda d: d.get("ip", ""))

    def primary_device(self):
        if self.cfg["devices"]:
            d = self.cfg["devices"][0]
            return GoveeDevice(d["ip"], d.get("sku"))
        return None

    def segment_count(self):
        if self.cfg["devices"] and self.cfg["devices"][0].get("segments"):
            return len(self.cfg["devices"][0]["segments"])
        return 0

    def _cancel_test(self):
        if self._test_stop:
            self._test_stop.set()
            self._test_stop = None

    def light_one_segment(self, index, count, hold_sec=30.0):
        """Calibration: light a single segment white and HOLD it by streaming
        with keep-alive, so DreamView mode doesn't revert (a single packet makes
        the bar fall back to its default scene). Stays lit until the next test,
        Start, Stop, or until hold_sec elapses."""
        if self.is_running:
            return
        dev = self.primary_device()
        if not dev:
            return
        self._cancel_test()
        stop = threading.Event()
        self._test_stop = stop
        colors = [(0, 0, 0)] * count
        if 0 <= index < count:
            colors[index] = (255, 255, 255)

        def run():
            try:
                dev.turn(True)
                dev.brightness(100)
                end = time.time() + hold_sec
                while not stop.is_set() and time.time() < end:
                    dev.dreamview(True)   # re-arm so the stream stays in DreamView
                    dev.segments(colors)
                    time.sleep(0.4)
            except OSError:
                pass

        threading.Thread(target=run, daemon=True).start()

    # ── run loop ────────────────────────────────────────────────────────────
    @property
    def is_running(self):
        return self._thread is not None and self._thread.is_alive()

    def start(self):
        if self.is_running:
            return
        if not self.cfg["devices"]:
            self.error = "No device configured. Discover and set up a device first."
            return
        self._cancel_test()
        self.error = None
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self):
        self._cancel_test()
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2.0)
        self.status = "stopped"

    def _run(self):
        self.status = "running"
        if self.cfg.get("mode") == "iracing":
            self._run_iracing()
            return
        targets = [(GoveeDevice(d["ip"], d.get("sku")), d.get("segments") or [])
                   for d in self.cfg["devices"]]
        for dev, _segs in targets:
            dev.turn(True)
            dev.brightness(self.cfg["brightness"])
            dev.dreamview(True)

        smoothing = float(self.cfg["smoothing"])
        sat = float(self.cfg["saturation"])
        frame_time = 1.0 / max(1, int(self.cfg["fps"]))
        keepalive = float(self.cfg["keepalive_sec"])
        smoothed = {}
        last_arm = time.time()

        try:
            cap = open_capture(int(self.cfg["monitor"]))
            try:
                while not self._stop.is_set():
                    t0 = time.time()
                    try:
                        frame = cap.grab()
                    except CaptureError:
                        # The screen is locked (secure desktop) or the capture
                        # session was lost (lock/unlock, resolution change).
                        # Don't crash the sync: pause, rebuild the capture and
                        # resume when the desktop is back.
                        self.status = "paused (screen locked)"
                        cap.close()
                        if self._stop.wait(1.0):
                            break
                        try:
                            cap = open_capture(int(self.cfg["monitor"]))
                        except Exception:
                            pass
                        last_arm = 0.0   # force a DreamView re-arm on resume
                        continue
                    if self.status not in ("running", "waiting for lights"):
                        self.status = "running"

                    if t0 - last_arm >= keepalive:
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
                        self.preview[dev.ip] = [(int(r), int(g), int(b)) for r, g, b in colors]

                    if any(dev.failing for dev, _segs in targets):
                        # Lights unreachable (network hiccup / wake from sleep):
                        # keep going, retry gently, re-arm DreamView on recovery.
                        self.status = "waiting for lights"
                        last_arm = 0.0
                        if self._stop.wait(0.5):
                            break
                    elif self.status == "waiting for lights":
                        self.status = "running"

                    dt = time.time() - t0
                    if dt < frame_time:
                        time.sleep(frame_time - dt)
            finally:
                cap.close()
        except Exception as e:  # surface to the UI rather than dying silently
            self.error = str(e)
        finally:
            for dev, _segs in targets:
                try:
                    dev.dreamview(False)
                except OSError:
                    pass
            self.status = "stopped"

    def _run_iracing(self):
        """iRacing telemetry mode. Imported lazily so engine.py never requires
        irsdk to be installed just to import."""
        status = [None]
        try:
            import sim_mode
            sim_mode.run(self.cfg, self._stop, self.preview, status)
        except Exception as e:
            status[0] = str(e)
        finally:
            if status[0]:
                self.error = status[0]
            self.status = "stopped"
