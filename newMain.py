from datetime import datetime, timezone, timedelta
from instrument_manager import InstrumentManager
from database_controller import DatabaseController
from device import Device
from scipy.stats import linregress
import pandas as pd
import statistics
import json

debug = True

def debug_print(print_string: str) -> None:
    if debug:
        print(print_string)

def main() -> None:
    debug_print('Starting InstrumentManager')
    manager = InstrumentManager()
    debug_print(f'InstrumentManager initialized with resources: {manager.devices}')
    
    reference_readings = manager.get_reference_readings()

    debug_print(f'Current readings: {reference_readings}')

    db = DatabaseController()
    reading_range = db.get_reference_reading_range()

    if not reading_range.empty:
        print(reading_range)


if __name__ == '__main__':
    main()