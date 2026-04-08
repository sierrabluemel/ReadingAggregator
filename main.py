from datetime import datetime, timedelta, time
from generators import get_baths
from time import sleep
from instrument_manager import InstrumentManager
from database_controller import DatabaseController
from generator_controller import execute_command
import numpy as np

# Uncomment for logging
# import logging
# logging.basicConfig(
#     level=logging.DEBUG,
#     format="%(asctime)s %(name)s %(levelname)s %(message)s"
# )

debug = True
np.set_printoptions(legacy="1.25")

def debug_print(print_string: str) -> None:
    if debug:
        print(f'{datetime.now()} | {print_string}')

def in_operation_time(start_time = time(7, 50), end_time = time(17, 15)):
    now = datetime.now()
    current_time = now.time()

    return now.weekday() < 5 and current_time > start_time and current_time < end_time

def main() -> None:
    db = DatabaseController()
    shut_down = False
    start_up = True

    equipment = db.get_equipment()
    debug_print('Starting InstrumentManager')
    manager = InstrumentManager(equipment)
    debug_print(f'InstrumentManager initialized with resources: {manager.devices}')


    next_reading_time = datetime.now() + timedelta(seconds=3)
    last_reading_time = None

    bath_bypass_counter = 0
    baths = get_baths()
    debug_print(f'Got baths: {baths}')

    thresholds = db.get_stability_thresholds()
    while True:
        now = datetime.now()
        if now < next_reading_time:
            continue


        if not in_operation_time():
            if not shut_down:
                debug_print('Shutting down')
                manager.shut_down()
                shut_down = True

            debug_print('Waiting for startup')
            sleep(600)
            continue

        elif start_up:
            manager.devices['super_daq'].setup_device()
            shut_down = False
            start_up = False

        if last_reading_time:
           debug_print(f'Last reading cycle time: {now - last_reading_time}')

        current_commands = db.get_pending_commands()
        debug_print(f'Current commands: {current_commands}')


        if bath_bypass_counter >= 3:
            for bath in baths:
                bath.update_database_status()
            bath_bypass_counter = 0
        else:
            bath_bypass_counter += 1

        if current_commands:
            for bath in baths:
                    for command in current_commands:
                        print(command['asset_tag'], bath.asset_tag)
                        if command['asset_tag'] == bath.asset_tag:
                            debug_print(f'Executing command {command}')
                            execute_command(command, bath)
                            debug_print('Command executed, removing from db')
                            db.remove_command(command['id'])
                            debug_print('Command removed from db')

        last_reading_time = now
        debug_print(f'Started getting readings at: {now}')
        next_reading_time = datetime.now() + timedelta(seconds=3)

        stability_reading_range = db.get_reference_reading_range()
        debug_print(f'Stability range: \n{stability_reading_range}')
        
        reference_readings = manager.get_reference_readings(stability_reading_range)
        debug_print(f'Current readings length (should be 5): {len(reference_readings)}')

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