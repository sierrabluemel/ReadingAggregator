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

def get_chamber_address(force_refresh = False) -> str:
    address = subprocess.check_output((f'ip neighbor | grep -i "{CHAMBER_MAC_ADDRESS}" | cut -d" " -f1'), shell=True, stderr=subprocess.STDOUT).decode().strip('\n')
    if not force_refresh:
        return address
    print('Could not find chamber, attempting full scan of 172.16.2.0/24')
    subprocess.check_output('nmap -Pn 172.16.2.0/24 -p 6341', shell=True, stderr=subprocess.STDOUT)
    return subprocess.check_output((f'ip neighbor | grep -i "{CHAMBER_MAC_ADDRESS}" | cut -d" " -f1'), shell=True, stderr=subprocess.STDOUT).decode().strip('\n')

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
        res = self.query(self.status_command)
        if res == '':
            res = 0
        return int(res)
    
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
    
    def set_power_status(self, temperature_value=None, humidity_value=None) -> None:
        if humidity_value:
            raise KeyError(f'Attempted to set humidity value for {self}')
        self.query(f'SO{temperature_value}')
    
    def update_database_status(self, db: DatabaseController) -> None:
        status = self.get_status()
        temperature_set_point = self.query('RS')
        temperature_reading = self.query('RT')
        db.update_generator_status(self.asset_tag, status == 1, temperature_set_point, temperature_reading)

class Chamber(Generator):
    def __init__(self, asset_tag):
        super().__init__(asset_tag, port=6341, status_command='TempControl?', status=0,
                        identify_command='ControllerSerial?', timeout=2000)
        self._socket = None
        self._connect()
        self.status = 1

    def _connect(self) -> None:
        self._socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._socket.settimeout(5.0)
        chamber_address = get_chamber_address()
        try:
            self._socket.connect((chamber_address, self.port))
        except (socket.gaierror, ConnectionRefusedError):
            chamber_address = get_chamber_address(True)
            pass
        try:
            self._socket.connect((chamber_address, self.port))
        except socket.gaierror:
            print(f'Unable to connect to chamber at {chamber_address}:{self.port}')
            return

        print(f'Connected to chamber at {chamber_address}:{self.port} with asset tag {self.asset_tag}')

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

    def get_readings(self) -> list[float]:
        try:
            humidity = self.query('RH?')
            temperature = self.query('TempRef?')
            prt_temperature = self.query('Temp?')
        except OSError:
            return (0, 0)
        readings = [humidity, temperature, prt_temperature]
        for reading in readings:
            if reading == '':
                reading = 999.99
            else:
                reading = float(reading)

        return readings
    
    def get_set_points(self) -> tuple[float]:
        humidity = float(self.query('RHSP?'))
        temperature = float(self.query('TempSP?'))

        return (humidity, temperature)
    
    def get_power_status(self) -> tuple[float]:
        humidity_response = self.query('RHControl?')
        if humidity_response == '':
            humidity_response = 0
        humidity_status = float(humidity_response) == 1

        temperature_response = self.query('TempControl?')
        if temperature_response == '':
            temperature_response = 0
        temperature_status = float(temperature_response) == 1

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

    def set_power_status(self, temperature_value=None, humidity_value=None) -> None:
        if humidity_value != None:
            self.query(f'RHControl={humidity_value}')
        if temperature_value != None:
            self.query(f'TempControl={temperature_value}')
    
    def update_database_status(self, db: DatabaseController) -> None:
        try:
            humidity_on, temperature_on = self.get_power_status()
            humidity_set_point, temperature_set_point = self.get_set_points()
            humidity_reading, temperature_reading, _ = self.get_readings()
        except ValueError:
            print('Did not update database, chamber is not responding')
            return
        db.update_generator_status(self.asset_tag, temperature_on, temperature_set_point, temperature_reading, humidity_on, humidity_set_point, humidity_reading)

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

def get_chamber(equipment: dict) -> Chamber | None:
    try:
        chamber = Chamber('unknown')
        serial = chamber.query(chamber.identify_command)
    except (TimeoutError, ConnectionAbortedError, BrokenPipeError):
        return None

    if int(serial) == 3168:
        return Chamber(equipment['chamber']['asset_tag'])
    else:
        return None
