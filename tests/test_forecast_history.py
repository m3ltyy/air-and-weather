from copy import deepcopy
from datetime import datetime, timedelta, timezone

import pytest

from src import air_history, forecast
from src.cities import SourceUnavailable
from src.dashboard import api

START = datetime(2026, 12, 9, tzinfo=timezone.utc)
END = START + timedelta(hours=24)


def hour(offset=0, value=10, coverage=100, flagged=False):
    return {'value': value, 'parameter': {'id': 2, 'units': 'µg/m³'},
            'flagInfo': {'hasFlags': flagged}, 'coverage': {'percentCoverage': coverage},
            'period': {'datetimeFrom': {'utc': (START+timedelta(hours=offset)).isoformat()},
                       'datetimeTo': {'utc': (START+timedelta(hours=offset+1)).isoformat()}}}


def daily():
    days = [(START+timedelta(days=i)).date().isoformat() for i in range(10)]
    values = dict(weather_code=3, temperature_2m_max=5, temperature_2m_min=-2,
                  precipitation_probability_max=20, precipitation_sum=1,
                  wind_speed_10m_max=3, uv_index_max=2, daylight_duration=32400)
    return {'daily_units': forecast.DAILY_UNITS.copy(), 'daily': {
        'time': days, 'sunrise': [d+'T07:00' for d in days],
        'sunset': [d+'T16:00' for d in days], **{k: [v]*10 for k, v in values.items()}}}


def test_hour_window_flags_and_order():
    rows = [hour(23, 0), hour(-1), hour(24), hour(0, -1), hour(1, flagged=True),
            hour(2, coverage=50), hour(3, value=None)]
    points = air_history.normalize_hours({'results': rows}, START, END)
    assert [p['dq_flag'] for p in points] == ['negative','source flag','partial coverage','missing value',None]
    assert points[-1]['value'] == 0
    assert points[-1]['measured_at'] == END


@pytest.mark.parametrize('case', ['duplicate','units','nan','misaligned'])
def test_invalid_hourly_contract(case):
    row = hour()
    if case == 'units': row['parameter']['units'] = 'ppm'
    if case == 'nan': row['value'] = float('nan')
    if case == 'misaligned': row['period']['datetimeTo']['utc'] = (START+timedelta(minutes=90)).isoformat()
    with pytest.raises(SourceUnavailable):
        air_history.normalize_hours({'results':[row,row] if case=='duplicate' else [row]}, START, END)


def test_hourly_summary_uses_valid_hours_and_caches(monkeypatch):
    air_history.hourly_air.cache_clear()
    calls = []
    def get(url, **kwargs):
        calls.append(url)
        assert kwargs['headers']['X-API-Key'] == 'test-key'
        assert kwargs['params']['datetime_from'] == START.isoformat()
        assert kwargs['params']['datetime_to'] == END.isoformat()
        return {'results':[hour(0,10),hour(1,30),hour(2,100,coverage=50)]}
    monkeypatch.setenv('OPENAQ_API_KEY','test-key')
    monkeypatch.setattr(air_history,'get_json',get)
    bucket = int((END+timedelta(minutes=30)).timestamp()//600)
    result = air_history.hourly_air(123,bucket)
    assert result['summary'] == dict(available_hours=2,expected_hours=24,mean=20,min=10,max=30)
    assert air_history.hourly_air(123,bucket) is result
    assert len(calls) == 1
    air_history.hourly_air.cache_clear()


@pytest.mark.parametrize('case', ['units','length','dates','range','inverted','nonfinite'])
def test_invalid_forecast(case):
    body = daily()
    if case == 'units': body['daily_units']['wind_speed_10m_max'] = 'km/h'
    if case == 'length': body['daily']['sunrise'].pop()
    if case == 'dates': body['daily']['time'][1] = body['daily']['time'][0]
    if case == 'range': body['daily']['precipitation_probability_max'][0] = 101
    if case == 'inverted': body['daily']['temperature_2m_min'][0] = 100
    if case == 'nonfinite': body['daily']['uv_index_max'][0] = float('nan')
    with pytest.raises(SourceUnavailable): forecast.normalize_forecast(body)


def test_forecast_preserves_local_sun_times_and_nulls(monkeypatch):
    forecast.forecast.cache_clear()
    body = daily()
    body['daily']['sunrise'][1] = None
    body['daily']['sunset'][1] = None
    body['daily']['uv_index_max'][1] = None
    body['daily']['daylight_duration'][1] = 0
    monkeypatch.setattr(forecast,'get_city',lambda *args: dict(latitude=43,longitude=76,timezone='Asia/Almaty'))
    def response(url,params):
        assert params['forecast_days'] == 10
        assert params['timezone'] == 'Asia/Almaty'
        assert not {'past_days','start_date','apikey'} & params.keys()
        return deepcopy(body)
    monkeypatch.setattr(forecast,'get_json',response)
    result = forecast.forecast(123,0)
    assert len(result['days']) == 10
    assert result['days'][0]['sunrise'].hour == 7
    assert result['days'][0]['sunrise'].tzinfo is None
    assert result['days'][1]['uv_index_max'] is None
    forecast.forecast.cache_clear()


@pytest.mark.parametrize('path,query', [('/api/forecast','id=-1'),('/api/forecast','id=1&id=2'),
    ('/api/air24','sensor=0'),('/api/air24','sensor=1&key=bad')])
def test_endpoint_validation(path,query):
    with pytest.raises(ValueError): api(None,path,query)


def outlook_body():
    return {'hourly_units': forecast.HOURLY_UNITS.copy(), 'hourly': {
        'time': [int(START.timestamp())+i*3600 for i in range(24)],
        'temperature_2m': [-2]*24, 'weather_code': [71]*24,
        'precipitation_probability': [50]*24, 'is_day': [1]*24}}


@pytest.mark.parametrize('case',['units','length','duplicate','nan','probability'])
def test_outlook_rejects_invalid_values(case):
    body=outlook_body()
    if case=='units': body['hourly_units']['time']='iso8601'
    if case=='length': body['hourly']['temperature_2m'].pop()
    if case=='duplicate': body['hourly']['time'][1]=body['hourly']['time'][0]
    if case=='nan': body['hourly']['temperature_2m'][0]=float('nan')
    if case=='probability': body['hourly']['precipitation_probability'][0]=101
    with pytest.raises(SourceUnavailable): forecast.normalize_outlook(body)


def test_outlook_utc_forecast_request_and_null(monkeypatch):
    forecast.outlook.cache_clear()
    body=outlook_body(); body['hourly']['temperature_2m'][4]=None
    monkeypatch.setattr(forecast,'get_city',lambda *args: dict(latitude=43,longitude=76,timezone='Asia/Almaty'))
    def response(url,params):
        assert params['forecast_hours']==24
        assert params['timezone']=='UTC' and params['timeformat']=='unixtime'
        assert 'past_hours' not in params
        return body
    monkeypatch.setattr(forecast,'get_json',response)
    result=forecast.outlook(123,0)
    assert len(result['hours'])==24 and result['hours'][4]['temperature_2m'] is None
    assert result['timezone']=='Asia/Almaty'
    forecast.outlook.cache_clear()
