from datetime import datetime, timezone, timedelta
from operator import index
from instrument_manager import InstrumentManager
from database_controller import DatabaseController
from psycopg2.extensions import register_adapter, AsIs
import numpy as np
from device import Device
from scipy.stats import linregress
import pandas as pd
import statistics
import json

debug = True

def debug_print(print_string: str) -> None:
    if debug:
        print(f'{datetime.now()} | {print_string}')

def main() -> None:
    register_adapter(np.int64, AsIs)
    db = DatabaseController()

    equipment = db.get_equipment()
    debug_print('Starting InstrumentManager')
    manager = InstrumentManager(equipment)
    debug_print(f'InstrumentManager initialized with resources: {manager.devices}')


    next_reading_time = datetime.now() + timedelta(seconds=3)
    last_reading_time = None

    thresholds = db.get_stability_thresholds()
    while True:
        now = datetime.now()
        if now < next_reading_time:
            continue
        if last_reading_time:
            print(f'Last reading cycle time: {now - last_reading_time}')

        last_reading_time = now
        debug_print(f'Started getting readings at: {now}')
        next_reading_time = datetime.now() + timedelta(seconds=3)

        stability_reading_range = db.get_reference_reading_range()
        debug_print(f'Stability range: \n{stability_reading_range}')
        
        reference_readings = manager.get_reference_readings(stability_reading_range)
        print(f'{now} | Current readings length (should be 5): {len(reference_readings)}')

        for reading in reference_readings:
            reading_is_prt = reading['asset_tag'] != equipment['rotronic']['asset_tag']
            current_thresholds = list(filter(lambda t: t['type'] == reading['type'] and t['is_prt'] == reading_is_prt, thresholds))
            closest_threshold = list(filter(lambda t: t['set_point'] == reading['assumed_set_point'], current_thresholds))

            if len(closest_threshold) == 0:
                closest_threshold = list(filter(lambda t: t['is_default'] == True, current_thresholds))

            if reading['assumed_set_point'] != None:
                reading['stable'] = manager.is_reading_stable(reading, closest_threshold[0])

        debug_print('Adding data to db')
        db.add_data(reference_readings)
        debug_print('Data added')
        
if __name__ == '__main__':
    main()