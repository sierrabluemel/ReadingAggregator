from datetime import datetime, timezone, timedelta
from instrument_manager import InstrumentManager
from database_controller import DatabaseController
from device import Device
from scipy.stats import linregress
import pandas as pd
import statistics
import json

debug = True

def debug_print(print_string: str):
    if debug:
        print(print_string)

def main():
    debug_print('Starting InstrumentManager')
    manager = InstrumentManager()
    debug_print(f'InstrumentManager initialized with resources: {manager.devices}')
    
    rotronic: Device = None
    super_daq: Device = None

    if 'rotronic' in manager.devices:
        rotronic = manager.devices['rotronic']
        rotronic_reading = rotronic.get_reading()

        debug_print(rotronic_reading)

    if 'super_daq' in manager.devices:
        super_daq = manager.devices['super_daq']
        super_daq_readings = super_daq.get_reading(manager.equipment)

        debug_print(super_daq_readings)

    reference_readings = super_daq_readings
    reference_readings[manager.equipment['rotronic']['asset_tag']] = rotronic_reading

    print(reference_readings)


if __name__ == '__main__':
    main()