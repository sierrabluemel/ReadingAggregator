from datetime import datetime, timezone, timedelta
from scipy.stats import linregress
from config import config
import pandas as pd
import statistics
import psycopg2
import requests
import pyvisa
import json
import time

'''
This script utilizes pyvisa and datetime to automate the collecting
and the uploading of lab data
'''

# -------------------Global Variables-----------------------
scanTime = 3 # minimum seconds between scans (Limited by Fluke Super DAQ scan speed of approx 1 second per channel active)
rm = pyvisa.ResourceManager() # Resource manager to communicate with USB devices
monnitSensorReadings = {}
currentSensorReadings = []

time.sleep(10)
params = config()
conn = psycopg2.connect(**params)
cur = conn.cursor()


# -------------------Global Functions-----------------------

# Find the pyvisa identifiers for each connected instrument
def identify_instruments() -> dict:
    equipment, equipmentList = getEquipment()
    resources = {
        'SuperDaq': None,
        'Rotronic': {},
    }
    instrumentList = rm.list_resources() # Open instrument list
    print(instrumentList)
    for instrument in instrumentList: # Cycle through each instrument available
        print(f'Checking instrument {instrument}')
        try:
            with rm.open_resource(instrument) as inst: # Open instrument to try different command structure
                try:
                    inst.baud_rate = 19200
                    inst.read_termination = '\r'
                    inst.write_termination = '\r'
                    id = inst.query('*IDN?') # Get instrument to identify
                    print('ID: ', id)
                    if id.startswith('FLUKE,1586A'): 
                        resources['SuperDaq'] = instrument
                except TimeoutError as error:
                    write_to_error_log(f'{inst}: {error}')
                finally: # This error indicates the device is a rotronic
                    try:
                        inst.baud_rate = 19200
                        inst.write('{F00RDD}') # Send request to Rotronic for data
                        humidity_return_data = inst.read_bytes(105) # Receive Rotronic data
                        humidity_data = str(humidity_return_data).replace(' ', '').split(';') # Parse Rotronic data
                        serial_number = int(humidity_data[16])
                        resources['Rotronic'][equipment['rotronic']['asset_tag']] = instrument
                    except pyvisa.errors.VisaIOError:
                        pass
        except pyvisa.errors.VisaIOError:
            continue
    print('Resources: ', resources)  
    return resources

# Creates instrument and starts scan
def setup_super_daq():
    superDaq = rm.open_resource(instruments['SuperDaq'])
    superDaq.baud_rate = 19200
    superDaq.read_termination = '\r'
    superDaq.write_termination = '\r'
    superDaq.timeout = 2000
    superDaqSetup = [
        '*RCL DEFAULT',
        'ROUT:SCAN (@103:105)',
        'TRIG:COUN 0',
        'RATE MED',
        'INIT',
    ]
    for command in superDaqSetup:
        superDaq.write(command)
    return superDaq


# Parse readings to get float output
def parseReading(reading: str) -> list:
    reading = reading.split('|')
    humidity = float(reading[0])
    temperature = float(reading[1])

    return humidity, temperature

def getEquipment() -> tuple[dict, dict]:
    equipmentList = None
    while equipmentList == None:
        response = requests.get('https://api.sensorcalibrations.com/api/get-equipment', timeout=2)
        if response.ok:
            try:
                response = response.json()
                equipmentList = response
            except Exception as error:
                write_to_error_log(f'Error converting equipment list to json: {error}')
                continue

    equipment = dict()
    for row in equipmentList:
        if row['asset_tag'] == 'S000101':
            equipment['bath1'] = row
        elif row['asset_tag'] == 'S000102':
            equipment['bath2'] = row
        elif row['asset_tag'] == 'S000103':
            equipment['bath3'] = row
        elif row['asset_tag'] == 'S000105':
            equipment['chamber'] = row

    for row in equipmentList:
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
    
    return equipment, equipmentList


