from numpy import average
from device import Device
from scipy.stats import linregress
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
    
    

    def get_reference_readings(self, stability_range: pd.DataFrame) -> list:
        rotronic: Device = None
        super_daq: Device = None

        super_daq = self.devices['super_daq']
        rotronic = self.devices['rotronic']

        super_daq_readings = super_daq.get_reading()

        for reading in super_daq_readings:
            asset_tag = self.equipment[f'reference{super_daq_readings.index(reading)+1}']['asset_tag']
            reading['asset_tag'] = asset_tag

            if len(stability_range) > 1:
                temperatures = []
                timestamps = stability_range['timestamp']
                time_deltas = [(i-j).microseconds/1000 for i, j in zip(timestamps[:-1], timestamps[1:])] # gets milliseconds between readings
                time_deltas.insert(0, 0)

                for data in stability_range['reference_data']:
                    for row in data:
                        if type(row) != list:
                            if row['asset_tag'] == asset_tag:
                                for r in row['readings']:
                                    temperatures.append(r['current'])

                readingAverage = average(temperatures)
                reading['readings'][0]['slope'] = linregress(time_deltas, temperatures).slope
                reading['readings'][0]['average'] = readingAverage
                reading['readings'][0]['standard_deviation'] = statistics.stdev(temperatures)
                reading['readings'][0]['assumed_set_point'] = round(readingAverage)

        rotronic_reading = rotronic.get_reading()[0]

        asset_tag = self.equipment['rotronic']['asset_tag']
        rotronic_reading['asset_tag'] = asset_tag

        if len(stability_range) > 1:
            temperatures = []
            humidities = []
            timestamps = stability_range['timestamp']
            time_deltas = [(i-j).microseconds/1000 for i, j in zip(timestamps[:-1], timestamps[1:])] # gets milliseconds between readings
            time_deltas.insert(0, 0)

            for data in stability_range['reference_data']:
                for row in data:
                    if row['asset_tag'] == asset_tag:
                        for r in row['readings']:
                            if r['type'] == 'temperature':
                                temperatures.append(r['current'])
                            elif r['type'] == 'humidity':
                                humidities.append(r['current'])
                            else:
                                raise ValueError(f'Reading with type: {row['type']} is not valid')
                            
            print('rotronic: ', rotronic_reading)

            for reading in rotronic_reading['readings']:
                if reading['type'] == 'temperature':
                    readingAverage = average(temperatures)
                    reading['slope'] = linregress(time_deltas, temperatures).slope
                    reading['average'] = readingAverage
                    reading['standard_deviation'] = statistics.stdev(temperatures)
                    reading['assumed_set_point'] = round(readingAverage/5)*5
                elif reading['type'] == 'humidity':
                    readingAverage = average(humidities)
                    reading['slope'] = linregress(time_deltas, humidities).slope
                    reading['average'] = readingAverage
                    reading['standard_deviation'] = statistics.stdev(humidities)
                    reading['assumed_set_point'] = round(readingAverage, -1)
                else:
                    raise ValueError(f'Reading with type: {reading['type']} is not valid')


        reference_readings = super_daq_readings
        reference_readings.append(rotronic_reading)

        self.last_readings = reference_readings

        return reference_readings