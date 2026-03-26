from datetime import datetime
from generators import get_baths
from database_controller import DatabaseController
import pyvisa



def check_time_range(start_time: datetime, end_time: datetime, now: datetime=datetime.now()) -> bool:
    if start_time and end_time:
        if start_time < now < end_time:
            return True
    return False


db = DatabaseController()
current_commands = db.get_pending_commands()

print(f'Current commands: {current_commands}')

baths = get_baths()
print('Finished getting baths')
if len(baths) == 0:
    print('No baths found')

for bath in baths:
    print('starting bath')
    print(bath.get_setpoint())
#     for command in current_commands:
#         if command['asset_tag'] == bath.asset_tag:
#             bath.execute_command(command)

#     print(f'Bath: {bath.asset_tag} | Instrument: {bath.pyvisa_instrument} | Status: {bath.status} | Expected status: {bath.expected_status} | Bath timeout: {bath.timeout}')

#     if bath.asset_tag == 'S000102':
#         bath.query('SO1')


# print(baths)