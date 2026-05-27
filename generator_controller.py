from database_controller import DatabaseController
from generators import Bath, Chamber, get_baths
import time


def execute_command(command: dict, bath: Bath):
    match command['command_type']:
        case 'adjust_set_point':
            bath.query(f"SS{command['value']}")
        case 'set_power':
            bath.query(f"SO{command['value']}")
        case _:
            print(f'Command has unknown type of {command["command_type"]}')

if __name__ == '__main__':
    chamber = Chamber('S000999')

    chamber.set_power_status(1, 1)

    humidity, temperature = chamber.get_readings()
    humidity_sp, temperature_sp = chamber.get_set_points()
    print(f'Humidity: {humidity} ({humidity_sp}) | Temperature: {temperature} ({temperature_sp})')

    chamber.set_set_points(80, 10)

    humidity, temperature = chamber.get_readings()
    humidity_sp, temperature_sp = chamber.get_set_points()
    print(f'Humidity: {humidity} ({humidity_sp}) | Temperature: {temperature} ({temperature_sp})')

    input('Press enter to continue')

    chamber.set_set_points(20, 40)

    humidity, temperature = chamber.get_readings()
    humidity_sp, temperature_sp = chamber.get_set_points()
    print(f'Humidity: {humidity} ({humidity_sp}) | Temperature: {temperature} ({temperature_sp})')

    input('Press enter to continue')

    chamber.set_power_status(0, 0)