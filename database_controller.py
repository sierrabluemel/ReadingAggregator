from datetime import datetime, timezone, timedelta
import pandas as pd
import psycopg2.extras
from config import config
import psycopg2
from psycopg2.extras import execute_values

class DatabaseController:
    def __init__(self) -> psycopg2:
        params = config()
        conn: psycopg2.extensions.connection = psycopg2.connect(**params)
        cur: psycopg2.extensions.cursor = conn.cursor()
        self.connection = conn
        self.counter = 0

        params['database'] = 'brant_monnit_prod'
        conn: psycopg2.extensions.connection = psycopg2.connect(**params)
        cur = conn.cursor()
        self.main_connection = conn
        self.main_cursor = cur

    def get_stability_thresholds(self) -> pd.DataFrame:
        dict_cursor = self.main_connection.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
        dict_cursor.execute("""SELECT * FROM api_stability_thresholds""", ())
        thresholds = dict_cursor.fetchall()

        return thresholds

    def get_equipment(self) -> dict:
        dict_cursor = self.main_connection.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
        dict_cursor.execute("""SELECT * FROM api_equipment
                                 ORDER BY equipment_id""", ())
        equipment_list = dict_cursor.fetchall()
        
        equipment = dict()
        for row in equipment_list:
            if row['asset_tag'] == 'S000101':
                equipment['bath1'] = row
            elif row['asset_tag'] == 'S000102':
                equipment['bath2'] = row
            elif row['asset_tag'] == 'S000103':
                equipment['bath3'] = row
            elif row['asset_tag'] == 'S000138':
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
            elif row['description'] == 'Rotronic HygroClip2 Humidity and Temperature Reference' and row['asset_tag'] == row['reference_tag']:
                equipment['rotronic_backup'] = row
            elif row['reference_tag'] == row['asset_tag']:
                equipment['super_daq'] = row
        
        return equipment

    def add_data(self, reference_readings: list) -> None:
        parsed_readings = []
        for reading in reference_readings:
            if not reading['value']:
                continue
            values = [
                reading['timestamp'], 
                reading['asset_tag'], 
                reading['type'], 
                reading['value'], 
                reading['stable'], 
                reading['slope'],
                reading['average'],
                reading['standard_deviation'], 
                reading['assumed_set_point']
                ]
            parsed_readings.append(tuple(values)) 

            
        query = """INSERT INTO reference_readings
                    (timestamp, asset_tag, type, value, stable, slope, average, standard_deviation, assumed_set_point)
                    VALUES %s"""
        try:
            cursor: psycopg2.extensions.cursor = self.connection.cursor()
            execute_values(cursor, query, parsed_readings)
            cursor.connection.commit()

            if self.counter >= 20:
                self.cleanup_data()
                self.counter = 0

            self.counter += 1
        except Exception as e:
            print('Error occured: ', e)
            cursor.connection.rollback()
            raise


    def cleanup_data(self, hour_range: int=168) -> None:
        cursor: psycopg2.extensions.cursor = self.connection.cursor()
        cutoff_time = datetime.now(timezone.utc) - timedelta(hours=hour_range)
        cursor.execute("DELETE FROM reference_readings WHERE timestamp < %s;", (cutoff_time,))
        cursor.execute("DELETE FROM sensor_readings WHERE timestamp < %s;", (cutoff_time,)) # Uncomment if sensor_readings table gets too large
        self.connection.commit()

    def get_reference_reading_range(self, seconds: int=90, start_time: datetime=None) -> pd.DataFrame:
        if start_time == None:
            start_time = datetime.now(timezone.utc) - timedelta(seconds=seconds)

        end_time = start_time + timedelta(seconds=seconds)
        query = """SELECT * FROM reference_readings
                    WHERE timestamp BETWEEN %s AND %s 
                    ORDER BY timestamp ASC"""
        cursor: psycopg2.extensions.cursor = self.connection.cursor()
        cursor.execute(query, (start_time, end_time))
        readings = cursor.fetchall()
        column_names = [desc[0] for desc in cursor.description]
        df = pd.DataFrame(readings, columns=column_names)

        return df
    
    def get_generator_commands(self) -> list[str]:
        dict_cursor = self.connection.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
        
        dict_cursor.execute("SELECT * FROM generator_commands")
        commands = dict_cursor.fetchall()

        return commands

    def remove_command(self, command_id: int|str) -> None:
        cursor: psycopg2.extensions.cursor = self.connection.cursor()
        cursor.execute('DELETE FROM generator_commands WHERE id=%s', (str(command_id),))
        self.connection.commit()

    def update_generator_status(self, asset_tag: str, temperature_on: bool, temperature_set_point: float, temperature_reading: float, humidity_on: bool = False, humidity_set_point: float = None, humidity_reading: float = None):
        cursor: psycopg2.extensions.cursor = self.connection.cursor()
        cursor.execute("""UPDATE generator_status 
                        SET temperature_on = %s, 
                            temperature_set_point=%s, 
                            temperature_reading=%s, 
                            humidity_on=%s,
                            humidity_set_point=%s, 
                            humidity_reading=%s 
                       WHERE asset_tag = %s""", 
                       (temperature_on, 
                        temperature_set_point or None, 
                        temperature_reading or None, 
                        humidity_on,
                        humidity_set_point or None,
                        humidity_reading or None,
                        asset_tag))
        self.connection.commit()