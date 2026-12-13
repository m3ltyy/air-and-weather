"""City lookup and current weather; no historical backfill or database writes."""
import time
from datetime import datetime, timezone
from functools import lru_cache
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, ValidationError, field_validator

from src.ingest import Contract
from src.weather import Current, Weather, UNITS
from src.sources import SourceUnavailable, get_json
from src.quality import weather_quality


class City(Contract):
    id: int = Field(gt=0)
    name: str
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    country_code: str = Field(pattern=r'^[A-Z]{2}$')
    country: str = ''
    admin1: str = ''
    timezone: str = 'UTC'
    feature_code: str = Field(pattern=r'^PPL')

    @field_validator('timezone')
    @classmethod
    def valid_timezone(cls, value):
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError):
            raise ValueError('Invalid city timezone') from None
        return value


class CityCurrent(Current):
    apparent_temperature: float | None
    weather_code: int | None = Field(ge=0, le=99)
    surface_pressure: float | None = Field(gt=0)
    cloud_cover: float | None = Field(ge=0, le=100)
    is_day: int = Field(ge=0, le=1)


class CityWeather(Weather):
    current: CityCurrent


CITY_UNITS = {**UNITS, 'apparent_temperature': '°C', 'weather_code': 'wmo code',
              'surface_pressure': 'hPa', 'cloud_cover': '%', 'is_day': ''}


@lru_cache(maxsize=128)
def search_cities(query, hour):
    body = get_json('https://geocoding-api.open-meteo.com/v1/search',
                    {'name': query, 'count': 20, 'language': 'en'})
    try:
        return [City.model_validate(row).model_dump() for row in body.get('results', [])
                if row.get('feature_code', '').startswith('PPL')][:10]
    except (ValidationError, AttributeError, TypeError) as exc:
        raise SourceUnavailable('Invalid city response') from exc


@lru_cache(maxsize=128)
def get_city(city_id, hour):
    body = get_json('https://geocoding-api.open-meteo.com/v1/get',
                    {'id': city_id, 'language': 'en'})
    if not body or not body.get('feature_code', '').startswith('PPL'):
        raise LookupError('City not found')
    try:
        return City.model_validate(body).model_dump()
    except ValidationError as exc:
        raise SourceUnavailable('Invalid city response') from exc


@lru_cache(maxsize=128)
def current_weather(latitude, longitude, bucket):
    variables = [key for key in CITY_UNITS if key not in ('time', 'interval')]
    body = get_json('https://api.open-meteo.com/v1/forecast', {
        'latitude': latitude, 'longitude': longitude, 'current': ','.join(variables),
        'timeformat': 'unixtime', 'timezone': 'UTC', 'wind_speed_unit': 'ms',
        'temperature_unit': 'celsius', 'precipitation_unit': 'mm', 'forecast_days': 0,
    })
    try:
        weather = CityWeather.model_validate(body)
        if any(weather.current_units.get(k) != unit for k, unit in CITY_UNITS.items()):
            raise ValueError('Unexpected weather units')
        if weather.current.time > time.time() + 60:
            raise ValueError('Future current weather')
    except (ValidationError, ValueError) as exc:
        raise SourceUnavailable('Invalid current weather response') from exc
    result = weather.model_dump()
    result['quality'] = weather_quality([result['current']], time.time(), 'current')
    return {**result, 'fetched_at': datetime.now(timezone.utc)}


def nearby_air(db, city):
    # Distance is to the city centre, not a claim that a sensor represents the whole city.
    return db.execute("""
        WITH nearby AS (
            SELECT s.id AS sensor_id, l.id AS location_id, l.name AS location_name,
                l.country_code, l.latitude, l.longitude,
                6371 * acos(least(1.0, greatest(-1.0,
                sin(radians(%s))*sin(radians(latitude)) +
                cos(radians(%s))*cos(radians(latitude))*cos(radians(longitude-%s))
            ))) AS distance_km
            FROM core.sensor s JOIN core.location l ON l.id=s.location_id
            WHERE latitude IS NOT NULL AND longitude IS NOT NULL
                AND country_code=%s AND s.parameter_id=2
        )
        SELECT * FROM nearby WHERE distance_km <= 25
        ORDER BY distance_km,sensor_id LIMIT 20
    """, (city['latitude'], city['latitude'], city['longitude'], city['country_code'])).fetchall()


def city_data(db, city_id, hours):
    city = get_city(city_id, int(time.time() // 3600))
    nearby = nearby_air(db, city)
    air = nearby[0] if nearby else None
    weather, weather_error = None, None
    try:
        weather = current_weather(city['latitude'], city['longitude'], int(time.time() // 300))
    except (SourceUnavailable, LookupError):
        weather_error = 'Current weather is temporarily unavailable. Please try again.'
    return {'city': city, 'air': air, 'nearby': nearby, 'points': [],
            'truncated': False, 'weather': weather, 'weather_error': weather_error,
            'server_time': datetime.now(timezone.utc)}
