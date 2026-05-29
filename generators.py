from datetime import datetime
from polysci_bath import Controller, PropertyName
from database_controller import DatabaseController
import select
import socket
import subprocess

ETHERNET_ADDRESSES = [
    ("10.137.202.222", "100"), #S000102
    ("10.137.202.223", "100"), #S000103
]

CHAMBER_MAC_ADDRESS = '4C:72:B9:31:FE:CD'
CHAMBER_ETHERNET_ADDRESS = subprocess.check_output((f'ip neighbor | grep -i "{CHAMBER_MAC_ADDRESS}" | cut -d" " -f1'), shell=True, stderr=subprocess.STDOUT).decode().strip('\n')
if CHAMBER_ETHERNET_ADDRESS == '':
    subprocess.check_output('nmap -Pn 172.16.2.0/24 -p 6341', shell=True, stderr=subprocess.STDOUT)
    CHAMBER_ETHERNET_ADDRESS = subprocess.check_output((f'ip neighbor | grep -i "{CHAMBER_MAC_ADDRESS}" | cut -d" " -f1'), shell=True, stderr=subprocess.STDOUT).decode().strip('\n')


class Generator():
    def __init__(self, asset_tag: str, port: str, status_command: str, status: int=0, identify_command: str='', timeout: int=5000) -> None:
        self.status_command = status_command
        self._status = status
        self._asset_tag = asset_tag
        self._port = port
        self._identify_command = identify_command
        self._expected_status = None
        self.timeout = timeout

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
        return int(self.query(self.status_command))
    
    @property
    def expected_status(self):
        if self._expected_status is None:
            self._expected_status = self.get_status()
        return self._expected_status
    
    @expected_status.setter
    def expected_status(self, new_expected_status):
        if new_expected_status < 0 or new_expected_status > 1:
            raise Exception(f'Status can only be 1 or 0, not {new_expected_status}')
        else:
            self._expected_status = int(new_expected_status)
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
    
    def toggle(self) -> None:
        print(f'Toggle called with status of {self.status}')
        if self.status == 1:
            self.query('SO0')
            self._status = 0
        elif self.status == 0:
            self.query('SO1')
            self._status = 1

    def set_correct_status(self) -> None:
        self.status = self.get_status()
        if self.status != self.expected_status:
            print(f'Changing status for bath {self.asset_tag} to {self.expected_status}')
            self.toggle()


class Bath(Generator):
    def __init__(self, asset_tag: str, port: str, password: str = '', status: int=0,
                 reading: float=0.0, reference_reading: float=0.0):

        super().__init__(asset_tag=asset_tag, port=port, status_command='RO',
                        status=status, identify_command='RH')

        self._password = password
        self._reading = reading
        self._reference_reading = reference_reading
        self._ctrl = None
        self._connect()

    def _connect(self):
        result, ctrl = Controller.connect(self.port, password=self._password)
        if result.success and ctrl:
            self._ctrl = ctrl
        else:
            raise ConnectionError(f"Failed to connect to bath at {self.port}: {result.error_message}")

    def disconnect(self):
        if self._ctrl:
            self._ctrl.disconnect()
            self._ctrl = None

    def query(self, queryString: str) -> str:
        if not self._ctrl:
            self._connect()

        COMMAND_MAP = {
            'RO': (PropertyName.OPERATING_STATUS, 'get'),
            'RH': (PropertyName.HIGH_ALARM_SETTING, 'get'),
            'RL': (PropertyName.LOW_ALARM_SETTING, 'get'),
            'RT': (PropertyName.INTERNAL_TEMPERATURE, 'get'),
            'RR': (PropertyName.EXTERNAL_TEMPERATURE, 'get'),
            'RS': (PropertyName.SET_POINT_TEMPERATURE, 'get'),
        }

        for prefix, prop in [('SO', PropertyName.OPERATING_STATUS),
                              ('SS', PropertyName.SET_POINT_TEMPERATURE),
                              ('SH', PropertyName.HIGH_ALARM_SETTING),
                              ('SL', PropertyName.LOW_ALARM_SETTING)]:
            if queryString.startswith(prefix):
                value = queryString[len(prefix):]
                print(f'Sending query {queryString} to {self.asset_tag}')
                res = self._ctrl.set(prop, value)
                response = res.value if res.success else ''
                print(f'Got response of {response}')
                return response

        if queryString in COMMAND_MAP:
            prop, _ = COMMAND_MAP[queryString]
            print(f'Sending query {queryString} to {self.asset_tag}')
            res = self._ctrl.get(prop)
            response = res.value if res.success else ''
            print(f'Got response of {response}')
            return response

        print(f'Unknown command: {queryString}')
        return ''
    
    def set_temperature(self, newTemperature: float):
        self.query(f'SS{newTemperature}')
    
    def update_database_status(self, db: DatabaseController) -> None:
        status = self.get_status()
        set_point = self.query('RS')
        current_reading = self.query('RT')
        db.update_generator_status(self.asset_tag, status == 1, set_point, current_reading)

