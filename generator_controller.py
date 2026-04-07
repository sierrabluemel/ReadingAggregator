from database_controller import DatabaseController
from generators import Bath, get_baths


def execute_command(command: dict, bath: Bath):   
    db = DatabaseController() 
    match command['command_type']:
        case 'adjust_set_point':
            bath.query(f"SS{command['value']}")
        case 'set_power':
            bath.query(f"SO{command['value']}")
            db.set_generator_power(command['asset_tag'], command['value'] == '1')
        case _:
            print(f'Command has unknown type of {command["command_type"]}')

if __name__ == '__main__':
    db = DatabaseController()

    commands = db.get_pending_commands()
    baths = get_baths()

    for bath in baths:
        if commands:
            for command in commands:
                if bath.asset_tag == command['asset_tag']:
                    execute_command(command, bath.port, bath._password)
                    db.remove_command(command['id'])

        if bath.asset_tag == 'S000102':
            bath.expected_status = 1
        elif bath.asset_tag == 'S000103':
            bath.expected_status = 0