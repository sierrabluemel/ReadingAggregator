from datetime import datetime, timezone, timedelta
from pprint import pprint
from scipy.stats import linregress
import serial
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
current_sensor_readings = []
instruments = {}
rotronics = []

time.sleep(10)
params = config()
conn = psycopg2.connect(**params)
cur = conn.cursor()


# -------------------Global Functions-----------------------
# Find the pyvisa identifiers for each connected instrument
def identify_instruments():
    global instruments
    equipment = getEquipment()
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
                        print(f'Rotronic serial number: {serial_number}')
                        resources['Rotronic'][equipment['rotronic']['asset_tag']] = instrument
                    except pyvisa.errors.VisaIOError:
                        pass
        except pyvisa.errors.VisaIOError:
            continue
    print('Resources: ', resources)  
    instruments = resources

# Creates instrument and starts scan
def setup_super_daq():
    global instruments
    if instruments['SuperDaq'] == None:
        identify_instruments()
        return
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

def setup_rotronics():
    global rotronics
    for rotronic in instruments['Rotronic']:
        inst = instruments['Rotronic'][rotronic]
        try:
            rotronic = rm.open_resource(inst)
            rotronic.baud_rate = 19200
            rotronics.append(rotronic)
        except pyvisa.errors.VisaIOError as error:
            write_to_error_log(f'Started without Rotronic: {error}')

# Parse readings to get float output
def parseReading(reading: str) -> list:
    reading = reading.split('|')
    humidity = float(reading[0])
    temperature = float(reading[1])

    return humidity, temperature

def getEquipment() -> tuple[dict, dict]:
    equipmentList = None
    while equipmentList == None:
        response = requests.get('https://api.sensorcalibrations.com/api/get-equipment')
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
    
    return equipment


# Add values to database
def add_rolling_data(timestamp: datetime, lab_humidity: float, lab_temperature: float, rotronic_data: dict, prt_readings_celsius: dict, devices_under_test_readings: dict, monnitSensorReadings: dict, super_daq_stability: dict, reference_data: dict) -> None:
    query = """
            INSERT INTO rolling_data 
            (timestamp, lab_humidity, lab_temperature, rotronic_data, prt_readings_celsius, devices_under_test, monnit_sensor_data, super_daq_data, reference_data) 
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            """
    cur.execute(query, (timestamp, lab_humidity, lab_temperature, json.dumps(rotronic_data), json.dumps(prt_readings_celsius), json.dumps(devices_under_test_readings), json.dumps(monnitSensorReadings), json.dumps(super_daq_stability), json.dumps(reference_data)))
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
def get_super_daq_readings(superDaq, equipment) -> tuple:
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
        except AttributeError as error:
            x += 1
            write_to_error_log(f'Error getting SuperDAQ readings: {error}')
            identify_instruments()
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
    return superDaqReadings, superDaq

# Get readings from Rotronic or return None
def get_rotronic_humidity(equipment: dict) -> dict:
    global instruments
    global rotronics
    rotronic_readings = {}
    for rotronic in rotronics:
        try:
            rotronic.write('{F00RDD}') # Send request to Rotronic for data
            humidity_return_data = rotronic.read_bytes(105) # Receive Rotronic data
            humidityData = str(humidity_return_data).replace(' ', '').split(';') # Parse Rotronic data
            rotronic_readings[equipment['rotronic']['asset_tag']] = {
                    'humidity': float(humidityData[1]), 
                    'Humidity': float(humidityData[1]), 
                    'temperature': float(humidityData[5]), 
                    'Temperature': float(humidityData[5])
                } # Format Rotronic data
        except serial.serialutil.SerialException as error:
            write_to_error_log(f'Error with I/O of rotronic: {error}')
            identify_instruments()
            setup_rotronics()
        except Exception as error:
            try: # If an error occurs, try to set up the device again
                write_to_error_log(f'Error getting rotronic readings: {error}')
                identify_instruments()
                setup_rotronics()
            except pyvisa.errors.VisaIOError as error:
                write_to_error_log(f'Rotronic not connected: {error}') # If error handling does not work, log it to the csv file
    return rotronic_readings

def addReading(readingToAdd: dict, currentReadings: list):
    for currentReading in currentReadings:
        if currentReading['sensorID'] == readingToAdd['sensorID']:
            readingToAddTime = datetime.strptime(readingToAdd['messageDate'], '%Y-%m-%d %H:%M:%S')
            currentReadingTime = datetime.strptime(currentReading['messageDate'], '%Y-%m-%d %H:%M:%S')
            heartbeat = (readingToAddTime - currentReadingTime).total_seconds()
            readingToAdd['heartbeat'] = heartbeat
            currentReadings.remove(currentReading)
    
    currentReadings.append(readingToAdd)