# Add values to database
def add_rolling_data(timestamp: datetime, lab_humidity: float, lab_temperature: float, rotronic_data: dict, prt_readings_celsius: dict, devices_under_test_readings: dict, monnitSensorReadings: dict, super_daq_stability: dict) -> None:
    query = 'INSERT INTO rolling_data (timestamp, lab_humidity, lab_temperature, rotronic_data, prt_readings_celsius, devices_under_test, monnit_sensor_data, super_daq_data) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)'
    cur.execute(query, (timestamp, lab_humidity, lab_temperature, json.dumps(rotronic_data), json.dumps(prt_readings_celsius), json.dumps(devices_under_test_readings), json.dumps(monnitSensorReadings), json.dumps(super_daq_stability)))
    conn.commit()

# Remove old data from the rolling database
def cleanup_rolling_data(hours: int=24) -> None:
    cutoff_time = datetime.now(timezone.utc) - timedelta(hours=hours)
    cur.execute('DELETE FROM rolling_data WHERE timestamp IS NULL')
    cur.execute("DELETE FROM rolling_data WHERE timestamp < %s", (cutoff_time,))
    conn.commit()

# Log errors in main loop
def write_to_error_log(error: str) -> None:
    print(f'Error: {error}')

# Check if more than the allowed time has passed
def seconds_elapsed(seconds: int, now: datetime, start: datetime) -> bool:
    if now < start + timedelta(seconds=seconds):
        return False
    else:
        return True

# Get readings from SuperDAQ or return None
def get_super_daq_readings(superDaq, instruments, equipment) -> tuple:
    superDaqReadings = None
    x = 0
    while x <= 2:
        try:
            superDaqReadings = superDaq.query_ascii_values('FETC?') # Get Super Daq data
            superDaqReadings = {equipment['reference1']['asset_tag']: superDaqReadings[0], equipment['reference2']['asset_tag']: superDaqReadings[1], equipment['reference3']['asset_tag']: superDaqReadings[2]} # Convert Super Daq readings into dict
            break
        except ValueError: # Error caused by timeout
            pass
        except IndexError:
            superDaqReadings = None
        except AttributeError:
            x += 1
            instruments = identify_instruments()
            try:
                superDaq = setup_super_daq()
            except pyvisa.errors.VisaIOError:
                break
        except pyvisa.errors.VisaIOError: # Catches timeout and tries again
            x += 1
        except Exception as error:
            write_to_error_log(error)
            break
    x = 0
    return superDaqReadings, superDaq, instruments

# Get readings from Rotronic or return None
def get_rotronic_humidity(rotronics: list, equipment: dict) -> dict:
    humidity_readings = {}
    for rotronic in rotronics:
        try:
            rotronic.write('{F00RDD}') # Send request to Rotronic for data
            humidity_return_data = rotronic.read_bytes(105) # Receive Rotronic data
            humidityData = str(humidity_return_data).replace(' ', '').split(';') # Parse Rotronic data
            humidity_readings[equipment['rotronic']['asset_tag']] = {'Humidity': float(humidityData[1]), 'Temperature': float(humidityData[5])} # Format Rotronic data
        except Exception:
            try: # If an error occurs, try to set up the device again
                instruments = identify_instruments()
                rotronic = rm.open_resource(instruments['Rotronic'])
                rotronic.baud_rate = 19200
            except pyvisa.errors.VisaIOError as error:
                write_to_error_log(f'Rotronic not connected: {error}') # If error handling does not work, log it to the csv file
    return humidity_readings

def addReading(newReading: dict, currentReadings: list):
    for currentReading in currentReadings:
        if currentReading['sensorID'] == newReading['sensorID']:
            newReadingTime = datetime.strptime(newReading['messageDate'], '%Y-%m-%d %H:%M:%S')
            currentReadingTime = datetime.strptime(currentReading['messageDate'], '%Y-%m-%d %H:%M:%S')
            heartbeat = (newReadingTime - currentReadingTime).total_seconds()
            newReading['heartbeat'] = heartbeat
            currentReadings.remove(currentReading)
    
    currentReadings.append(newReading)

