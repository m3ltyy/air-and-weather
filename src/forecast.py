"""Daily forecasts stay separate from observed weather in the warehouse."""
import time
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache
from zoneinfo import ZoneInfo

from pydantic import Field, ValidationError, model_validator

from src.cities import SourceUnavailable, get_city, get_json
from src.ingest import Contract
from src.quality import weather_quality

DAILY_UNITS = {'time': 'iso8601', 'weather_code': 'wmo code',
               'temperature_2m_max': '°C', 'temperature_2m_min': '°C',
               'precipitation_probability_max': '%', 'precipitation_sum': 'mm',
               'wind_speed_10m_max': 'm/s', 'sunrise': 'iso8601', 'sunset': 'iso8601',
               'uv_index_max': '', 'daylight_duration': 's'}

HOURLY_UNITS = {'time': 'unixtime', 'temperature_2m': '°C', 'weather_code': 'wmo code',
                'precipitation_probability': '%', 'is_day': ''}


class ForecastHour(Contract):
    time: int = Field(ge=0, le=253402300799, strict=True)
    temperature_2m: float | None
    weather_code: int | None = Field(ge=0, le=99)
    precipitation_probability: float | None = Field(ge=0, le=100)
    is_day: int | None = Field(ge=0, le=1)


def normalize_outlook(body):
    try:
        if any(body['hourly_units'].get(k) != v for k, v in HOURLY_UNITS.items()):
            raise ValueError('Unexpected hourly units')
        hourly = body['hourly']
        if any(not isinstance(hourly[k], list) or len(hourly[k]) != 24 for k in HOURLY_UNITS):
            raise ValueError('Expected 24 aligned forecast hours')
        hours = [ForecastHour.model_validate({k: hourly[k][i] for k in HOURLY_UNITS}).model_dump()
                 for i in range(24)]
        if hours[0]['time'] % 3600 or any(row['time'] != hours[0]['time'] + i * 3600 for i, row in enumerate(hours)):
            raise ValueError('Forecast hours are not consecutive')
        return hours
    except (KeyError, TypeError, AttributeError, ValidationError, ValueError) as exc:
        raise SourceUnavailable('Invalid hourly forecast') from exc


@lru_cache(maxsize=128)
def outlook(city_id, bucket):
    city = get_city(city_id, int(time.time() // 3600))
    body = get_json('https://api.open-meteo.com/v1/forecast', {
        'latitude': city['latitude'], 'longitude': city['longitude'],
        'hourly': ','.join(k for k in HOURLY_UNITS if k != 'time'),
        'forecast_hours': 24, 'timezone': 'UTC', 'timeformat': 'unixtime',
        'temperature_unit': 'celsius',
    })
    hours = normalize_outlook(body)
    return {'hours': hours, 'quality': weather_quality(hours, time.time(), 'hourly'), 'timezone': city['timezone'],
            'city_id': city_id, 'fetched_at': datetime.now(timezone.utc)}


class ForecastDay(Contract):
    time: str
    weather_code: int | None = Field(ge=0, le=99)
    temperature_2m_max: float | None
    temperature_2m_min: float | None
    precipitation_probability_max: float | None = Field(ge=0, le=100)
    precipitation_sum: float | None = Field(ge=0)
    wind_speed_10m_max: float | None = Field(ge=0)
    sunrise: datetime | None
    sunset: datetime | None
    uv_index_max: float | None = Field(ge=0)
    daylight_duration: float | None = Field(ge=0, le=86400)

    @model_validator(mode='after')
    def check_day(self):
        date.fromisoformat(self.time)
        if (self.temperature_2m_min is not None and self.temperature_2m_max is not None
                and self.temperature_2m_min > self.temperature_2m_max):
            raise ValueError('Daily low exceeds high')
        return self


def normalize_forecast(body):
    try:
        if any(body['daily_units'].get(k) != v for k, v in DAILY_UNITS.items()):
            raise ValueError('Unexpected daily units')
        daily = body['daily']
        if any(not isinstance(daily[k], list) or len(daily[k]) != 10 for k in DAILY_UNITS):
            raise ValueError('Expected ten aligned days')
        days = [ForecastDay.model_validate({k: daily[k][i] for k in DAILY_UNITS}).model_dump()
                for i in range(10)]
        first = date.fromisoformat(days[0]['time'])
        if any(day['time'] != (first + timedelta(days=i)).isoformat() for i, day in enumerate(days)):
            raise ValueError('Forecast dates are not consecutive')
        return days
    except (KeyError, TypeError, AttributeError, ValidationError, ValueError) as exc:
        raise SourceUnavailable('Invalid daily forecast') from exc


@lru_cache(maxsize=128)
def forecast(city_id, bucket):
    city = get_city(city_id, int(time.time() // 3600))
    body = get_json('https://api.open-meteo.com/v1/forecast', {
        'latitude': city['latitude'], 'longitude': city['longitude'],
        'daily': ','.join(k for k in DAILY_UNITS if k != 'time'),
        'forecast_days': 10, 'timezone': city['timezone'], 'wind_speed_unit': 'ms',
        'temperature_unit': 'celsius', 'precipitation_unit': 'mm',
    })
    days = normalize_forecast(body)
    quality = weather_quality(days, time.time(), 'daily')
    if days[0]['time'] != datetime.now(ZoneInfo(city['timezone'])).date().isoformat():
        quality['warnings'].append('Forecast does not start on the current local date')
        quality['status'] = 'warning'
    return {'days': days, 'quality': quality, 'timezone': city['timezone'],
            'fetched_at': datetime.now(timezone.utc), 'city_id': city_id}
