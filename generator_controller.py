from datetime import datetime
from typing import List
from generators import Bath
from generators import rm
import pyvisa

# Check each instrument connected and find any baths
def getBaths() -> List[Bath]:
    termination = '\r'
    baths = []
    now = datetime.now()
    for resource in rm.list_resources():
        try:
            inst = rm.open_resource(resource)
            inst.timeout = 1500
            inst.read_termination = termination
            inst.write_termination = termination
            highLimit = inst.query('RH')

            if highLimit == '191':
                bath = Bath(generatorID='S000101', pyvisaInstrument=resource)
                
            elif highLimit == '192':
                bath = Bath(generatorID='S000102', pyvisaInstrument=resource)
                bath.startTime = datetime(now.year, now.month, now.day, 8, 0)
                bath.endTime = datetime(now.year, now.month, now.day, 17, 0)

            elif highLimit == '193':
                bath = Bath(generatorID='S000103', pyvisaInstrument=resource)
                bath.startTime = datetime(now.year, now.month, now.day, 8, 0)
                bath.endTime = datetime(now.year, now.month, now.day, 8, 30)

            else:
                print(f'Found bath without correct high limit ({highLimit})')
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


baths = getBaths()
if len(baths) == 0:
    print('No baths found')

for bath in baths:
    if checkTimeRange(bath.startTime, bath.endTime):
        bath.expectedStatus = 1
    else:
        bath.expectedStatus = 0
    bath.setCorrectStatus()

for bath in baths:
    print(f'Bath: {bath.generatorID} | Instrument: {bath.pyvisaInstrument} | Status: {bath.getStatus()} | Expected status: {bath.expectedStatus} | Time until shutdown: {bath.endTime - datetime.now()}')
