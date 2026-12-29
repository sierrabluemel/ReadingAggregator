from numpy import average
from device import Device
from scipy.stats import linregress
from datetime import datetime, timezone
import pyvisa
import statistics
import pandas as pd

class InstrumentManager:
    devices = dict()
    resource_manager: pyvisa.ResourceManager = pyvisa.ResourceManager()
    instrument_list = resource_manager.list_resources()
    print(f'Instruments found: {instrument_list}')
    
    def __init__(self, equipment) -> None:
        self.equipment = equipment
        self.devices = self.get_devices()
        self.last_readings = []
    
    def get_devices(self):
        for instrument in self.instrument_list:
            try:
                with self.resource_manager.open_resource(instrument) as inst:
                    inst.timeout = 500
                    inst.baud_rate = 19200
                    inst.read_termination = '\r'
                    inst.write_termination = '\r'

                    if instrument.count('ACM') > 0:
                        try:
                            id = inst.query('*IDN?')
                            if id.startswith('FLUKE,1586A'): # This instrument is a FLUKE SuperDAQ
                                super_daq = Device('super_daq', self.resource_manager, instrument, timeout=5000)
                                self.devices['super_daq'] = super_daq
                                continue
                        except pyvisa.errors.VisaIOError as error:
                            print('------------------------PYVISA ERROR: ', error)
                            pass

                    if instrument.count('USB') > 0:
                        try:
                            inst.write('{F00RDD}')
                            data = inst.read_bytes(105)
                            split_data = str(data).replace(' ', '').split(';')
                            model = split_data[17]
                            serial_number = split_data[16]
                            if model == 'HC2A':
                                rotronic = Device('rotronic', self.resource_manager, instrument)
                                # if int(serial_number) == 24058834:
                                if int(serial_number) == int(self.equipment['rotronic']['serial_number']):
                                    self.devices['rotronic'] = rotronic
                                else:
                                    self.devices['rotronic_backup'] = rotronic
                        except pyvisa.errors.VisaIOError:
                            pass

            except pyvisa.errors.VisaIOError:
                continue

        return self.devices
    
    
    def get_stability_data(self, readings: list, time_deltas: list, is_rotronic_humidity: bool = False) -> dict:
        readingsAverage = average(readings)

        stability_data = {
            'average': readingsAverage,
            'slope': linregress(time_deltas, readings).slope,
            'standard_deviation': statistics.stdev(readings),
            'assumed_set_point': round(readingsAverage)
        }

        if is_rotronic_humidity:
            stability_data['assumed_set_point'] = round(readingsAverage, -1)

        return stability_data
    

    def get_reference_readings(self, stability_df: pd.DataFrame) -> list:
        rotronic: Device = self.devices['rotronic']
        try:
            rotronic_backup: Device = self.devices['rotronic_backup']
        except KeyError:
            rotronic_backup = None
        super_daq: Device = self.devices['super_daq']
        timestamp = datetime.now(timezone.utc)

        attempts = 1
        max_attempts = 3
        while attempts <= max_attempts:
            try:
                super_daq_readings = super_daq.get_reading()
                break
            except pyvisa.errors.VisaIOError:
                attempts += 1
                if attempts <= max_attempts:
                    self._recover_super_daq(super_daq)

        if attempts > max_attempts:
            raise Exception(f'Exceeded max attempts to get SuperDAQ readings at {datetime.now()}')
        

        all_reference_readings = super_daq_readings

        for reading in super_daq_readings:
            reading['asset_tag'] = self.equipment[f'reference{all_reference_readings.index(reading)+1}']['asset_tag']
            reading['timestamp'] = timestamp

        rotronic_readings = rotronic.get_reading()

        for reading in rotronic_readings:
            reading['asset_tag'] = self.equipment['rotronic']['asset_tag']
            reading['timestamp'] = timestamp
            all_reference_readings.append(reading)

        if rotronic_backup:
            rotronic_backup_readings = rotronic_backup.get_reading()

            for reading in rotronic_backup_readings:
                reading['asset_tag'] = self.equipment['rotronic_backup']['asset_tag']
                reading['timestamp'] = timestamp
                all_reference_readings.append(reading)

        for reading in all_reference_readings:
            reading_stability_df: pd.DataFrame = stability_df.loc[(stability_df['asset_tag'] == reading['asset_tag']) & (stability_df['type'] == reading['type'])]
            reading_list = reading_stability_df['value'].to_list()

            timestamps = reading_stability_df['timestamp'].to_list()
            millisecond_deltas = []
            for timestamp in timestamps:
                if timestamps.index(timestamp) == 0:
                    millisecond_deltas.append(0)
                else:
                    millisecond_deltas.append((timestamp - timestamps[0]).total_seconds())

            if len(reading_list) > 1:
                is_humidity = reading['type'] == 'humidity'
                stability_data = self.get_stability_data(reading_list, millisecond_deltas, is_humidity)
                reading.update(stability_data)

        self.last_readings = all_reference_readings


        return all_reference_readings
    
    def is_reading_stable(self, reading: dict, criteria: dict):
        stable = True
        criteria_types = ['slope', 'standard_deviation']
        distance_from_set_point = abs(reading['assumed_set_point'] - reading['average'])

        for criterion in criteria_types:
            if reading[criterion] > criteria[criterion]:
                stable = False

        if distance_from_set_point > criteria['set_point_tolerance']:
            stable = False

        return stable
    
    def shut_down(self) -> None:
        self.devices['super_daq'].shut_down()


    def _recover_super_daq(self, super_daq) -> None:
        try:
            with self.resource_manager.open_resource(
                super_daq.pyvisa_instrument
            ) as inst:
                super_daq.setup_instrument(inst)
                super_daq._flush_serial(inst)
                inst.write('ABOR')
                time.sleep(0.3)
                super_daq._flush_serial(inst)
        except pyvisa.errors.VisaIOError:
            pass