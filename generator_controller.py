from polysci_bath import Controller, PropertyName
from database_controller import DatabaseController
from generators import get_baths


def execute_command(command: dict, dev_address: str, password: str = ''):
    result, ctrl = Controller.connect(dev_address, password=password)

    if not result.success or ctrl is None:
        print(f'Connection to {dev_address} failed:')
        print('  Error Type:', result.error_type)
        print('  Message:', result.error_message)
        return
    
    match command['command_type']:
        case 'adjust_set_point':
            ctrl.set(PropertyName.SET_POINT_TEMPERATURE, command['value'])
        case 'set_power':
            ctrl.set(PropertyName.OPERATING_STATUS, command['value'])
        case _:
            print(f'Command has unknown type of {command['command_type']}')

db = DatabaseController()

commands = db.get_pending_commands()
baths = get_baths()

for bath in baths:
    if commands:
        for command in commands:
            if bath.asset_tag == command['asset_tag']:
                execute_command(command, bath.port, bath._password)
                db.remove_command(command['id'])

    print(bath.asset_tag)
    if bath.asset_tag == 'S000102':
        print('found bath 2')
        bath.expected_status = 1
    elif bath.asset_tag == 'S000103':
        print('found bath 3')
        bath.expected_status = 0