def get_daq_stability_data(df: pd.DataFrame) -> dict:
    stability_data = {}
    data = df['prt_readings_celsius'].to_list()
    if df.empty:
        for i in range(3):
            stability_data[f'S00011{i+4}'] = {
            'Temperature': None,
            'stability_data': {
            'stable': False,
            'slope': None,
            'average': None,
            'standard_deviation': None,
            'assumed_set_point': None,
            }
        }
    else:
        for reference in data[0]:
            stable = True
            slope = None
            average = None
            standard_deviation = None
            assumed_set_point = None
            readings = []
            for row in data:
                try:
                    readings.append(row[reference])
                except KeyError:
                    continue
            timestamps = [readings.index(entry) * 3 for entry in readings]
            try:
                if len(set(readings)) == 1:
                    slope = 0
                else:
                    slope = linregress(timestamps, readings).slope
                average = sum(readings)/len(readings)
                standard_deviation = statistics.stdev(readings)
                assumed_set_point = (round(average))
            except ValueError:
                pass
            if assumed_set_point == -25:
                parameters = {
                    'slope': 0.0099,
                    'standard_deviation': 0.009,
                    'set_point_tolerance': 0.5,
                }
            elif assumed_set_point == 90:
                parameters = {
                    'slope': 0.0099,
                    'standard_deviation': 0.006,
                    'set_point_tolerance': 0.5,
                }
            elif assumed_set_point == 28:
                parameters = {
                    'slope': 0.0099,
                    'standard_deviation': 0.005,
                    'set_point_tolerance': 0.5,
                }
            else:
                parameters = {
                    'slope': 0.0099,
                    'standard_deviation': 0.005,
                    'set_point_tolerance': 0.5,
                }
            try:
                parameter_variables = {
                    'slope': abs(slope),
                    'standard_deviation': standard_deviation,
                    'set_point_tolerance': abs(average-assumed_set_point),
                }
                for parameter in parameters:
                    if parameter_variables[parameter] > parameters[parameter]:
                        stable = False
                if slope == None:
                    stable = False
            except Exception:
                stable = False
            if slope == 0:
                stable = True
            stability_data[reference] = {
                'Temperature': readings[0],
                'stability_data': {
                'stable': stable,
                'slope': slope,
                'average': average,
                'standard_deviation': standard_deviation,
                'assumed_set_point': assumed_set_point,
                }
            }
    return stability_data

def get_reference_stability_range(range_seconds: int=90, start_time: datetime=None, row: str='rotronic_data') -> pd.DataFrame:
    if start_time == None:
        start_time = datetime.now(timezone.utc) - timedelta(seconds=range_seconds)

    end_time = datetime.now(timezone.utc)

    if row == 'rotronic_data':
        end_time = datetime.now(timezone.utc) - timedelta(seconds=range_seconds)
        start_time = end_time - timedelta(seconds=range_seconds)

    cur.execute(f'SELECT timestamp, {row} FROM rolling_data WHERE timestamp BETWEEN %s AND %s ORDER BY timestamp DESC', (start_time, end_time))
    results = cur.fetchall()
    conn.commit()
    column_names = [desc[0] for desc in cur.description]
    df = pd.DataFrame(results, columns=column_names)
    return df

