from main import *
from datetime import datetime


# parse_readings tests
def test_parse_readings_none():
    assert parse_readings(None) == [None, 'unknown']

def test_parse_readings_correct_humidity_celsius():
    assert parse_readings('40%RH @ 23.1°C') == [40, 'humidity']

def test_parse_readings_correct_humidity_fahrenheit():
    assert parse_readings('40%RH @ 23.1°F') == [40, 'humidity']

def test_parse_readings_correct_temp_celsius():
    assert parse_readings('23.1°C') == [23.1, 'temperature']

def test_parse_readings_correct_temp_fahrenheit():
    assert parse_readings('42.3°F') == [5.72, 'temperature']

# seconds_elapsed tests
def test_seconds_elapsed_before():
    assert seconds_elapsed(3, datetime.now(), datetime.now()) == False

def test_seconds_elapsed_after():
    assert seconds_elapsed(3, datetime.now(), datetime.now() - timedelta(seconds=4)) == True

# Clear errorLog.csv
with open('errorLog.csv', 'w') as file:
    file.write('')
