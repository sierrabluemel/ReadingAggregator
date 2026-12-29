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
        with self.resource_manager.open_resource(self.pyvisa_instrument) as inst:
            self.setup_instrument(inst)

            if self.type == 'super_daq':
                super_daq_setup_commands = [
                    'ABOR',
                    'ROUT:SCAN (@103:105)',
                    'TRIG:COUN 0',
                    'RATE MED',
                    'INIT',
                ]

                operation_status = inst.query_ascii_values('STAT:OPER?')[0]
                self._flush_serial(inst)
                active_channels = inst.query_ascii_values('ROUT:SCAN?')
                
                if operation_status == 16 and active_channels == [103, 104, 105]:
                    inst.close()
                    return

                for command in super_daq_setup_commands:
                    inst.write(command)
    
    def setup_instrument(self, inst: pyvisa.resources.serial.SerialInstrument) -> pyvisa.resources.serial.SerialInstrument:
        inst.timeout = self.timeout
        inst.baud_rate = self.baud_rate
        inst.read_termination = self.read_termination
        inst.write_termination = self.write_termination

        return inst

    def get_reading(self) -> list:
        with self.resource_manager.open_resource(self.pyvisa_instrument) as inst:
            self.setup_instrument(inst)

            if self.type == 'rotronic':
                inst.write('{F00RDD}')
                data = inst.read_bytes(105)
                split_data = str(data).replace(' ', '').split(';')
                humidity, temperature = float(split_data[1]), float(split_data[5])
                parsed_readings = [
                        {
                            'type': 'humidity',
                            'value': humidity,
                            'stable': False,
                            'slope': None,
                            'average': None,
                            'standard_deviation': None,
                            'assumed_set_point': None,
                        },
                        {
                            'type': 'temperature',
                            'value': temperature,
                            'stable': False,
                            'slope': None,
                            'average': None,
                            'standard_deviation': None,
                            'assumed_set_point': None,
                        }
                    ]
            
            elif self.type == 'super_daq':
                self._flush_serial(inst)
                readings = inst.query_ascii_values('FETC?')
                parsed_readings = []
                for reading in readings:
                    parsed_readings.append(
                        {
                            'type': 'temperature',
                            'value': reading,
                            'stable': False,
                            'slope': None,
                            'average': None,
                            'standard_deviation': None,
                            'assumed_set_point': None,
                        }
                    )

        return parsed_readings
    

    def shut_down(self) -> None:
        if self.type == 'super_daq':
            with self.resource_manager.open_resource(self.pyvisa_instrument) as inst:
                self.setup_instrument(inst)

                inst.write('ABOR')
        else:
            print('This device does not have a shutdown sequence')


    def _flush_serial(self, inst) -> None:
        saved_timeout = inst.timeout
        inst.timeout = 200
        try:
            while True:
                inst.read()
        except pyvisa.errors.VisaIOError:
            pass  # timeout = buffer empty
        finally:
            inst.timeout = saved_timeout
