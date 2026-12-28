"""Screen capture backend.

Primary: DXGI Desktop Duplication (via dxcam) - GPU based, does not touch the
cursor and does not disturb the desktop compositor (DWM), so no cursor flicker
and no frame-rate drop on high-refresh monitors.

Last resort: mss (legacy GDI BitBlt). It makes the mouse cursor flicker and
hurts DWM frame pacing, so it is only used on PCs where DXGI has never worked,
and DXGI is retried regularly while it is in use.

Use `ScreenCapture`: it opens the right backend and recovers by itself after a
lock, a sleep or a display change. `grab()` returns a BGRA numpy array
(H, W, 4), or None while there is no picture yet, and raises CaptureError when
the desktop is unavailable; just call it again a bit later.
"""
import logging
import time

import mss
import numpy as np

log = logging.getLogger("govee.capture")

GDI_AFTER_SEC = 20.0        # DXGI must fail this long, never having worked
DXGI_RETRY_SEC = 30.0       # while on GDI, how often to try DXGI again
FIRST_FRAME_SEC = 5.0       # a new duplication normally delivers at once


class CaptureError(Exception):
    pass


def list_monitors():
    """[0] = all screens, [1] = primary, then the others.

    mss and DXGI do not enumerate screens in the same order, so everything
    (UI, both backends) uses this numbering and matches screens by position.
    """
    with mss.MSS() as sct:
        mons = [dict(m) for m in sct.monitors]
    return mons[:1] + sorted(mons[1:], key=lambda m: (m["left"], m["top"]) != (0, 0))


def _find_monitor(index):
    mons = list_monitors()
    index = max(1, int(index))     # "all screens" is not supported: use primary
    if index >= len(mons):
        raise CaptureError(f"monitor {index} is not connected")
    return mons[index]


def _load_dxcam():
    """Import dxcam and fix its double release of COM objects.

    dxcam 0.3.0 calls Release() by hand, then comtypes releases the same
    pointer again when it is garbage collected: access violation every time a
    capture is closed. Dropping the references is enough.
    """
    import dxcam
    from dxcam.core.dxgi_duplicator import DXGIDuplicator
    from dxcam.core.stagesurf import StageSurface

    def release_duplicator(self):
        if self.duplicator is not None:
            try:
                self.release_frame()
            except Exception:
                pass
            self.texture = None
            self.duplicator = None

    def release_surface(self):
        self.width = self.height = 0
        self.interface = None
        self.texture = None

    DXGIDuplicator.release = release_duplicator
    StageSurface.release = release_surface
    return dxcam


class _DxgiCapture:
    name = "dxgi"

    def __init__(self, monitor):
        mon = _find_monitor(monitor)
        dxcam = _load_dxcam()
        # dxcam lists the screens only once, at import. Bypass its singleton to
        # list them again, or a screen missing at that time is never found.
        factory = type.__call__(dxcam.DXFactory)
        for d, outputs in enumerate(factory.outputs):
            for o, output in enumerate(outputs):
                rect = output.desc.DesktopCoordinates
                if (rect.left, rect.top) == (mon["left"], mon["top"]):
                    self._cam = factory.create(device_idx=d, output_idx=o, output_color="BGRA")
                    # dxcam would otherwise block inside grab() until the
                    # screen is back; ScreenCapture handles that instead.
                    self._cam._recover_output = self._access_lost
                    self._last = None
                    self._opened = time.monotonic()
                    return
        raise CaptureError("screen not found by DXGI")

    @staticmethod
    def _access_lost():
        raise CaptureError("display access lost")

    def grab(self):
        try:
            f = self._cam.grab()
        except CaptureError:
            raise
        except Exception as e:
            raise CaptureError(str(e)) from e
        if f is not None:        # None = screen unchanged since last grab
            self._last = f
        elif self._last is None and time.monotonic() - self._opened > FIRST_FRAME_SEC:
            raise CaptureError("no frame from DXGI duplication")
        return self._last

    def close(self):
        try:
            self._cam.release()
        except Exception:
            pass


class _GdiCapture:
    name = "gdi"

    def __init__(self, monitor):
        self._mon = _find_monitor(monitor)
        self._sct = mss.MSS()

    def grab(self):
        try:
            return np.asarray(self._sct.grab(self._mon))
        except Exception as e:
            raise CaptureError(str(e)) from e

    def close(self):
        try:
            self._sct.close()
        except Exception:
            pass


class ScreenCapture:
    """Self-recovering capture of one screen. Never stays stuck on GDI."""

    def __init__(self, monitor, dxgi=_DxgiCapture, gdi=_GdiCapture, clock=time.monotonic):
        self._monitor = monitor
        self._dxgi, self._gdi, self._clock = dxgi, gdi, clock
        self._cap = None
        self._dxgi_worked = False
        self._failing_since = None
        self._next_dxgi_try = 0.0
        self._last_error = None

    @property
    def backend(self):
        return self._cap.name if self._cap else None

    def grab(self):
        now = self._clock()
        if self._cap is None or (self.backend == "gdi" and now >= self._next_dxgi_try):
            self._open(now)
        try:
            frame = self._cap.grab()
        except CaptureError as e:
            self._failed(e, now)
            self.close()
            raise
        if frame is not None and self.backend == "dxgi" and (
                not self._dxgi_worked or self._failing_since is not None):
            log.info("capturing with DXGI")
            self._dxgi_worked = True
            self._failing_since = None
            self._last_error = None
        return frame

    def _failed(self, error, now):
        if self._failing_since is None:
            self._failing_since = now
        if str(error) != self._last_error:      # log changes, not every retry
            self._last_error = str(error)
            log.warning("%s capture failed: %s", self.backend or "dxgi", error)

    def _gdi_allowed(self, now):
        return (not self._dxgi_worked and self._failing_since is not None
                and now - self._failing_since >= GDI_AFTER_SEC)

    def _open(self, now):
        if not self._gdi_allowed(now) or now >= self._next_dxgi_try:
            self._next_dxgi_try = now + DXGI_RETRY_SEC
            try:
                new = self._dxgi(self._monitor)
            except Exception as e:
                if self._cap is not None:       # already on GDI: keep it for now
                    return
                self._failed(e, now)
                if not self._gdi_allowed(now):
                    raise CaptureError(str(e)) from e
            else:
                self.close()
                self._cap = new
                return
        log.warning("DXGI unavailable, using GDI (the cursor may flicker)")
        try:
            self._cap = self._gdi(self._monitor)
        except Exception as e:
            raise CaptureError(str(e)) from e

    def close(self):
        if self._cap is not None:
            self._cap.close()
            self._cap = None
