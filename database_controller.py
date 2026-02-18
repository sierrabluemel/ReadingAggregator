from datetime import datetime, timezone, timedelta
import pandas as pd
from config import config
import psycopg2
from psycopg2.extras import execute_values

class DatabaseController:
    def __init__(self) -> psycopg2:
        params = config()
        conn: psycopg2.extensions.connection = psycopg2.connect(**params)
        cur: psycopg2.extensions.cursor = conn.cursor()
        self.connection = conn
        self.cursor = cur

    def get_calibration_procedures(self) -> dict:
        params = config()
        params['database'] = 'brant_monnit_prod'
        conn: psycopg2.extensions.connection = psycopg2.connect(**params)
        cur = conn.cursor()

        cur.execute('SELECT * FROM api_calibration_procedure', ())
        self.connection.commit()
        calibration_procedures = self.cursor.fetchall()
        column_names = [desc[0] for desc in self.cursor.description]
        df = pd.DataFrame(calibration_procedures, columns=column_names)

        return df

    def add_data(self, reference_readings: list) -> None:
        parsed_readings = []
        for reading in reference_readings:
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
        execute_values(self.cursor, query, parsed_readings)
        
        self.cleanup_data()


    def cleanup_data(self, hour_range: int=24) -> None:
        cutoff_time = datetime.now(timezone.utc) - timedelta(hours=hour_range)
        self.cursor.execute("DELETE FROM reference_readings WHERE timestamp < %s", (cutoff_time,))
        # self.cursor.execute("DELETE FROM sensor_readings WHERE timestamp < %s", (cutoff_time,)) # Uncomment if sensor_readings table gets too large
        self.connection.commit()

    def get_reference_reading_range(self, seconds: int=90, start_time: datetime=None) -> pd.DataFrame:
        if start_time == None:
            start_time = datetime.now(timezone.utc) - timedelta(seconds=seconds)

        end_time = start_time + timedelta(seconds=seconds)
        query = """SELECT * FROM reference_readings
                    WHERE timestamp BETWEEN %s AND %s 
                    ORDER BY timestamp ASC"""
        
        self.cursor.execute(query, (start_time, end_time))
        readings = self.cursor.fetchall()
        self.connection.commit()
        column_names = [desc[0] for desc in self.cursor.description]
        df = pd.DataFrame(readings, columns=column_names)

        return df