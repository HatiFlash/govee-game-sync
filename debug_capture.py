"""Diagnostic: prints the live average colour for EVERY monitor index at once.
Change what's on screen and watch which index's numbers move - that's the
monitor to put in config.json ("monitor": N).

Index [0] = all monitors combined; [1] = primary, [2], ... = the others.

    python debug_capture.py
"""
import time

import numpy as np
import mss

from capture import list_monitors

from sync import average_color


def main():
    with mss.mss() as sct:
        mons = list_monitors()
        print("Detected monitors:")
        for i, m in enumerate(mons):
            tag = "all-combined" if i == 0 else f"monitor {i}"
            print(f"  [{i}] {tag}: {m['width']}x{m['height']} at ({m['left']},{m['top']})")
        print("\nNow change what's on screen (move a bright window, play a video).")
        print("Watch which [index] below changes. Ctrl+C to stop.\n")
        try:
            while True:
                parts = []
                for i, m in enumerate(mons):
                    frame = np.asarray(sct.grab(m))
                    r, g, b = average_color(frame, 1.0)
                    parts.append(f"[{i}]({r:3.0f},{g:3.0f},{b:3.0f})")
                print("  " + "  ".join(parts) + "   ", end="\r")
                time.sleep(0.3)
        except KeyboardInterrupt:
            print("\nStopped.")


if __name__ == "__main__":
    main()
