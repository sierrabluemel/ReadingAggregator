from scipy.stats import linregress
from datetime import timedelta
from datetime import datetime
from config import config
import pandas as pd
import statistics
import psycopg2
import requests
import pyvisa
import json
import pytz


'''
This script utilizes pyvisa and datetime to automate the collecting
and the uploading of lab data
'''

# -------------------Global Variables-----------------------
with open('/home/colton/Documents/coding/SensorCalibrations/ReadingAggregator/credentials.json', 'r') as file: # iMonnit API credentials
    jsonFile = json.loads(file.read())
    headers = jsonFile['headers']
    params = jsonFile['params']
scanTime = 3 # minimum seconds between scans (Limited by Fluke Super DAQ scan speed of approx 1 second per channel active)
rm = pyvisa.ResourceManager() # Resource manager to communicate with USB devices
url = 'https://www.imonnit.com/json/' #iMonnit base url
rotronic_serial_numbers= {
    '0020657785': 'S000113',
    '0020657711': 'S000119',
}
labReadings = None
monnitSensorReadings = {}
currentSensorReadings = []
params = config()
conn = psycopg2.connect(**params)
cur = conn.cursor()


# -------------------Global Functions-----------------------

# Find the pyvisa identifiers for each connected instrument
def identify_instruments() -> dict:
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
                        resources['Rotronic'][rotronic_serial_numbers[humidity_data[16]]] = instrument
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
def parse_readings(reading: str) -> list:
    if reading == None:
        return [None, 'unknown']
    parsedReading = [reading, 'unknown']
    if '%' in reading: # Assumes reading is humidity
        parsedReading[0] = float(reading.split('%')[0].strip())
        parsedReading[1] = 'humidity'
    elif '°' in reading: # Assumes reading is temperature
        parsedReading[1] = 'temperature'
        if 'C' in reading or 'c' in reading:
            parsedReading[0] = float(reading.split('°')[0].strip())
        elif 'F' in reading or 'f' in reading:
            parsedReading[0] = round((float(reading.split('°')[0].strip())-32)*5/9, 2) # Converts to celsius

    # Return reading in the form of [float, type(humidity or temperature)]
    return parsedReading


# Add values to database
def add_rolling_data(timestamp: datetime, lab_humidity: float, lab_temperature: float, rotronic_data: dict, prt_readings_celsius: dict, devices_under_test_readings: dict, monnitSensorReadings: dict, super_daq_stability: dict) -> None:
    query = 'INSERT INTO rolling_data (timestamp, lab_humidity, lab_temperature, rotronic_data, prt_readings_celsius, devices_under_test, monnit_sensor_data, super_daq_data) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)'
    cur.execute(query, (timestamp, lab_humidity, lab_temperature, json.dumps(rotronic_data), json.dumps(prt_readings_celsius), json.dumps(devices_under_test_readings), json.dumps(monnitSensorReadings), json.dumps(super_daq_stability)))
    conn.commit()

# Remove old data from the rolling database
def cleanup_rolling_data(hours: int=24) -> None:
    cutoff_time = datetime.now() - timedelta(hours=hours)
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
def get_super_daq_readings(superDaq, instruments) -> tuple:
    superDaqReadings = None
    x = 0
    while x < 2:
        try:
            superDaqReadings = superDaq.query_ascii_values('FETC?') # Get Super Daq data
            superDaqReadings = {'S000114': superDaqReadings[0], 'S000115': superDaqReadings[1], 'S000128': superDaqReadings[2]} # Convert Super Daq readings into dict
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
def get_rotronic_humidity(rotronics: list) -> dict:
    humidity_readings = {}
    for rotronic in rotronics:
        try:
            rotronic.write('{F00RDD}') # Send request to Rotronic for data
            humidity_return_data = rotronic.read_bytes(105) # Receive Rotronic data
            humidityData = str(humidity_return_data).replace(' ', '').split(';') # Parse Rotronic data
            humidity_readings[rotronic_serial_numbers[humidityData[16]]] = {'Humidity': float(humidityData[1]), 'Temperature': float(humidityData[5])} # Format Rotronic data
        except (pyvisa.errors.VisaIOError, AttributeError):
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

def get_reference_stability_range(range_seconds: int=30, start_time: datetime=None, row: str='rotronic_data') -> pd.DataFrame:
    if start_time == None:
        start_time = datetime.now() - timedelta(seconds=60)

    start_time = start_time + timedelta(hours=7)
    cur.execute(f'SELECT timestamp, {row} FROM rolling_data WHERE timestamp BETWEEN %s AND %s ORDER BY timestamp DESC', (start_time, start_time + timedelta(seconds=range_seconds),))
    results = cur.fetchall()
    conn.commit()
    column_names = [desc[0] for desc in cur.description]
    df = pd.DataFrame(results, columns=column_names)
    return df

def get_rotronic_stability_data(df: pd.DataFrame, reading: str='Humidity', reference: str='S000113') -> dict:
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

