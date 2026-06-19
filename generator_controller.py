from generators import Chamber, get_baths
from sensorcalibrations.ReadingAggregator.database_controller import DatabaseController

if __name__ == '__main__':
    db = DatabaseController()
    baths = get_baths(db)
    print(f'Baths: {baths}')