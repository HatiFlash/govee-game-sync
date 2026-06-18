"""List Govee devices visible on your LAN. Run this first to confirm the lights
are reachable and to see how many devices (one pair vs two bars) show up.

    python discover.py
"""
from govee_lan import discover


def main():
    print("Scanning for Govee LAN devices (2s)...\n")
    devices = discover(timeout=2.0)
    if not devices:
        print("No devices found. Checklist:")
        print("  - Enable 'LAN Control' on each light in the Govee Home app")
        print("    (device -> Settings -> LAN Control).")
        print("  - PC and lights must be on the SAME network/subnet.")
        print("  - Some routers block multicast - try disabling 'AP isolation'.")
        return

    print(f"Found {len(devices)} device(s):\n")
    for d in devices:
        print(f"  IP:     {d.get('ip')}")
        print(f"  SKU:    {d.get('sku')}")
        print(f"  Device: {d.get('device')}")
        print()
    if len(devices) == 1:
        print("One device -> both bars share one colour (whole-screen ambient).")
    else:
        print("Multiple devices -> left/right screen split is possible.")
    print("\nTip: give each light a DHCP reservation in your router so its IP")
    print("doesn't change, then you can hard-code IPs in config.json.")


if __name__ == "__main__":
    main()
