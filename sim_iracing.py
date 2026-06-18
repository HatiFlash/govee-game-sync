"""Thin, defensive wrapper over pyirsdk (the `irsdk` package) for reading
iRacing live telemetry from shared memory.

Design rules:
  - `irsdk` is imported LAZILY inside functions, never at module top, so the
    rest of the app (engine.py, app.py) imports fine even when pyirsdk is not
    installed.
  - Nothing here raises on a missing package or a missing/closed sim; callers
    get a clean state dict with connected=False instead.

Usage:
    sim = SimReader(shift_rpm_fallback=7500)
    state = sim.poll()   # call each tick
    ...
    sim.close()
"""

DEFAULT_SHIFT_RPM = 7500


def irsdk_available():
    """Return (True, None) if pyirsdk imports, else (False, message)."""
    try:
        import irsdk  # noqa: F401
    except ImportError as e:
        return False, ("pyirsdk is not installed. Run 'pip install pyirsdk' "
                       "to enable iRacing mode. (%s)" % e)
    return True, None


def _blank_state():
    return {
        "connected": False,
        "is_on_track": False,
        "rpm": 0.0,
        "shift_rpm": DEFAULT_SHIFT_RPM,
        "gear": 0,
        "speed": 0.0,
        "on_pit_road": False,
        "flags": {
            "checkered": False,
            "white": False,
            "green": False,
            "yellow": False,
            "blue": False,
            "black": False,
            "caution": False,
        },
    }


def _decode_flags(flag_bits, irsdk):
    """Decode the SessionFlags bitfield into a plain dict of booleans using
    the irsdk.Flags constants. Missing constants are treated as 0 so this
    never raises across pyirsdk versions."""
    F = getattr(irsdk, "Flags", None)

    def bit(name):
        if F is None:
            return False
        val = getattr(F, name, 0)
        return bool(flag_bits & val) if val else False

    caution = bit("caution") or bit("caution_waving")
    yellow = bit("yellow") or bit("yellow_waving") or caution
    return {
        "checkered": bit("checkered"),
        "white": bit("white"),
        "green": bit("green"),
        "yellow": yellow,
        "blue": bit("blue"),
        "black": bit("black"),
        "caution": caution,
    }


class SimReader:
    """Holds a single irsdk.IRSDK handle and re-reads telemetry each poll().

    Construction never imports irsdk; the import happens on first poll(). If
    the import fails, self.error is set and poll() returns a blank state.
    """

    def __init__(self, shift_rpm_fallback=DEFAULT_SHIFT_RPM):
        self.shift_rpm_fallback = shift_rpm_fallback or DEFAULT_SHIFT_RPM
        self._ir = None
        self._irsdk = None
        self.error = None

    def _ensure(self):
        """Lazily import irsdk and create the IRSDK handle. Returns True on
        success, False (with self.error set) otherwise."""
        if self._ir is not None:
            return True
        try:
            import irsdk
        except ImportError as e:
            self.error = ("pyirsdk is not installed. Run 'pip install pyirsdk' "
                          "to enable iRacing mode. (%s)" % e)
            return False
        try:
            self._irsdk = irsdk
            self._ir = irsdk.IRSDK()
        except Exception as e:  # never let SDK construction crash the loop
            self.error = "Could not create iRacing SDK handle: %s" % e
            self._ir = None
            return False
        return True

    def _get(self, key, default=None):
        try:
            val = self._ir[key]
        except Exception:
            return default
        return default if val is None else val

    def poll(self):
        """Read one telemetry snapshot. Always returns a full state dict and
        never raises."""
        state = _blank_state()
        state["shift_rpm"] = self.shift_rpm_fallback

        if not self._ensure():
            return state

        ir = self._ir
        try:
            # startup() returns True when iRacing shared memory is available.
            if not ir.is_initialized or not ir.is_connected:
                try:
                    ir.startup()
                except Exception:
                    pass
            if not ir.is_initialized or not ir.is_connected:
                return state
        except Exception:
            return state

        self.error = None
        state["connected"] = True

        # Shift RPM: prefer the per-car value from DriverInfo, else fallback.
        shift_rpm = self.shift_rpm_fallback
        try:
            di = self._get("DriverInfo")
            if isinstance(di, dict):
                v = di.get("DriverCarSLShiftRPM")
                if v:
                    shift_rpm = float(v)
        except Exception:
            pass
        state["shift_rpm"] = shift_rpm or self.shift_rpm_fallback

        state["rpm"] = float(self._get("RPM", 0.0) or 0.0)
        state["gear"] = int(self._get("Gear", 0) or 0)
        state["speed"] = float(self._get("Speed", 0.0) or 0.0)  # m/s
        state["on_pit_road"] = bool(self._get("OnPitRoad", False))
        state["is_on_track"] = bool(self._get("IsOnTrack", False))

        flag_bits = int(self._get("SessionFlags", 0) or 0)
        try:
            state["flags"] = _decode_flags(flag_bits, self._irsdk)
        except Exception:
            pass

        return state

    def close(self):
        if self._ir is not None:
            try:
                self._ir.shutdown()
            except Exception:
                pass
        self._ir = None
