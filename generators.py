from datetime import datetime
import pyvisa

rm = pyvisa.ResourceManager()
termination = '\r'

class Generator():
    def __init__(self, asset_tag: str, pyvisa_instrument: str, status_command: str, status: int=0, expected_status: int=0, identify_command: str='', termination: str='\n', timeout: int=500) -> None:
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
        if type(new_status) != int:
            self._status = new_status
        elif new_status < 0 or new_status > 1:
            raise Exception(f'Status can only be 1 or 0, not {new_status}')
        else:
            self._status = new_status
        
        self.set_correct_status()
    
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
            inst = rm.open_resource(new_instrument)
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
            if queryString.startswith('R'):
                while True:
                    try:
                        query = inst.query(queryString)
                        break
                    except pyvisa.errors.VisaIOError:
                        continue
            else:
                query = inst.write(queryString)
                try:
                    inst.read()
                except pyvisa.errors.VisaIOError:
                    pass
            return query
    
    def toggle(self) -> int|None:
        toggledTo = None
        if self.status == 1:
            self.query('SO0')
            toggledTo = 0
        elif self.status == 0:
            self.query('SO1')
            toggledTo = 1
        return toggledTo
        
    def get_status(self) -> str|int:
        status = self.query(self.status_command)

        while True:
            try:
                status = int(status)
                break
            except ValueError:
                print(f'bad status: {status}')
                status = self.query(self.status_command)

        return status

    def set_correct_status(self) -> None:
        self.get_status()
        print(f'setting correct status {self.status} | {self.expected_status}')
        if self.status != self.expected_status:
            self.toggle()

class Bath(Generator):
    def __init__(self, asset_tag: str, pyvisa_instrument: str, status: int=0, expected_status: int=0, reading: float=0.0, reference_reading: float=0.0, start_time: datetime=None, end_time: datetime=None):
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
                self.status = int(command['value'])
            # case 'adjust_set_point':
            #     self.

# Check each instrument connected and find any baths
def get_baths() -> list[Bath]:
    termination = '\r'
    baths = []
    for resource in rm.list_resources():
        if resource.count('USB') == 0:
            continue

        print(f'Trying resource at {resource}')
        try:
            inst = rm.open_resource(resource)
            inst.timeout = 500
            inst.read_termination = termination
            inst.write_termination = termination
            high_limit = inst.query('RH')

            print(f'Bath with high limit of {high_limit} found')

            if high_limit == '191':
                bath = Bath('S000101', resource)
                
            elif high_limit == '192':
                bath = Bath('S000102', resource)

            elif high_limit == '193':
                bath = Bath('S000103', resource)

            else:
                continue

            baths.append(bath)

        except pyvisa.errors.VisaIOError:
            continue

    return baths
