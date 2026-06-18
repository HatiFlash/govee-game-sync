"""iRacing telemetry -> Govee per-segment lighting (DNR-style).

This module owns the run loop for cfg["mode"] == "iracing". The engine spins
it up on a background thread and hands it a stop Event plus a shared preview
dict so the GUI live-preview keeps working exactly as it does for screen sync.

Mapping (in priority order):
  1. FLAGS override - paint ALL segments the flag colour:
       green     -> green
       yellow / caution -> amber
       blue      -> blue
       white     -> white
       black     -> red
       checkered -> alternating black / white
  2. SHIFT / REV BAR (physical left-to-right order) when on track:
       frac = rpm / shift_rpm; light that fraction of segments from one end;
       colour ramps green -> yellow -> red toward the shift point; flash all
       red at/over shift_rpm.
  3. Not on track / on pit road -> dim idle (low white).

All colours are plain (r, g, b) int tuples. No non-ASCII anywhere.
"""
import time

from govee_lan import GoveeDevice

# Default flag colours (can be overridden via cfg["flag_colors"]).
DEFAULT_FLAG_COLORS = {
    "green": [0, 255, 0],
    "yellow": [255, 140, 0],
    "blue": [0, 80, 255],
    "white": [255, 255, 255],
    "black": [255, 0, 0],
    "checkered_a": [0, 0, 0],
    "checkered_b": [255, 255, 255],
}

IDLE_COLOR = (12, 12, 12)   # dim white when not driving
OFF = (0, 0, 0)


def _physical_order(segments):
    """Return segment indexes sorted left-to-right by their cfg "x"."""
    return sorted(range(len(segments)), key=lambda i: segments[i].get("x", 0.0))


def _flag_colors(cfg):
    colors = dict(DEFAULT_FLAG_COLORS)
    override = cfg.get("flag_colors") or {}
    if isinstance(override, dict):
        for k, v in override.items():
            if k in colors and isinstance(v, (list, tuple)) and len(v) == 3:
                colors[k] = [int(v[0]), int(v[1]), int(v[2])]
    return colors


def _tuple(c):
    return (int(c[0]), int(c[1]), int(c[2]))


def _ramp(frac):
    """Green (low) -> yellow (mid) -> red (high) for frac in 0..1."""
    frac = max(0.0, min(1.0, frac))
    if frac < 0.5:
        # green -> yellow
        t = frac / 0.5
        r = int(255 * t)
        g = 255
    else:
        # yellow -> red
        t = (frac - 0.5) / 0.5
        r = 255
        g = int(255 * (1.0 - t))
    return (r, g, 0)


def flag_segments(flags, count, fc, blink_on):
    """All-segments colour for an active flag, or None if no flag is active."""
    if flags.get("checkered"):
        a, b = _tuple(fc["checkered_a"]), _tuple(fc["checkered_b"])
        return [a if (i % 2 == 0) else b for i in range(count)]
    if flags.get("black"):
        return [_tuple(fc["black"])] * count
    if flags.get("blue"):
        return [_tuple(fc["blue"])] * count
    # Yellow/caution flash so it reads as a warning.
    if flags.get("yellow") or flags.get("caution"):
        c = _tuple(fc["yellow"]) if blink_on else OFF
        return [c] * count
    if flags.get("white"):
        return [_tuple(fc["white"])] * count
    if flags.get("green"):
        return [_tuple(fc["green"])] * count
    return None


def rev_segments(rpm, shift_rpm, order, blink_on):
    """Rev/shift bar in physical order. `order` is the left-to-right list of
    segment indexes. Returns a list indexed by physical segment index."""
    count = len(order)
    colors = [OFF] * count
    shift_rpm = float(shift_rpm) if shift_rpm else 1.0
    frac = (float(rpm) / shift_rpm) if shift_rpm > 0 else 0.0

    if frac >= 1.0:
        # At/over the shift point: flash the whole bar red.
        red = (255, 0, 0) if blink_on else OFF
        for seg_index in order:
            colors[seg_index] = red
        return colors

    lit = int(frac * count + 0.0001)
    # Always show at least a hint of the first segment once revving.
    if lit == 0 and frac > 0.02:
        lit = 1
    for pos in range(count):
        seg_index = order[pos]
        if pos < lit:
            seg_frac = (pos + 1) / float(count)
            colors[seg_index] = _ramp(seg_frac)
        else:
            colors[seg_index] = OFF
    return colors


def colors_for_state(state, segments, fc, blink_on):
    """Map one telemetry state to a per-segment colour list (indexed by
    physical segment index, matching the cfg `segments` order)."""
    count = len(segments)
    if count == 0:
        return []

    flags = state.get("flags", {})
    flag_out = flag_segments(flags, count, fc, blink_on)
    if flag_out is not None:
        return flag_out

    if not state.get("connected") or not state.get("is_on_track") \
            or state.get("on_pit_road"):
        return [IDLE_COLOR] * count

    order = _physical_order(segments)
    return rev_segments(state.get("rpm", 0.0),
                        state.get("shift_rpm", 7500),
                        order, blink_on)


def run(cfg, stop_event, preview, status):
    """Run loop for iRacing mode. Mirrors the engine's screen-sync contract:
      - cfg["devices"][0] supplies the ordered segments.
      - `preview` is the shared {ip: [(r,g,b)...]} dict the GUI reads.
      - `status` is a 1-element list used to pass an error string back; the
        engine reads status[0] as the error (None = ok).
    Re-arms DreamView ~every keepalive_sec while streaming.
    """
    from sim_iracing import SimReader

    status[0] = None
    devices = cfg.get("devices") or []
    if not devices or not devices[0].get("segments"):
        status[0] = "No device/segments configured for iRacing mode."
        return

    d = devices[0]
    dev = GoveeDevice(d["ip"], d.get("sku"))
    segments = d["segments"]

    fc = _flag_colors(cfg)
    fallback = int(cfg.get("shift_rpm_fallback", 7500) or 7500)
    fps = max(1, int(cfg.get("fps", 30)))
    frame_time = 1.0 / fps
    keepalive = float(cfg.get("keepalive_sec", 2.0) or 2.0)

    sim = SimReader(shift_rpm_fallback=fallback)

    dev.turn(True)
    dev.brightness(int(cfg.get("brightness", 90)))
    dev.dreamview(True)
    last_arm = time.time()

    try:
        while not stop_event.is_set():
            t0 = time.time()

            if t0 - last_arm >= keepalive:
                dev.dreamview(True)
                last_arm = t0

            state = sim.poll()
            # Surface a pyirsdk-missing message without killing the loop; the
            # lights simply sit at idle until iRacing/pyirsdk is available.
            if sim.error:
                status[0] = sim.error

            # ~2 Hz blink for flashing states (shift flash, yellow flag).
            blink_on = int(t0 * 2) % 2 == 0

            colors = colors_for_state(state, segments, fc, blink_on)
            dev.segments(colors)
            preview[dev.ip] = [(int(r), int(g), int(b)) for r, g, b in colors]

            dt = time.time() - t0
            if dt < frame_time:
                time.sleep(frame_time - dt)
    except Exception as e:
        status[0] = str(e)
    finally:
        try:
            dev.dreamview(False)
        except OSError:
            pass
        sim.close()
