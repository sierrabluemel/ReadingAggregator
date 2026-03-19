from datetime import datetime
from typing import List
from generators import Bath
from generators import rm
import pyvisa

# Check each instrument connected and find any baths
def get_baths() -> List[Bath]:
    termination = '\r'
    baths = []
    now = datetime.now()
    for resource in rm.list_resources():
        if resource.count('USB') == 0:
            continue

        print(f'Trying resource at {resource}')
        try:
            inst = rm.open_resource(resource)
            inst.timeout = 1500
            inst.read_termination = termination
            inst.write_termination = termination
            power = inst.query('RW')
            print(f'Power of {power}')
            high_limit = inst.query('RH')

            print(f'Bath with high limit of {high_limit} found')

            if high_limit == '191':
                bath = Bath('S000101', resource)
                
            elif high_limit == '192':
                bath = Bath('S000102', resource)
                bath.start_time = datetime(now.year, now.month, now.day, 8, 0)
                bath.end_time = datetime(now.year, now.month, now.day, 17, 0)

            elif high_limit == '193':
                bath = Bath('S000103', resource)
                bath.start_time = datetime(now.year, now.month, now.day, 8, 0)
                bath.end_time = datetime(now.year, now.month, now.day, 8, 30)

            else:
                continue

            baths.append(bath)

        except pyvisa.errors.VisaIOError:
            continue

    return baths

def checkTimeRange(start_time: datetime, end_time: datetime, now: datetime=datetime.now()) -> bool:
    if start_time and end_time:
        if start_time < now < end_time:
            return True
    return False


baths = get_baths()
if len(baths) == 0:
    print('No baths found')

for bath in baths:
    if checkTimeRange(bath.start_time, bath.end_time):
        bath.expected_status = 1
    else:
        bath.expected_status = 0
    bath.setCorrectStatus()

for bath in baths:
    print(f'Bath: {bath.asset_tag} | Instrument: {bath.pyvisa_instrument} | Status: {bath.get_status()} | Expected status: {bath.expected_status} | Time until shutdown: {bath.end_time - datetime.now()}')


print(baths)