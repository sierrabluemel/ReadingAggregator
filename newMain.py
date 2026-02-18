from datetime import datetime, timezone, timedelta
from operator import index
from instrument_manager import InstrumentManager
from database_controller import DatabaseController
from device import Device
from scipy.stats import linregress
import pandas as pd
import statistics
import json

debug = False

def debug_print(print_string: str) -> None:
    if debug:
        print(print_string)

def main() -> None:
    debug_print('Starting InstrumentManager')
    manager = InstrumentManager()
    debug_print(f'InstrumentManager initialized with resources: {manager.devices}')

    db = DatabaseController()

    next_reading_time = datetime.now() + timedelta(seconds=3)
    last_reading_time = None

    calibration_procedures = db.get_calibration_procedures()
    cp1_set_points = calibration_procedures[calibration_procedures['calibration_procedure_id'] == 1]['set_points']
    cp3_set_points = calibration_procedures[calibration_procedures['calibration_procedure_id'] == 3]['set_points']
    while True:
        now = datetime.now()
        if now < next_reading_time:
            continue
        if last_reading_time:
            debug_print(f'Last reading time: {now - last_reading_time}')

        last_reading_time = now
        debug_print(f'Started getting readings at: {now}')
        next_reading_time = datetime.now() + timedelta(seconds=3)

        stability_reading_range = db.get_reference_reading_range()
        debug_print(f'Stability range: \n{stability_reading_range}')
        
        reference_readings = manager.get_reference_readings(stability_reading_range)
        print(f'Current readings length (should be 5): {len(reference_readings)}')

        db.add_data(reference_readings)

        for reading in reference_readings:
            print(reading)
        
if __name__ == '__main__':
    main()