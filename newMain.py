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

    REPLACE_1 = {
        'humidity': 30.36,
        'temperature': 10.23
    }

    REPLACE_2 = {}
    next_reading_time = datetime.now() + timedelta(seconds=3)

    while True:
        if datetime.now() < next_reading_time:
            continue

        debug_print(f'Started getting readings at: {datetime.now()}')
        next_reading_time = datetime.now() + timedelta(seconds=3)

        reference_readings = manager.get_reference_readings()
        debug_print(f'Current readings: {reference_readings}')

        stability_reading_range = db.get_reference_reading_range()
        debug_print(f'Stability range: {stability_reading_range}')

        print(len(stability_reading_range))
        if len(stability_reading_range) > 3:
            print('test')

        db.add_data(REPLACE_1, reference_readings, REPLACE_2)

        




if __name__ == '__main__':
    main()