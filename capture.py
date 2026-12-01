"""Screen capture backend.

Primary: DXGI Desktop Duplication (via dxcam) - GPU based, does not touch the
cursor and does not disturb the desktop compositor (DWM), so no cursor flicker
and no frame-rate drop on high-refresh monitors.

Fallback: mss (legacy GDI BitBlt). GDI capture with CAPTUREBLT is known to make
the mouse cursor flicker and to hurt DWM frame pacing, so it is only used if
DXGI is unavailable.

Both return a BGRA numpy array (H, W, 4). `grab()` raises CaptureError when
the desktop is unavailable (locked screen, mode change...).
"""
import numpy as np


class CaptureError(Exception):
    pass


class _DxgiCapture:
    name = "dxgi"

    def __init__(self, monitor):
        import dxcam
        # mss numbering: 0 = all screens, 1 = primary... -> dxcam output idx.
        self._cam = dxcam.create(device_idx=0, output_idx=max(0, int(monitor) - 1),
                                 output_color="BGRA")
        if self._cam is None:
            raise RuntimeError("dxcam.create returned None")
        self._last = None
        # first frame: wait up to ~1 s for the duplication to deliver one
        for _ in range(20):
            f = self._cam.grab()
            if f is not None:
                self._last = f
                break
            import time
            time.sleep(0.05)
        if self._last is None:
            raise RuntimeError("no frame from DXGI duplication")

    def grab(self):
        try:
            f = self._cam.grab()
        except Exception as e:
            raise CaptureError(str(e))
        if f is not None:        # None = screen unchanged since last grab
            self._last = f
        return self._last

    def close(self):
        try:
            self._cam.release()
        except Exception:
            pass


class _MssCapture:
    name = "mss (GDI)"

    def __init__(self, monitor):
        import mss
        self._mss = mss
        self._sct = mss.mss()
        self._mon = self._sct.monitors[int(monitor)]

    def grab(self):
        try:
            return np.asarray(self._sct.grab(self._mon))
        except Exception as e:
            raise CaptureError(str(e))

    def close(self):
        try:
            self._sct.close()
        except Exception:
            pass


def open_capture(monitor):
    """Return a capture object, preferring DXGI and falling back to mss."""
    try:
        return _DxgiCapture(monitor)
    except Exception:
        return _MssCapture(monitor)