def get_rotronic_stability_data(reference: str, df: pd.DataFrame, reading: str='Humidity') -> dict:
    readings = []
    data = df['rotronic_data'].to_list()
    for row in data:
        try:
            readings.append(row[reference][reading])
        except KeyError:
            continue
    timestamps = [readings.index(entry) * 3 for entry in readings]
    stable = True
    slope = None
    average = None
    standard_deviation = None
    assumed_set_point = None
    if len(readings) >= 3:
        if len(set(readings)) == 1:
            slope = 0
        else:
            slope = linregress(timestamps, readings).slope
        try:
            average = sum(readings)/len(readings)
            standard_deviation = statistics.stdev(readings)
            if reading == 'Humidity':
                assumed_set_point = round(average, -1)
            elif reading == 'Temperature':
                assumed_set_point = (round(average/5)*5)
        except ValueError as error:
            print('Value Error: ', error)
            pass
        if reading == 'Humidity':
            if assumed_set_point == 50:
                parameters = {
                    'slope': 0.003,
                    'standard_deviation': 0.6,
                    'set_point_tolerance': 2,
                }
            elif assumed_set_point == 80:
                parameters = {
                    'slope': 0.003,
                    'standard_deviation': 0.65,
                    'set_point_tolerance': 3,
                }
            elif assumed_set_point == 20:
                parameters = {
                    'slope': 0.003,
                    'standard_deviation': 0.3,
                    'set_point_tolerance': 2,
                }
            else:
                parameters = {
                    'slope': 0.003,
                    'standard_deviation': 0.15,
                    'set_point_tolerance': 2,
                }
        elif reading == 'Temperature':
            if assumed_set_point == 20:
                parameters = {
                    'slope': 0.005,
                    'standard_deviation': 0.075,
                    'set_point_tolerance': 0.25,
                }
            elif assumed_set_point == -20:
                parameters = {
                    'slope': 0.005,
                    'standard_deviation': 0.065,
                    'set_point_tolerance': 0.25,
                }
            elif assumed_set_point == 60:
                parameters = {
                    'slope': 0.005,
                    'standard_deviation': 0.01,
                    'set_point_tolerance': 0.25,
                }
            else:
                parameters = {
                    'slope': 0.005,
                    'standard_deviation': 0.01,
                    'set_point_tolerance': 0.25,
                }
        try:
            parameter_variables = {
                'slope': abs(slope),
                'standard_deviation': standard_deviation,
                'set_point_tolerance': abs(average-assumed_set_point),
            }
            for parameter in parameters:
                if parameter_variables[parameter] > parameters[parameter]:
                    stable = False
            if slope == None:
                stable = False
        except Exception:
            stable = False
        if slope == 0:
            stable = True
    else:
        stable = False
        slope = None
        average = None
        standard_deviation = None
    stability_data = {
        'stable': stable,
        'slope': slope,
        'average': average,
        'standard_deviation': standard_deviation,
        'assumed_set_point': assumed_set_point,
    }
    return stability_data

# Get internal temperature readings from the baths
def get_bath_temps(baths, status) -> dict:
    bathTemps = {}
    for bath in baths:
        while True:
            try:
                reading = float(baths[bath].query('RT'))
                break
            except ValueError:
                continue
        baths[bath].reading = reading
        bathTemps[bath] = reading

    return bathTemps

