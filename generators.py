from datetime import datetime
from polysci_bath import Controller, PropertyName
import serial.tools.list_ports
import serial

# Known ethernet baths - add any new ones here
ETHERNET_ADDRESSES = [
    ("10.137.202.222", "100"),
    ("10.137.202.223", "100"),
]

class Generator():
    def __init__(self, asset_tag: str, port: str, status_command: str, status: int=0, expected_status: int=0, identify_command: str='', termination: str='\n', timeout: int=5000) -> None:
        self._status = status
        self._expected_status = expected_status
        self._asset_tag = asset_tag
        self._port = port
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
        return self.query(self.status_command)
    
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
    def port(self):
        return self._port
    
    @port.setter
    def port(self, new_port: str):
        if type(new_port) == str:
            self._port = new_port
        else:
            raise AttributeError('Generator.port must be a str')
        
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
        ser = serial.Serial(
            port=self.port,
            baudrate=9600,
            parity=serial.PARITY_NONE,
            stopbits=serial.STOPBITS_ONE,
            bytesize=serial.EIGHTBITS,
            timeout=1
        )
        print(f'Sending query {queryString} to {self.asset_tag}')
        full_command = f'{queryString}\r'
        ser.write(full_command.encode('ascii'))
        response = ser.readline().decode('ascii').strip()
        print(f'Got response of {response}')
        ser.close()
        return response
    
    def toggle(self) -> None:
        print(f'Toggle called with status of {self.status}')
        if self.status == 1:
            self.query('SO0')
        elif self.status == 0:
            self.query('SO1')

    def set_correct_status(self) -> None:
        self.status = self.get_status()
        if self.status != self.expected_status:
            self.toggle()


class Bath(Generator):
    def __init__(self, asset_tag: str, port: str, password: str='', status: int=0, expected_status: int=1,
                 reading: float=0.0, reference_reading: float=0.0,
                 start_time: datetime=None, end_time: datetime=None):
        super().__init__(asset_tag=asset_tag, port=port, status_command='RO',
                        status=status, expected_status=expected_status,
                        identify_command='RH', termination='\r')
        self._password = password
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

    def query(self, queryString: str) -> str:
        """Override Generator.query to use Controller for both USB and ethernet."""
        result, ctrl = Controller.connect(self.port, password=self._password)
        if not result.success or ctrl is None:
            print(f'Connection to {self.port} failed: {result.error_message}')
            return ''
        
        # Map raw command strings to PropertyName and action
        COMMAND_MAP = {
            'RO': (PropertyName.OPERATING_STATUS, 'get'),
            'RH': (PropertyName.HIGH_ALARM_SETTING, 'get'),
            'RL': (PropertyName.LOW_ALARM_SETTING, 'get'),
            'RT': (PropertyName.INTERNAL_TEMPERATURE, 'get'),
            'RR': (PropertyName.EXTERNAL_TEMPERATURE, 'get'),
            'RS': (PropertyName.SET_POINT_TEMPERATURE, 'get'),
        }

        # Handle set commands (e.g. 'SO1', 'SO0', 'SS-25.0')
        for prefix, prop in [('SO', PropertyName.OPERATING_STATUS),
                              ('SS', PropertyName.SET_POINT_TEMPERATURE),
                              ('SH', PropertyName.HIGH_ALARM_SETTING),
                              ('SL', PropertyName.LOW_ALARM_SETTING)]:
            if queryString.startswith(prefix):
                value = queryString[len(prefix):]
                print(f'Sending query {queryString} to {self.asset_tag}')
                res = ctrl.set(prop, value)
                ctrl.disconnect()
                response = res.value if res.success else ''
                print(f'Got response of {response}')
                return response

        # Handle get commands
        if queryString in COMMAND_MAP:
            prop, _ = COMMAND_MAP[queryString]
            print(f'Sending query {queryString} to {self.asset_tag}')
            res = ctrl.get(prop)
            ctrl.disconnect()
            response = res.value if res.success else ''
            print(f'Got response of {response}')
            return response

        ctrl.disconnect()
        print(f'Unknown command: {queryString}')
        return ''

    def execute_command(self, command: dict) -> None:
        match command['command_type']:
            case 'set_status':
                self.expected_status = int(command['value'])
                self.set_correct_status()
            case 'adjust_set_point':
                self.query(f"SS{command['value']}")


def _try_address(address: str, password: str = '') -> Bath | None:
    print(f'Trying address {address}')
    result, ctrl = Controller.connect(address, password=password)
    if not result.success or ctrl is None:
        return None

    high_limit = ctrl.get(PropertyName.HIGH_ALARM_SETTING).value
    ctrl.disconnect()

    if not high_limit:
        return None

    print(f'Bath with high limit of {high_limit} found')

    asset_tag_map = {
        '191': 'S000101',
        '192': 'S000102',
        '193': 'S000103',
    }

    asset_tag = asset_tag_map.get(high_limit)
    if not asset_tag:
        print(f'Unknown high limit of {high_limit}')
        return None

    bath = Bath(asset_tag, address, password=password)
    bath.set_correct_status()
    return bath

def get_baths() -> list[Bath]:
    baths = []

    # Scan USB serial ports
    # ports = [port.device for port in serial.tools.list_ports.comports()]
    # for port in ports:
    #     if 'USB' not in port:
    #         continue
    #     bath = _try_address(port)
    #     if bath:
    #         baths.append(bath)

    # Scan known ethernet addresses
    for address, password in ETHERNET_ADDRESSES:
        bath = _try_address(address, password)
        if bath:
            baths.append(bath)

    return baths