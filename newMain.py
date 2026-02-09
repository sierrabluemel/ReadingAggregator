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

    db = DatabaseController()

    REPLACE_1 = {}
    next_reading_time = datetime.now() + timedelta(seconds=3)

    while True:
        if datetime.now() < next_reading_time:
            continue

        debug_print(f'Started getting readings at: {datetime.now()}')
        next_reading_time = datetime.now() + timedelta(seconds=3)

        # stability_reading_range = db.get_reference_reading_range()
        # debug_print(f'Stability range: {stability_reading_range}')
        
        reference_readings = manager.get_reference_readings()
        debug_print(f'Current readings length (should be 5): {len(reference_readings)}')

        db.add_data(reference_readings)

        
if __name__ == '__main__':
    main()