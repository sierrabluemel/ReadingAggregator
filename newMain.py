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

    super_daq_readings = super_daq.get_reading()

    for reading in super_daq_readings:
        reading['asset_tag'] = manager.equipment[f'reference{super_daq_readings.index(reading)+1}']['asset_tag']

    rotronic_reading = rotronic.get_reading()[0]
    rotronic_reading['asset_tag'] = manager.equipment['rotronic']['asset_tag']

    print(rotronic_reading)

    reference_readings = super_daq_readings.append(rotronic_reading)

    debug_print('Current readings: ' + str(reference_readings))

    db = DatabaseController()

    debug_print(db.get_reference_reading_range())


if __name__ == '__main__':
    main()