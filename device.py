import pyvisa

class Device():
    def __init__(self, type: str, resource_manager: pyvisa.ResourceManager, pyvisa_instrument: pyvisa.resources.serial.SerialInstrument, baud_rate: int = 19200, termination: str = '\r', timeout: int = 2000) -> None:
        self.type = type
        self.resource_manager = resource_manager
        self.pyvisa_instrument = pyvisa_instrument
        self.baud_rate = baud_rate
        self.read_termination = termination
        self.write_termination = termination
        self.timeout = timeout

        self.setup_device()

    def __repr__(self):
        return f"'{self.type}' Device at {self.pyvisa_instrument}"

    def setup_device(self):
        inst = self.setup_instrument()

        if self.type == 'super_daq':
            super_daq_setup_commands = [
                'ROUT:SCAN (@103:105)',
                'TRIG:COUN 0',
                'RATE MED',
                'INIT',
            ]
            operation_status = inst.query_ascii_values('STAT:OPER?')[0]
            active_channels = inst.query_ascii_values('ROUT:SCAN?')
            
            if operation_status == 16 and active_channels == [103, 104, 105]:
                inst.close()
                return

            for command in super_daq_setup_commands:
                inst.write(command)
        
        inst.close()
    
    def setup_instrument(self) -> pyvisa.resources.serial.SerialInstrument:
        inst: pyvisa.resources.serial.SerialInstrument = self.resource_manager.open_resource(self.pyvisa_instrument)
        self.inst = inst

        self.inst.timeout = self.timeout
        self.inst.baud_rate = self.baud_rate
        self.inst.read_termination = self.read_termination
        self.inst.write_termination = self.write_termination

        return self.inst

    def get_reading(self) -> list:
        self.setup_instrument()

        if self.type == 'rotronic':
            self.inst.write('{F00RDD}')
            data = self.inst.read_bytes(105)
            split_data = str(data).replace(' ', '').split(';')
            humidity, temperature = float(split_data[1]), float(split_data[5])
            parsed_readings = [
                {
                'readings': [
                    {
                        'type': 'humidity',
                        'current': humidity,
                        'stable': False,
                        'slope': None,
                        'average': None,
                        'standard_deviation': None,
                        'assumed_set_point': None,
                    },
                    {
                        'type': 'temperature',
                        'current': temperature,
                        'stable': False,
                        'slope': None,
                        'average': None,
                        'standard_deviation': None,
                        'assumed_set_point': None,
                    }
                ]
            }]
        
        elif self.type == 'super_daq':            
            readings = self.inst.query_ascii_values('FETC?')
            parsed_readings = []
            for reading in readings:
                parsed_readings.append({
                    'readings': [
                    {
                        'type': 'temperature',
                        'current': reading,
                        'stable': False,
                        'slope': None,
                        'average': None,
                        'standard_deviation': None,
                        'assumed_set_point': None,
                    }
                ]
            })

        self.inst.close()

        return parsed_readings