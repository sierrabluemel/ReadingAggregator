from numpy import average
from device import Device
from scipy.stats import linregress
from datetime import datetime, timezone
import requests
import pyvisa
import statistics
import pandas as pd

class InstrumentManager:
    devices = dict()
    resource_manager: pyvisa.ResourceManager = pyvisa.ResourceManager()
    instrument_list = resource_manager.list_resources()
    print(instrument_list)
    
    def __init__(self) -> None:
        self.equipment = self.get_equipment()
        self.devices = self.get_devices()
        self.last_readings = []

    def get_equipment(self) -> dict:
        equipment_list = None
        while equipment_list == None:
            response = requests.get('https://api.sensorcalibrations.com/api/get-equipment', timeout=2)
            if response.ok:
                response = response.json()
                equipment_list = response
        
        equipment = dict()
        for row in equipment_list:
            if row['asset_tag'] == 'S000101':
                equipment['bath1'] = row
            elif row['asset_tag'] == 'S000102':
                equipment['bath2'] = row
            elif row['asset_tag'] == 'S000103':
                equipment['bath3'] = row
            elif row['asset_tag'] == 'S000105':
                equipment['chamber'] = row

        for row in equipment_list:
            if row['asset_tag'] == equipment['bath1']['reference_tag']:
                equipment['reference1'] = row
            elif row['asset_tag'] == equipment['bath2']['reference_tag']:
                equipment['reference2'] = row
            elif row['asset_tag'] == equipment['bath3']['reference_tag']:
                equipment['reference3'] = row
            elif row['asset_tag'] == equipment['chamber']['reference_tag']:
                equipment['rotronic'] = row
            elif row['reference_tag'] == row['asset_tag']:
                equipment['superDaq'] = row
        
        return equipment
    
    def get_devices(self):
        for instrument in self.instrument_list:
            try:
                inst: pyvisa.resources.SerialInstrument = self.resource_manager.open_resource(instrument)
                inst.timeout = 500
                inst.baud_rate = 19200
                inst.read_termination = '\r'
                inst.write_termination = '\r'

                try:
                    id = inst.query('*IDN?')
                    if id.startswith('FLUKE,1586A'): # This instrument is a FLUKE SuperDAQ
                        super_daq = Device('super_daq', self.resource_manager, instrument, timeout=5000)
                        self.devices['super_daq'] = super_daq
                        continue
                except pyvisa.errors.VisaIOError as error:
                    pass

                try:
                    inst.write('{F00RDD}')
                    data = inst.read_bytes(105)
                    split_data = str(data).replace(' ', '').split(';')
                    model = split_data[17]
                    if model == 'HC2A':
                        rotronic = Device('rotronic', self.resource_manager, instrument)
                        self.devices['rotronic'] = rotronic
                except pyvisa.errors.VisaIOError:
                    pass
                
                inst.close()
            except pyvisa.errors.VisaIOError:
                continue

        return self.devices
    
    
    def get_stability_data(self, readings: list, time_deltas: list) -> dict:
        readingsAverage = average(readings)

        stability_data = {
            'average': readingsAverage,
            'slope': linregress(time_deltas, readings).slope,
            'standard_deviation': statistics.stdev(readings),
            'assumed_set_point': round(readingsAverage, -1),
            'assumed_set_point': round(readingsAverage/5)*5, #temperature for rotronic
        }

        return stability_data
    

    def get_reference_readings(self, stability_df: pd.DataFrame) -> list:
        rotronic: Device = None
        super_daq: Device = None
        timestamp = datetime.now(timezone.utc)

        super_daq = self.devices['super_daq']
        rotronic = self.devices['rotronic']

        super_daq_readings = super_daq.get_reading()

        all_reference_readings = super_daq_readings

        for reading in super_daq_readings:
            reading['asset_tag'] = self.equipment[f'reference{all_reference_readings.index(reading)+1}']['asset_tag']
            reading['timestamp'] = timestamp

        rotronic_readings = rotronic.get_reading()

        for reading in rotronic_readings:
            reading['asset_tag'] = self.equipment['rotronic']['asset_tag']
            reading['timestamp'] = timestamp
            all_reference_readings.append(reading)

        for reading in all_reference_readings:
            reading_stability_df: pd.DataFrame = stability_df.loc[(stability_df['asset_tag'] == reading['asset_tag']) & (stability_df['type'] == reading['type'])]
            reading_list = reading_stability_df['value'].to_list()

            timestamps = reading_stability_df['timestamp'].to_list()
            millisecond_deltas = []
            first_timestamp = timestamps[0]
            for timestamp in timestamps:
                if timestamps.index(timestamp) == 0:
                    millisecond_deltas.append(0)
                else:
                    millisecond_deltas.append((timestamp - first_timestamp).total_seconds())
            
            print('milliseconds: ', millisecond_deltas)
            if len(reading_list) > 1:
                stability_data = self.get_stability_data(reading_list, millisecond_deltas)
                print('Stability data: \n', stability_data)
                reading.update(stability_data)

        self.last_readings = all_reference_readings


        return all_reference_readings