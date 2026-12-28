"""Recovery rules of ScreenCapture. Run: python -m unittest test_capture"""
import logging
import unittest

from capture import CaptureError, ScreenCapture

logging.getLogger("govee").setLevel(logging.CRITICAL)


class FakeScreen:
    """dxgi: 'ok', 'open_fails' or 'grab_fails'; time only moves by hand."""

    def __init__(self, dxgi="ok"):
        self.dxgi, self.now, self.opened, self.closed = dxgi, 0.0, 0, 0
        screen = self

        class Dxgi:
            name = "dxgi"

            def __init__(self, monitor):
                if screen.dxgi == "open_fails":
                    raise RuntimeError("access denied")
                screen.opened += 1

            def grab(self):
                if screen.dxgi != "ok":
                    raise CaptureError("lost")
                return "dxgi frame"

            def close(self):
                screen.closed += 1

        class Gdi:
            name = "gdi"

            def __init__(self, monitor):
                pass

            def grab(self):
                return "gdi frame"

            def close(self):
                pass

        self.cap = ScreenCapture(1, Dxgi, Gdi, clock=lambda: self.now)

    def run(self, seconds):
        """Grab once per second; return the backends seen (None = paused)."""
        seen = []
        for _ in range(seconds):
            try:
                self.cap.grab()
                seen.append(self.cap.backend)
            except CaptureError:
                seen.append(None)
            self.now += 1
        return seen


class RecoveryTest(unittest.TestCase):
    def test_one_failure_at_start_does_not_mean_gdi(self):
        s = FakeScreen("open_fails")
        self.assertEqual(set(s.run(10)), {None})
        s.dxgi = "ok"
        self.assertEqual(set(s.run(10)), {"dxgi"})

    def test_never_gdi_once_dxgi_has_worked(self):
        for failure in ("open_fails", "grab_fails"):
            s = FakeScreen()
            s.run(3)
            s.dxgi = failure
            self.assertEqual(set(s.run(3600)), {None})
            s.dxgi = "ok"
            self.assertEqual(s.run(1), ["dxgi"])

    def test_gdi_when_dxgi_never_works_then_back_to_dxgi(self):
        for failure in ("open_fails", "grab_fails"):
            s = FakeScreen(failure)
            self.assertIn("gdi", s.run(60))
            s.dxgi = "ok"
            self.assertEqual(s.run(40)[-1], "dxgi")

    def test_captures_are_closed(self):
        s = FakeScreen()
        s.run(3)
        s.dxgi = "grab_fails"
        s.run(50)
        self.assertEqual(s.opened, s.closed)


if __name__ == "__main__":
    unittest.main()