# Send HTTP request to iMonnit API and parse results to add to database
def get_monnit_data(sensorData: dict) -> tuple:
    labHumidity = None
    labTemp = None
    labReadings = None
    for sensor in sensorData: # Cycle through response
        if type(sensor) != str:
            if sensor['SensorID'] == 257937:
                labReadings = sensor['CurrentReading'] # Get lab reading
            elif sensor['Status'] != 0:
                monnitSensorReadings[sensor['SensorID']] = -999999 # If the sensor is not on, make the value something unrealistic
            else:
                reading = parse_readings(sensor['CurrentReading'])
                if reading[1] == 'humidity': # If it is a humidity reading, we add temperature and humidity as separate items
                    reading[1] = parse_readings(sensor['CurrentReading'].split(' @ ')[1])[0]
                    monnitSensorReadings[f"{sensor['SensorID']}temp"] = float(reading[1])
                    monnitSensorReadings[f"{sensor['SensorID']}humidity"] = float(reading[0])
                elif reading[1] == 'temperature': # If the reading is temperature, only one is added
                    monnitSensorReadings[f"{sensor['SensorID']}temp"] = float(reading[0])
            
    try:
        if labReadings:
            labHumidity = labReadings.split(' @ ')[0]
            labTemp = labReadings.split(' @ ')[1]
    except (IndexError, AttributeError):
        pass
    return monnitSensorReadings, labHumidity, labTemp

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
def gather_data(instruments, rotronics: list, superDaq) -> None:
    superDaqReadings = dict()
    humidity_readings = {
        'Humidity': None,
        'Temperature': None,
    }
    monnitSensorReadings = dict()
    baseTime = datetime.now()
    timezone = pytz.timezone('US/Mountain')
    now = timezone.fromutc(baseTime)
    superDaqReadings, superDaq, instruments = get_super_daq_readings(superDaq, instruments)
    try:
        humidity_readings = get_rotronic_humidity(rotronics)
    except pyvisa.errors.VisaIOError:
        write_to_error_log(f'Error getting rotronic data: {error}')
    module_start = datetime.now()
    try:
        monnitSensorData = requests.get(f'{url}SensorListFull', headers=headers, timeout=10) # Get Monnit sensor Data
        print(f'Request time: {datetime.now() - module_start}')
        monnitSensorData = monnitSensorData.json()['Result']
    except Exception as error:
        write_to_error_log(error)
        monnitSensorData = []
        labHumidity = None
        labTemp = None
        pass

    newMonnitData = requests.get('https://api.sensorcalibrations.com/api/get-sensor-data').json()
    
    for reading in newMonnitData:
        addReading(reading, currentSensorReadings)
        if reading['sensorID'] == 257937:
            labHumidity, labTemp = reading['dataValue'].split('|')
            print(f'----------------------------Lab humidity: {labHumidity} | Lab Temperature: {labTemp}----------------------------')
    
    print(currentSensorReadings)

    monnitSensorReadings, labHumidity, labTemp = get_monnit_data(monnitSensorData)
    print(f'iMonnit data time: {datetime.now() - module_start}')

    # Add stability data to humidity dicts
    module_start = datetime.now()
    for reference in humidity_readings:
        rotronic_df = get_reference_stability_range()
        humidity_stability_data = get_rotronic_stability_data(rotronic_df, 'Humidity', reference)
        temperature_stability_data = get_rotronic_stability_data(rotronic_df, 'Temperature', reference)
        stability_data = {
            'humidity': humidity_stability_data,
            'temperature': temperature_stability_data,
        }
        humidity_readings[reference]['stability_data'] = stability_data
    print(f'Rotronic data time: {datetime.now() - module_start}')

    module_start = datetime.now()
    daq_df = get_reference_stability_range(row='prt_readings_celsius')
    superDaqStability = get_daq_stability_data(daq_df)
    print(f'SuperDAQ data time: {datetime.now() - module_start}')

    readings = {
    'time': now + timedelta(hours=7),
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
        f'Sensors on network: {len(readings["monnitSensorReadings"])}',
        sep='\n')
    
    # Add the data to the database
    module_start = datetime.now()
    add_rolling_data(readings['time'], parse_readings(readings['labHumidity'])[0], parse_readings(readings['labTemperature'])[0], readings['rotronicReadings'], readings['superDaqReadings'], readings['monnitSensorReadings'], readings['currentSensorReadings'], readings['superDaqStability'])
    cleanup_rolling_data()
    print(f'Database manipulation time: {datetime.now() - module_start}')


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
    loopStart = datetime.now()
    time_update = True
    
    print('Starting main loop')
    while True:
        if time_update == True:
            data_time = datetime.now()
            time_update = False
        now = datetime.now()

        if seconds_elapsed(3, now, loopStart):
            print('Gathering data...')
            loopStart += timedelta(seconds=3)
            try:
                gather_data(instruments, rotronics, superDaq)
                print(f'--------------Gather data time: {datetime.now() - data_time}--------------')
                time_update = True
            except Exception as exception:
                write_to_error_log(f'General expection occured: {exception}')
        else:
            continue

if __name__ == '__main__':
    main()