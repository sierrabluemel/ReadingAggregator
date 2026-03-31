from datetime import datetime
import sys
from generators import get_baths
from database_controller import DatabaseController
import pyvisa



def check_time_range(start_time: datetime, end_time: datetime, now: datetime=datetime.now()) -> bool:
    if start_time and end_time:
        if start_time < now < end_time:
            return True
    return False


import serial
import time
import serial.tools.list_ports
devices = [port.device for port in serial.tools.list_ports.comports()]

for device in devices:
    if device.count('USB') == 0:
        continue
    print(f'Trying serial at {device}')
    ser = serial.Serial(
        port=device,
        baudrate=9600,
        parity=serial.PARITY_NONE,
        stopbits=serial.STOPBITS_ONE,
        bytesize=serial.EIGHTBITS,
        timeout=1
    )
    full_command = f"RH\r"
    ser.write(full_command.encode('ascii'))
    time.sleep(0.1) # Short wait for response
    response = ser.readline().decode('ascii').strip()
    if response:
        print('serial response: ', response)
    ser.close()

sys.exit('Done reading')

db = DatabaseController()
current_commands = db.get_pending_commands()

print(f'Current commands: {current_commands}')

baths = get_baths()
print('Finished getting baths')
if len(baths) == 0:
    print('No baths found')

for bath in baths:
    for command in current_commands:
        if command['asset_tag'] == bath.asset_tag:
            bath.execute_command(command)

    print(f'Bath: {bath.asset_tag} | Instrument: {bath.pyvisa_instrument} | Status: {bath.status} | Expected status: {bath.expected_status} | Bath timeout: {bath.timeout}')


print(baths)