def get_daq_stability_data(df: pd.DataFrame) -> dict:
    stability_data = {}
    data = df['prt_readings_celsius'].to_list()
    if len(data) == 0 or data[0] == None:
        for i in range(3):
            stability_data['S00000'] = {
            'temperature': None,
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
                if row != None:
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
                'temperature': readings[0],
                'Temperature': readings[0],
                'stability_data': {
                    'temperature': {
                        'stable': stable,
                        'slope': slope,
                        'average': average,
                        'standard_deviation': standard_deviation,
                        'assumed_set_point': assumed_set_point,
                    }, # Deprecated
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
            if reading == 'humidity':
                assumed_set_point = round(average, -1)
            elif reading == 'temperature':
                assumed_set_point = (round(average/5)*5)
        except ValueError as error:
            print('Value Error: ', error)
            pass
        if reading == 'humidity':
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
        elif reading == 'temperature':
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
def gather_data(superDaq, lab_humidity: float|None, lab_temperature: float|None) -> None:
    equipment = getEquipment()
    monnit_sensor_readings = dict()
    now = datetime.now(timezone.utc)
    super_daq_readings, superDaq = get_super_daq_readings(superDaq, equipment)

    try:
        rotronic_readings = get_rotronic_humidity(equipment)
    except pyvisa.errors.VisaIOError as error:
        write_to_error_log(f'Error getting rotronic data: {error}')
    module_start = datetime.now(timezone.utc)

    newMonnitData = []
    response  = requests.get('https://api.sensorcalibrations.com/api/get-sensor-data')
    if response.ok:
        newMonnitData = response.json()
    
    for reading in newMonnitData:
        addReading(reading, current_sensor_readings)
        if reading['sensorID'] == '257937':
            lab_humidity, lab_temperature = parseReading(reading['dataValue'])

    for reading in current_sensor_readings:
        if str(reading['dataType']).startswith('Percentage|TemperatureData|TemperatureData|MoistureWeight|TemperatureData|TemperatureData'):
            humidity, temperature = parseReading(reading['dataValue'])
            monnit_sensor_readings[f"{reading['sensorID']}"] = {
                'temperature': temperature,
                'humidity': humidity
            }
            monnit_sensor_readings[f'{reading["sensorID"]}humidity'] = humidity

        else:
            temperature = float(reading['dataValue'].split('|')[0])
            monnit_sensor_readings[f"{reading['sensorID']}"] = {
                'temperature': temperature
            }

        monnit_sensor_readings[f'{reading["sensorID"]}temp'] = temperature

    print(f'iMonnit data time: {datetime.now(timezone.utc) - module_start}')

    # Add stability data to humidity dicts
    module_start = datetime.now(timezone.utc)
    for reference in rotronic_readings:
        rotronic_df = get_reference_stability_range(30)
        humidity_stability_data = get_rotronic_stability_data(reference, rotronic_df, 'humidity')
        temperature_stability_data = get_rotronic_stability_data(reference, rotronic_df, 'temperature')
        stability_data = {
            'humidity': humidity_stability_data,
            'Humidity': humidity_stability_data,
            'temperature': temperature_stability_data,
            'Temperature': temperature_stability_data,
        }
        rotronic_readings[reference]['stability_data'] = stability_data
    print(f'Rotronic data time: {datetime.now(timezone.utc) - module_start}')

    module_start = datetime.now(timezone.utc)
    daq_df = get_reference_stability_range(row='prt_readings_celsius')
    super_daq_stability = get_daq_stability_data(daq_df)
    reference_data = rotronic_readings | super_daq_stability
    print(f'SuperDAQ data time: {datetime.now(timezone.utc) - module_start}')

    # Print to console what has been recorded and any errors
    for reference in reference_data:
        print(f'--------------------------{reference} DATA----------------------------')
        pprint(reference_data[reference])

    print(f"\n\nTime: {now}",
        f"Lab Readings: {lab_humidity} @ {lab_temperature}",
        sep='\n')
    
    # Add the data to the database
    module_start = datetime.now(timezone.utc)
    add_rolling_data(now, lab_humidity, lab_temperature, rotronic_readings, super_daq_readings, monnit_sensor_readings, current_sensor_readings, super_daq_stability, reference_data)
    cleanup_rolling_data()
    print(f'Database manipulation time: {datetime.now(timezone.utc) - module_start}')

    return lab_humidity, lab_temperature



# --------------Data gathering loop--------------


def main():
    # ----------------Instrument setup---------------------------
    global rotronics
    print('Identifying references')
    identify_instruments() # Get references
    setup_rotronics()

    # SuperDaq setup
    try:
        superDaq = setup_super_daq()
    except pyvisa.errors.VisaIOError as error:
        write_to_error_log(f'Started without SuperDaq: {error}')

    now = datetime.today().date()
    loopStart = datetime.now(timezone.utc)
    time_update = True
    lab_humidity = None
    lab_temperature = None
    
    print('Starting main loop')
    while True:
        if time_update == True:
            data_time = datetime.now(timezone.utc)
            time_update = False
        now = datetime.now(timezone.utc)

        if seconds_elapsed(3, now, loopStart):
            print('Gathering data...')
            loopStart += timedelta(seconds=3)
            lab_humidity, lab_temperature = gather_data(superDaq, lab_humidity, lab_temperature)
            print(f'--------------Gather data time: {datetime.now(timezone.utc) - data_time}--------------')
            time_update = True
        else:
            continue

if __name__ == '__main__':
    main()
