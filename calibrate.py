"""Segment calibration helper. Lights ONE segment at a time (white) so you can
see which physical LED maps to which segment index, then order your config
`segments` list to match the screen layout you want.

    python calibrate.py          # uses count from config (default 6)
    python calibrate.py 6        # force 6 segments
"""
import sys
import time

from govee_lan import discover, GoveeDevice
from sync import load_config


def main():
    cfg = load_config()
    if cfg["devices"]:
        ip = cfg["devices"][0]["ip"]
        segs = cfg["devices"][0].get("segments")
        count = len(segs) if segs else cfg["default_segments_per_device"] * 2
    else:
        found = discover(2.0)
        if not found:
            print("No device found - see discover.py.")
            return
        ip = found[0]["ip"]
        count = cfg["default_segments_per_device"] * 2

    if len(sys.argv) > 1:
        count = int(sys.argv[1])

    dev = GoveeDevice(ip)
    dev.turn(True)
    dev.brightness(100)
    dev.dreamview(True)

    print(f"Calibrating {count} segments on {ip}.")
    print("Watch which LED lights for each index, then set your config order to match.")
    print("Ctrl+C to stop.\n")
    try:
        while True:
            for i in range(count):
                colors = [(0, 0, 0)] * count
                colors[i] = (255, 255, 255)
                dev.dreamview(True)      # keep mode armed
                dev.segments(colors)
                print(f"  segment index {i}  -> which LED lit up?")
                time.sleep(1.5)
            print("  --- loop ---")
    except KeyboardInterrupt:
        dev.dreamview(False)
        print("\nDone.")


if __name__ == "__main__":
    main()
