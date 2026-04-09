import pyvisa
from generators import Bath

rm = pyvisa.ResourceManager()
termination = '\r'
print(rm.list_resources())
for instrument in rm.list_resources():
    with rm.open_resource(instrument) as inst:
        inst.read_termination = termination
        inst.write_termination = termination
        highLimit = inst.query('IDN?')
        
        print(f'{instrument}: {highLimit}')