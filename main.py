from datetime import datetime, timedelta, time
from generators import Bath, Chamber, get_baths, get_chamber
from time import sleep
from instrument_manager import InstrumentManager
from database_controller import DatabaseController
import numpy as np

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
    cycles_run = 0
    last_update_cycle = 0
    next_chamber_connect_attempt = 0

    equipment = db.get_equipment()
    debug_print('Starting InstrumentManager')
    manager = InstrumentManager(equipment)
    debug_print(f'InstrumentManager initialized with resources: {manager.devices}')

    next_reading_time = datetime.now() + timedelta(seconds=3)
    last_reading_time = None

    baths: list[Bath] = get_baths(db)
    debug_print(f'Got baths: {baths}')

    debug_print('Attempting to get chamber')
    chamber: Chamber = get_chamber(equipment)
    debug_print(f'Got chamber: {chamber}')

    generators: list[Bath | Chamber] = baths
    if chamber:
        generators.append(chamber)

    for generator in generators:
        generator.update_database_status(db)
        debug_print(f'Generator {generator.asset_tag} DB status updated')

    current_commands = db.get_generator_commands()
    debug_print(f'Generator commands: {current_commands}')

    thresholds = db.get_stability_thresholds()
    while True:
        now = datetime.now()
        if now < next_reading_time:
            if current_commands:
                update_needed = False
                for generator in generators:
                    for command in current_commands:
                        if command['asset_tag'] == generator.asset_tag:
                            update_needed = True
                            debug_print(f'Executing command {command}')
                            match command['command_type']:
                                case 'adjust_temperature':
                                    generator.set_temperature(command['value'])
                                case 'adjust_humidity':
                                    generator.set_humidity(command['value'])
                                case 'set_temperature_power':
                                    generator.set_power_status(temperature_value=command['value'])
                                case 'set_humidity_power':
                                    generator.set_power_status(humidity_value=command['value'])

                            debug_print('Command executed, removing from db')
                            db.remove_command(command['id'])
                            debug_print('Command removed from db')

                    if update_needed:
                        generator.update_database_status(db)
                        debug_print(f'Generator {generator.asset_tag} DB status updated')

            if cycles_run > last_update_cycle and (cycles_run - last_update_cycle) % 5 == 0:
                next_chamber_connect_attempt += 1
                debug_print(f'-------------------------------------------------generators: {generators}')
                for generator in generators:
                    if generator:
                        generator.update_database_status(db)
                        debug_print(f'Generator {generator.asset_tag} DB status updated')
                last_update_cycle = cycles_run

            elif next_chamber_connect_attempt >=5 and not chamber:
                next_chamber_connect_attempt = 0
                chamber: Chamber = get_chamber(equipment)
                if chamber:
                    generators = baths
                    generators.append(chamber)
                    debug_print(f'Got chamber: {chamber}')
                else:
                    debug_print(f'Unable to get chamber, waiting for next cycle')

            continue

        if not in_operation_time():
            if not shut_down:
                debug_print('Shutting down')
                manager.shut_down()
                shut_down = True
                start_up = True

            debug_print('Waiting for startup')
            start_time = now.replace(hour=7, minute=50)
            if now > start_time:
                start_time += timedelta(days=1)
            seconds_until_start = (start_time - now).total_seconds()
            sleep(min(600, seconds_until_start))
            continue

        elif start_up:
            manager.devices['super_daq'].setup_device()
            shut_down = False
            start_up = False

        if last_reading_time:
            debug_print(f'Last reading cycle time: {now - last_reading_time}')

        last_reading_time = now
        debug_print(f'Started getting readings on cycle {cycles_run}')
        next_reading_time = datetime.now() + timedelta(seconds=3)

        debug_print(f'Chamber: {chamber}')
        debug_print(f'Baths: {baths}')
        debug_print(f'References: {manager.devices}')

        stability_reading_range = db.get_reference_reading_range()
        debug_print(f'Stability range: \n{stability_reading_range}')

        reference_readings = manager.get_reference_readings(stability_reading_range)

        if chamber:
            try:
                chamber_humidity, chamber_temperature, chamber_prt_temperature = chamber.get_readings()
                if chamber_humidity == '' or chamber_temperature == '':
                    chamber = None
                    
                reference_readings.append({
                    'asset_tag': 'S000138',
                    'timestamp': reference_readings[0]['timestamp'],
                    'type': 'humidity',
                    'value': chamber_humidity,
                    'stable': False,
                    'slope': None,
                    'average': None,
                    'standard_deviation': None,
                    'assumed_set_point': None
                })
                reference_readings.append({
                    'asset_tag': 'S000138',
                    'timestamp': reference_readings[0]['timestamp'],
                    'type': 'temperature',
                    'value': chamber_temperature,
                    'stable': False,
                    'slope': None,
                    'average': None,
                    'standard_deviation': None,
                    'assumed_set_point': None
                })
                reference_readings.append({
                    'asset_tag': 'S000139',
                    'timestamp': reference_readings[0]['timestamp'],
                    'type': 'temperature',
                    'value': chamber_prt_temperature,
                    'stable': False,
                    'slope': None,
                    'average': None,
                    'standard_deviation': None,
                    'assumed_set_point': None
                })
            except (ConnectionRefusedError, BrokenPipeError): # Chamber has been turned off
                chamber = None
                pass
        debug_print(f'Current readings length (should be 9): {len(reference_readings)}')

        for reading in reference_readings:
            reading_is_prt = reading['asset_tag'] != equipment['rotronic']['asset_tag'] and reading['asset_tag'] != equipment['rotronic_backup']['asset_tag'] and reading['asset_tag'] != 'S000140'
            current_thresholds = list(filter(lambda t: t['type'] == reading['type'] and t['is_prt'] == reading_is_prt, thresholds))
            closest_threshold = list(filter(lambda t: t['set_point'] == reading['assumed_set_point'], current_thresholds))

            if len(closest_threshold) == 0:
                closest_threshold = list(filter(lambda t: t['is_default'] == True, current_thresholds))

            if reading['assumed_set_point'] != None:
                reading['stable'] = manager.is_reading_stable(reading, closest_threshold[0])

        debug_print('Adding data to db')
        db.add_data(reference_readings)
        debug_print('Data added')

        current_commands = db.get_generator_commands()
        debug_print(f'Current commands: {current_commands}')
        cycles_run += 1

if __name__ == '__main__':
    main()