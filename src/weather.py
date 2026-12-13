import json
import sys
import time
from datetime import datetime, timezone

import httpx
import psycopg
from pydantic import Field, ValidationError

from src.ingest import Contract, load_run, migrate, raw, reject

UNITS = {'time': 'unixtime', 'interval': 'seconds', 'temperature_2m': '°C',
         'relative_humidity_2m': '%', 'precipitation': 'mm',
         'wind_speed_10m': 'm/s', 'wind_direction_10m': '°'}
VARIABLES = tuple(k for k in UNITS if k not in ('time', 'interval'))


class Current(Contract):
    time: int = Field(ge=0, le=253402300799, strict=True)
    interval: int = Field(gt=0, strict=True)
    temperature_2m: float | None
    relative_humidity_2m: float | None = Field(ge=0, le=100)
    precipitation: float | None = Field(ge=0)
    wind_speed_10m: float | None = Field(ge=0)
    wind_direction_10m: float | None = Field(ge=0, le=360)


class Weather(Contract):
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    utc_offset_seconds: int = Field(ge=0, le=0, strict=True)
    current: Current
    current_units: dict[str, str]


def add_point(db, location_id):
    row = db.execute('SELECT latitude,longitude FROM core.location WHERE id=%s', (location_id,)).fetchone()
    if not row or None in row:
        raise ValueError('Location needs known coordinates')
    existing = db.execute('SELECT latitude,longitude FROM core.weather_point WHERE location_id=%s', (location_id,)).fetchone()
    if existing and existing != row:
        raise ValueError('Weather point coordinates changed; review mapping first')
    db.execute('INSERT INTO core.weather_point VALUES (%s,%s,%s) ON CONFLICT DO NOTHING', (location_id, *row))


def save_weather(db, load_id, location_id, body, started, fetched):
    clean = {k: body.get(k) for k in ('latitude', 'longitude', 'utc_offset_seconds', 'current', 'current_units')}
    payload = {'location_id': location_id, 'response': clean}
    try:
        weather = Weather.model_validate(clean)
    except ValidationError:
        reject(db, load_id, payload, 'weather_contract')
        return 'rejected'
    if any(weather.current_units.get(key) != unit for key, unit in UNITS.items()):
        reject(db, load_id, payload, 'weather_units')
        return 'rejected'
    stamp = datetime.fromtimestamp(weather.current.time, timezone.utc)
    if stamp < started:
        return 'before_start'
    if stamp > fetched:
        reject(db, load_id, payload, 'weather_future_timestamp')
        return 'rejected'
    values = [getattr(weather.current, name) for name in VARIABLES]
    raw(db, load_id, 'open-meteo/current', payload, fetched)
    columns = ('location_id,measured_at,fetched_at,interval_seconds,temperature_c,'
               'relative_humidity_pct,precipitation_mm,wind_speed_ms,wind_direction_deg,'
               'model_latitude,model_longitude')
    updated = columns.split(',')[3:]
    for table in ('stg.weather_current', 'core.weather_current'):
        assignments = ','.join(f'{col}=excluded.{col}' for col in updated)
        old = ','.join(f'{table}.{col}' for col in updated)
        new = ','.join(f'excluded.{col}' for col in updated)
        db.execute(f'INSERT INTO {table} ({columns}) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) '
                   f'ON CONFLICT(location_id,measured_at) DO UPDATE SET {assignments} '
                   f'WHERE ROW({old}) IS DISTINCT FROM ROW({new})',
                   (location_id, stamp, fetched, weather.current.interval, *values,
                    weather.latitude, weather.longitude))
    return 'accepted'


def run_weather(db):
    points = db.execute('SELECT location_id,latitude,longitude FROM core.weather_point ORDER BY location_id').fetchall()
    if not points:
        raise ValueError('Add a weather point first')
    with load_run(db) as (load_id, started, counts):
        with httpx.Client(base_url='https://api.open-meteo.com/v1/', timeout=30) as client:
            for location_id, lat, lon in points:
                time.sleep(2)
                response = client.get('forecast', params={
                    'latitude': lat, 'longitude': lon, 'current': ','.join(VARIABLES),
                    'timeformat': 'unixtime', 'timezone': 'UTC', 'wind_speed_unit': 'ms',
                    'temperature_unit': 'celsius', 'precipitation_unit': 'mm', 'forecast_days': 0,
                })
                response.raise_for_status()
                body = response.json()
                if not isinstance(body, dict):
                    raise ValueError('Expected weather object')
                with db.transaction():
                    outcome = save_weather(db, load_id, location_id, body, started, datetime.now(timezone.utc))
                counts[outcome] = counts.get(outcome, 0) + 1
    return counts


def main():
    with psycopg.connect(autocommit=True) as db:
        migrate(db)
        if len(sys.argv) > 2 and sys.argv[1] == 'add':
            with db.transaction():
                for value in sys.argv[2:]:
                    add_point(db, int(value))
            print('Weather points added')
        elif sys.argv[1:] == ['load']:
            print(json.dumps(run_weather(db)))
        else:
            raise ValueError('Usage: python -m src.weather add LOCATION_ID... | load')


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        print(f'Weather failed: {type(exc).__name__}', file=sys.stderr)
        sys.exit(1)
