from datetime import datetime
import pyvisa

rm = pyvisa.ResourceManager()
termination = '\r'

class Generator():
    def __init__(self, asset_tag: str, pyvisa_instrument: str, status_command: str, status: int=0, expected_status: int=0, identify_command: str='', termination: str='\n', timeout: int=5000) -> None:
        self._status = status
        self._expected_status = expected_status
        self._asset_tag = asset_tag
        self._pyvisa_instrument = pyvisa_instrument
        self._identify_command = identify_command
        self.termination = termination
        self.timeout = timeout
        self.status_command = status_command

    @property
    def status(self):
        return self._status
    
    @status.setter
    def status(self, new_status: int):
        new_status = int(new_status)

        if new_status < 0 or new_status > 1:
            raise Exception(f'Status can only be 1 or 0, not {new_status}')
        else:
            self._status = new_status

    def get_status(self) -> int:
        response = self.query(self.status_command)

        return response
    
    @property
    def expected_status(self):
        return self._expected_status
    
    @expected_status.setter
    def expected_status(self, new_expected_status):
        if type(new_expected_status) != int:
            self._expected_status = new_expected_status
        elif new_expected_status < 0 or new_expected_status > 1:
            raise Exception(f'Status can only be 1 or 0, not {new_expected_status}')
        else:
            self._expected_status = new_expected_status
        
        self.set_correct_status()


    @property
    def asset_tag(self):
        return self._asset_tag
    
    @asset_tag.setter
    def asset_tag(self, new_asset_tag: str):
        if type(new_asset_tag) == str:
            self._asset_tag = new_asset_tag
        else:
            raise AttributeError('Generator.asset_tag must be a str')
        
    @property
    def pyvisa_instrument(self):
        return self._pyvisa_instrument
    
    @pyvisa_instrument.setter
    def pyvisa_instrument(self, new_instrument: str):
        if type(new_instrument) == str:
            with rm.open_resource(new_instrument) as inst:
                inst.timeout = self.timeout
                inst.read_termination = self.termination
                inst.write_termination = self.termination
                self._pyvisa_instrument = inst
        else:
            raise AttributeError('Generator.pyvisa_instrument must be a str')
        
    @property
    def identify_command(self):
        return self._identify_command
    
    @identify_command.setter
    def identify_command(self, new_command: str):
        if type(new_command) == str:
            self._identify_command = new_command
        else:
            raise AttributeError('Generator.identify_command must be a str')
    
    def query(self, queryString: str) -> str:
        with rm.open_resource(self.pyvisa_instrument) as inst:
            inst.timeout = self.timeout
            inst.write_termination = self.termination
            inst.read_termination = self.termination
            print(f'Sending query {queryString} to {self.asset_tag}')
            query = inst.query(queryString)
            print(f'got response of {query}')
            return query
    
    def toggle(self) -> None:
        print(f'toggle called with status of {self.status}')
        if self.status == 1:
            self.query('SO0')
        elif self.status == 0:
            self.query('SO1')

    def set_correct_status(self) -> None:
        print(f'correction called with start status {self.status}')
        self.status = self.get_status()
        print(f'end status {self.status}')
        if self.status != self.expected_status:
            self.toggle()

class Bath(Generator):
    def __init__(self, asset_tag: str, pyvisa_instrument: str, status: int=0, expected_status: int=1, reading: float=0.0, reference_reading: float=0.0, start_time: datetime=None, end_time: datetime=None):
        super().__init__(asset_tag=asset_tag, pyvisa_instrument=pyvisa_instrument, status_command='RO', status=status, expected_status=expected_status, identify_command='RH', termination='\r')
        self._reading = reading
        self._reference_reading = reference_reading
        self.start_time = start_time
        self.end_time = end_time

    @property
    def reference_reading(self):
        return self._reference_reading
    
    @reference_reading.setter
    def reference_reading(self, new_reference_reading: float):
        if type(new_reference_reading) == float:
            self._reference_reading = new_reference_reading
        else:
            raise AttributeError('Bath.reference_reading must be a float')

    @property
    def reading(self):
        return self._reading
    
    @reading.setter
    def reading(self, new_reading: float):
        if type(new_reading) == float:
            self._reading = new_reading
        else:
            raise AttributeError('Bath.reading must be a float')

    def execute_command(self, command: dict) -> None:
        match command['command_type']:
            case 'set_status':
                self.expected_status = int(command['value'])
                self.set_correct_status()
            case 'adjust_set_point':
                self.query(f'SS{command['value']}')

# Check each instrument connected and find any baths
def get_baths() -> list[Bath]:
    termination = '\r'
    baths = []
    resources = rm.list_resources()
    for resource in resources:
        if resource.count('USB') == 0:
            continue

        print(f'Trying resource at {resource}')
        try:
            with rm.open_resource(resource) as inst:
                inst.timeout = 5000
                inst.read_termination = termination
                inst.write_termination = termination

                start = datetime.now()
                inst.write('RO')
                bath_status = inst.read()
                print(f'Bath status: {bath_status}')
                inst.write('RH')
                high_limit = inst.read()
                print(f'Section took {datetime.now() - start}')


        except pyvisa.errors.VisaIOError:
            print(f'Trying serial')
            import serial
            import time
            ser = serial.Serial(
                port=resource.replace('ASRL', '').replace('::INSTR', ''),
                baudrate=9600,
                parity=serial.PARITY_NONE,
                stopbits=serial.STOPBITS_ONE,
                bytesize=serial.EIGHTBITS,
                timeout=1
            )
            import serial.tools.list_ports
            print(f'open ports: {[f"* **{port.device}** - {port.description} [{port.hwid}]" for port in serial.tools.list_ports.comports()]}')
            full_command = f"\x02RH\r"
            ser.write(full_command.encode('ascii'))
            time.sleep(1) # Short wait for response
            print('serial response: ', ser.readline().decode('ascii').strip())
            print(f'Skipping resource at {resource}')
            continue

        print(f'Bath with high limit of {high_limit} found')
        asset_tag = ''

        if high_limit == '191':
            asset_tag = 'S000101'

        elif high_limit == '192':
            asset_tag = 'S000102'

        elif high_limit == '193':
            asset_tag = 'S000103'

        else:
            continue
        
        print('creating bath')
        bath = Bath(asset_tag, resource)
        bath.set_correct_status()
        print('bath created')
        baths.append(bath)

    return baths