# Gather data and add it to the database
def gather_data(instruments, rotronics: list, superDaq, labHumidity: float|None, labTemp: float|None) -> None:
    equipment = getEquipment()[0]
    superDaqReadings = dict()
    monnitSensorReadings = dict()
    now = datetime.now(timezone.utc)
    superDaqReadings, superDaq, instruments = get_super_daq_readings(superDaq, instruments, equipment)

    try:
        humidity_readings = get_rotronic_humidity(rotronics, equipment)
    except pyvisa.errors.VisaIOError:
        write_to_error_log(f'Error getting rotronic data: {error}')
    module_start = datetime.now(timezone.utc)

    newMonnitData = []
    response  = requests.get('https://api.sensorcalibrations.com/api/get-sensor-data', timeout=2)
    if response.ok:
        newMonnitData = response.json()
    
    for reading in newMonnitData:
        addReading(reading, currentSensorReadings)
        if reading['sensorID'] == '257937':
            labHumidity, labTemp = parseReading(reading['dataValue'])

    for reading in currentSensorReadings:
        if reading['dataType'] == 'Percentage|TemperatureData|TemperatureData|MoistureWeight|TemperatureData|TemperatureData':
            humidity, temperature = parseReading(reading['dataValue'])
            monnitSensorReadings[f'{reading["sensorID"]}humidity'] = humidity
            monnitSensorReadings[f'{reading["sensorID"]}temp'] = temperature
        else:
            monnitSensorReadings[f'{reading["sensorID"]}temp'] = float(reading['dataValue'].split('|')[0])

    print(f'iMonnit data time: {datetime.now(timezone.utc) - module_start}')

    # Add stability data to humidity dicts
    module_start = datetime.now(timezone.utc)
    for reference in humidity_readings:
        rotronic_df = get_reference_stability_range(30)
        humidity_stability_data = get_rotronic_stability_data(reference, rotronic_df, 'Humidity')
        temperature_stability_data = get_rotronic_stability_data(reference, rotronic_df, 'Temperature')
        stability_data = {
            'humidity': humidity_stability_data,
            'temperature': temperature_stability_data,
        }
        humidity_readings[reference]['stability_data'] = stability_data
    print(f'Rotronic data time: {datetime.now(timezone.utc) - module_start}')

    module_start = datetime.now(timezone.utc)
    daq_df = get_reference_stability_range(row='prt_readings_celsius')
    superDaqStability = get_daq_stability_data(daq_df)
    print(f'SuperDAQ data time: {datetime.now(timezone.utc) - module_start}')

    readings = {
    'time': now,
    'labHumidity': labHumidity,
    'labTemperature': labTemp,
    'superDaqReadings': superDaqReadings,
    'superDaqStability': superDaqStability,
    'rotronicReadings': humidity_readings,
    'monnitSensorReadings': monnitSensorReadings,
    'currentSensorReadings': currentSensorReadings,
    }

    # Print to console what has been recorded and any errors
    print(f'\n\n--------------------------HUMIDITY----------------------------')
    for reference in readings['rotronicReadings']:
        print(f'--------------------------{reference}----------------------------',
            f'Humidity: {readings["rotronicReadings"][reference]["Humidity"]}',
            f'Temperature: {readings["rotronicReadings"][reference]["Temperature"]}',
            f'Humidity Stability: {readings["rotronicReadings"][reference]["stability_data"]["humidity"]}',
            f'Temperature Stability: {readings["rotronicReadings"][reference]["stability_data"]["temperature"]}',
            sep='\n')

    if readings['superDaqStability']:
        print(f'\n\n--------------------------TEMPERATURE----------------------------')
        for reference in readings['superDaqStability']:
            print(f'--------------------------{reference}----------------------------',
                f'Temperature: {readings["superDaqStability"][reference]["Temperature"]}',
                f'Temperature Stability: {readings["superDaqStability"][reference]["stability_data"]}',
                sep='\n')

    print(f"\n\nTime: {readings['time']}",
        f"Lab Readings: {readings['labHumidity']} @ {readings['labTemperature']}",
        sep='\n')
    
    # Add the data to the database
    module_start = datetime.now(timezone.utc)
    add_rolling_data(readings['time'], labHumidity, labTemp, readings['rotronicReadings'], readings['superDaqReadings'], readings['monnitSensorReadings'], readings['currentSensorReadings'], readings['superDaqStability'])
    cleanup_rolling_data()
    print(f'Database manipulation time: {datetime.now(timezone.utc) - module_start}')

    return labHumidity, labTemp


# ----------------Instrument setup---------------------------

print('Identifying references')
instruments = identify_instruments() # Get references
# Humidity setup
rotronics = []
for rotronic in instruments['Rotronic']:
    inst = instruments['Rotronic'][rotronic]
    try:
        rotronic = rm.open_resource(inst)
        rotronic.baud_rate = 19200
        rotronics.append(rotronic)
    except pyvisa.errors.VisaIOError as error:
        write_to_error_log(f'Started without Rotronic: {error}')

# SuperDaq setup
try:
    superDaq = setup_super_daq()
except pyvisa.errors.VisaIOError as error:
    write_to_error_log(f'Started without SuperDaq: {error}')
    superDaq = None


# --------------Data gathering loop--------------


def main():
    now = datetime.today().date()
    loopStart = datetime.now(timezone.utc)
    time_update = True
    labHumidity = None
    labTemp = None
    
    print('Starting main loop')
    while True:
        if time_update == True:
            data_time = datetime.now(timezone.utc)
            time_update = False
        now = datetime.now(timezone.utc)

        if seconds_elapsed(3, now, loopStart):
            print('Gathering data...')
            loopStart += timedelta(seconds=3)
        try:
            labHumidity, labTemp = gather_data(instruments, rotronics, superDaq, labHumidity, labTemp)
            print(f'--------------Gather data time: {datetime.now(timezone.utc) - data_time}--------------')
            time_update = True
        except Exception as exception:
            write_to_error_log(f'General expection occured: {exception}')
        else:
            continue

if __name__ == '__main__':
    main()
