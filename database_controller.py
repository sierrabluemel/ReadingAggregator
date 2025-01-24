from datetime import datetime, timezone, timedelta
import pandas as pd
from config import config
import psycopg2

class DatabaseController:
    def __init__(self) -> psycopg2:
        params = config()
        conn: psycopg2.extensions.connection = psycopg2.connect(**params)
        cur: psycopg2.extensions.cursor = conn.cursor()
        self.connection = conn
        self.cursor = cur

    def add_data(self, timestamp: datetime, lab_humidity: float, lab_temperature: float, rotronic_data: dict, super_daq_readings: dict, super_daq_stability: dict, sensor_readings: dict) -> None:
        query = """INSERT INTO rolling_data
                    (timestamp, lab_humidity, lab_temperature, rotronic_data, )"""

    def cleanup_data(self, hour_range: int=24) -> None:
        cutoff_time = datetime.now(timezone.utc) - timedelta(hours=hour_range)
        self.cursor.execute('DELETE FROM rolling_data WHERE timestamp IS NULL')
        self.cursor.execute("DELETE FROM rolling_data WHERE timestamp < %s", (cutoff_time,))
        self.connection.commit()

    def get_reference_reading_range(self, seconds: int=30, start_time: datetime=None) -> pd.DataFrame:
        if start_time == None:
            start_time = datetime.now(timezone.utc) - timedelta(seconds=60)

        end_time = start_time + timedelta(seconds=seconds)
        query = """SELECT timestamp, rotronic_data, prt_readings_celsius FROM rolling_data
                    WHERE timestamp BETWEEN %s AND %s ORDER BY timestamp DESC"""
        
        self.cursor.execute(query, (start_time, end_time))
        readings = self.cursor.fetchall()
        self.connection.commit()
        column_names = [desc[0] for desc in self.cursor.description]
        df = pd.DataFrame(readings, columns=column_names)

        return df