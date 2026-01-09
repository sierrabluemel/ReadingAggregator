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

    super_daq = manager.devices['super_daq']
    rotronic = manager.devices['rotronic']

    super_daq_readings = super_daq.get_reading(manager.equipment)
    rotronic_reading = rotronic.get_reading(manager.equipment)

    reference_readings = {
        manager.equipment['reference1']['asset_tag']: super_daq_readings[0],
        manager.equipment['reference2']['asset_tag']: super_daq_readings[1],
        manager.equipment['reference3']['asset_tag']: super_daq_readings[2],
        manager.equipment['rotronic']['asset_tag']: rotronic_reading[0],
    }

    debug_print('Current readings: ' + str(reference_readings))

    db = DatabaseController()

    debug_print(db.get_reference_reading_range())


if __name__ == '__main__':
    main()