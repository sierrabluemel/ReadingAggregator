#!/usr/bin/env python3

import time
from polysci_bath import Controller, PropertyName

# NOTES:
# Dependencies:
#   Please make sure you have the python3-serial module installed.
#
# Logging:
#   To enable logging:
# import logging
#
#   Then, in main:
#logging.basicConfig(level=logging.DEBUG)
#
#Running the app:
#   python3 test_usb_serial_polyscibath.py
#

def main():
    print("PolySciBath USB-Serial Test Application")
    print("---------------------------------------")

    # Adjust this to match your actual USB-Serial device
    serial_device = "/dev/ttyUSB1"
    password = "123"   # Replace with your real controller password

    print(f"Connecting to controller via USB-Serial: {serial_device}")

    result, ctrl = Controller.connect(serial_device, timeout=2.0, password=password)

    if not result.success or ctrl is None:
        print("Connection failed:")
        print("  Error Type:", result.error_type)
        print("  Message:", result.error_message)
        return

    print("Connected successfully.\n")

    try:
        # ------------------------------------------------------------
        # 1. Read Set Point Temperature
        # ------------------------------------------------------------
        print("Reading Set Point Temperature...")
        r = ctrl.get(PropertyName.SET_POINT_TEMPERATURE)
        if r.success:
            print("  Set Point:", r.value)
        else:
            print("  GET failed:", r.error_type, r.error_message)

        # ------------------------------------------------------------
        # 2. Read Internal Temperature
        # ------------------------------------------------------------
        print("\nReading Internal Temperature...")
        r = ctrl.get(PropertyName.INTERNAL_TEMPERATURE)
        if r.success:
            print("  Internal Temperature:", r.value)
        else:
            print("  GET failed:", r.error_type, r.error_message)

        # ------------------------------------------------------------
        # 3. Optional: Set a new Set Point
        # ------------------------------------------------------------
        new_sp = "25.00"
        print(f"\nSetting new Set Point to {new_sp}...")
        r = ctrl.set(PropertyName.SET_POINT_TEMPERATURE, new_sp)
        if r.success:
            print("  Set Point updated successfully.")
        else:
            print("  SET failed:", r.error_type, r.error_message)

        # ------------------------------------------------------------
        # 4. Poll Internal Temperature
        # ------------------------------------------------------------
        print("\nPolling Internal Temperature every 5 seconds (Ctrl+C to stop)...")
        while True:
            r = ctrl.get(PropertyName.INTERNAL_TEMPERATURE)
            if r.success:
                print("  Internal Temperature:", r.value)
            else:
                print("  GET failed:", r.error_type, r.error_message)
            time.sleep(5)

    except KeyboardInterrupt:
        print("\nStopping test application...")

    finally:
        d = ctrl.disconnect()
        if not d.success:
            print("Disconnect error:", d.error_type, d.error_message)
        else:
            print("Disconnected cleanly.")


if __name__ == "__main__":
    main()
