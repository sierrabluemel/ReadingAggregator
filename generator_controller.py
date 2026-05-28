from database_controller import DatabaseController
from generators import Bath, Chamber, get_baths
import time


def execute_command(command: dict, generator: Bath | Chamber, isBath: bool = True):
    match command['command_type']:
        case 'adjust_set_point':
            if command['is_temperature']:
                generator.set_temperature(command['value'])
            else:
                generator.set_humidity(command['value'])
        case 'set_power':
            if isBath:
                generator.query(f"SO{command['value']}")
            else:
                if command['is_temperature']:
                    generator.set_power_status(temperature_value=command['value'])
                else:
                    generator.set_power_status(command['value'])
        case _:
            print(f'Command has unknown type of {command["command_type"]}')

if __name__ == '__main__':
    chamber = Chamber('S000999')

    chamber.set_power_status(1, 1)

    humidity, temperature = chamber.get_readings()
    humidity_sp, temperature_sp = chamber.get_set_points()
    print(f'Humidity: {humidity} ({humidity_sp}) | Temperature: {temperature} ({temperature_sp})')

    chamber.set_humidity(80)
    chamber.set_temperature(10)

    humidity, temperature = chamber.get_readings()
    humidity_sp, temperature_sp = chamber.get_set_points()
    print(f'Humidity: {humidity} ({humidity_sp}) | Temperature: {temperature} ({temperature_sp})')

    input('Press enter to continue')

    chamber.set_humidity(20)
    chamber.set_temperature(40)

    humidity, temperature = chamber.get_readings()
    humidity_sp, temperature_sp = chamber.get_set_points()
    print(f'Humidity: {humidity} ({humidity_sp}) | Temperature: {temperature} ({temperature_sp})')

    input('Press enter to continue')

    chamber.set_power_status(0, 0)