class Chamber(Generator):
    def __init__(self, asset_tag):
        super().__init__(asset_tag, port=6341, status_command='TempControl?', status=0,
                        identify_command='HC2-SSerial?', timeout=5000)
        self._socket = None
        self._connect()

    def _connect(self) -> None:
        self._socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._socket.settimeout(5.0)
        self._socket.connect((CHAMBER_ETHERNET_ADDRESS, self.port))
        print(f'Connected to chamber at {CHAMBER_ETHERNET_ADDRESS}:{self.port}')

    def disconnect(self) -> None:
        if self._socket:
            self._socket.close()
            self._socket = None

    def query(self, queryString: str) -> str:
        if not self._socket:
            self._connect()

        received_message = ''
        self._socket.send((queryString + '\r\n').encode())

        ready, _, _ = select.select([self._socket], [], [], 5.0)
        if not ready:
            print(f'No response received for query: {queryString}')
            return ''

        while True:
            chunk = self._socket.recv(1024)
            if not chunk:
                self.disconnect()
                break
            received_message += chunk.decode()

            ready, _, _ = select.select([self._socket], [], [], 0.2)
            if not ready:
                break

        return received_message

    def __del__(self):
        self.disconnect()

    def get_readings(self) -> tuple[float]:
        humidity = float(self.query('RH?'))
        temperature = float(self.query('Temp?'))

        return (humidity, temperature)
    
    def get_set_points(self) -> tuple[float]:
        humidity = float(self.query('RHSP?'))
        temperature = float(self.query('TempSP?'))

        return (humidity, temperature)
    
    def get_power_status(self) -> tuple[float]:
        humidity_status = float(self.query('RHControl?'))
        temperature_status = float(self.query('TempControl?'))

        return (humidity_status, temperature_status)
    
    def get_water_level(self) -> int:
        water_level = int(self.query('WaterLevel?'))

        return water_level
    
    def get_desiccant_levels(self) -> tuple[int]:
        desiccant1 = int(self.query('Desiccant1DP?'))
        desiccant2 = int(self.query('Desiccant2DP?'))

        return (desiccant1, desiccant2)

    def set_temperature(self, newTemperature: float):
        self.query(f'TempSP={newTemperature}')
    
    def set_humidity(self, newHumidity: float):
        self.query(f'RHSP={newHumidity}')

    def set_power_status(self, humidty_value=None, temperature_value=None) -> None:
        if humidty_value != None:
            self.query(f'RHControl={humidty_value}')
        if temperature_value != None:
            self.query(f'TempControl={temperature_value}')

def _try_address(address: str, password: str = '') -> Bath | None:
    print(f'Trying address {address}')
    try:
        bath = Bath('unknown', address, password=password)
    except ConnectionError as e:
        print(f'Connection failed: {e}')
        return None

    res = bath._ctrl.get(PropertyName.HIGH_ALARM_SETTING)
    high_limit = res.value if res.success else None

    if not high_limit:
        bath.disconnect()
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
        bath.disconnect()
        return None

    bath.asset_tag = asset_tag
    bath.set_correct_status()
    return bath

def get_baths(db: DatabaseController) -> list[Bath]:
    baths: list[Bath] = []
    for address, password in ETHERNET_ADDRESSES:
        bath = _try_address(address, password)
        if bath:
            baths.append(bath)
    for bath in baths:
        bath.update_database_status(db)
    return baths