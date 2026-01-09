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
    if 'super_daq' in manager.devices:
        super_daq = manager.devices['super_daq']
    if super_daq:
        print(super_daq)
        print(super_daq.get_reading(manager.equipment))
    if rotronic:
        print(rotronic.get_reading())

    database_controller = DatabaseController()

    print(manager.equipment)

if __name__ == '__main__':
    main()