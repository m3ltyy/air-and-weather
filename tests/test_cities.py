from datetime import datetime, timezone, timedelta
from copy import deepcopy

import pytest
from psycopg.rows import dict_row

from src import cities
from src.dashboard import api
from src.ingest import save_latest, save_location
from tests.test_ingest import LOCATION, db, reading, setup

CITY = {'id': 123, 'name': 'Test city', 'latitude': 0, 'longitude': 0,
        'country_code': 'ZZ', 'country': 'Test country', 'feature_code': 'PPL'}


def test_geocoding_filters_admin_areas_and_preserves_identity(monkeypatch):
    cities.search_cities.cache_clear()
    other = {**CITY, 'id':124, 'country_code':'YY', 'country':'Another country'}
    monkeypatch.setattr(cities, 'get_json', lambda *args: {'results':[CITY,other,{**CITY,'feature_code':'ADM1'}]})
    result = cities.search_cities('Test city', 0)
    assert [c['id'] for c in result] == [123,124]
    assert result[0]['country'] != result[1]['country']
    cities.search_cities.cache_clear()


@pytest.mark.parametrize('query',['q=a','q=','q='+('x'*101),'q=Almaty&q=Astana','q=Almaty&bad=1'])
def test_search_query_validation(query):
    with pytest.raises(ValueError):
        api(None, '/api/cities', query)


def test_nearby_uses_catalog_radius_country_without_observation_dependency(db):
    load = setup(db)
    now = datetime.now(timezone.utc)
    start = now-timedelta(days=5)
    # Historical readings must not influence the catalogue-only selection.
    save_latest(db,load,reading(10,now-timedelta(days=3)),start,now)
    for offset,lat,code,value in [(1,.01,'ZZ',20),(2,.02,'YY',25),(3,1,'ZZ',30),(4,.001,'ZZ',-1)]:
        loc=deepcopy(LOCATION);loc['id']+=offset;loc['sensors'][0]['id']+=offset
        loc['coordinates']['latitude']=lat;loc['country']['code']=code
        save_location(db,load,loc,now)
        payload=reading(value,now-timedelta(minutes=10));payload['sensorsId']+=offset;payload['locationsId']+=offset
        save_latest(db,load,payload,start,now)
    db.row_factory=dict_row
    rows=cities.nearby_air(db,CITY)
    assert rows[0]['sensor_id']==LOCATION['id']
    assert 'measured_at' not in rows[0]
    assert {r['sensor_id'] for r in rows}=={LOCATION['id'],LOCATION['id']+1,LOCATION['id']+4}
    assert 1 < rows[-1]['distance_km'] < 1.2
    assert cities.nearby_air(db,{**CITY,'latitude':80}) == []


def test_weather_failure_keeps_air_and_city(db,monkeypatch):
    db.row_factory=dict_row
    monkeypatch.setattr(cities,'get_city',lambda *args:CITY)
    def unavailable(*args): raise cities.SourceUnavailable()
    monkeypatch.setattr(cities,'current_weather',unavailable)
    result=cities.city_data(db,123,24)
    assert result['city']==CITY
    assert result['weather'] is None
    assert 'unavailable' in result['weather_error']


@pytest.mark.parametrize('case', ['valid', 'wrong_units', 'future', 'invalid_humidity'])
def test_current_weather_contract_and_no_backfill(monkeypatch, case):
    from tests.test_weather import payload
    cities.current_weather.cache_clear()
    body = payload()
    body['current']['time'] = int(datetime.now(timezone.utc).timestamp())
    body['current'].update(apparent_temperature=-4, weather_code=71,
                           surface_pressure=950, cloud_cover=100, is_day=1)
    body['current_units'] = cities.CITY_UNITS.copy()
    if case == 'wrong_units': body['current_units']['wind_speed_10m'] = 'km/h'
    if case == 'future': body['current']['time'] += 7200
    if case == 'invalid_humidity': body['current']['relative_humidity_2m'] = 101
    def response(url, params):
        assert params['forecast_days'] == 0
        assert not {'hourly','daily','past_days','start_date'} & params.keys()
        assert 'apikey' not in params
        return body
    monkeypatch.setattr(cities,'get_json',response)
    if case == 'valid':
        assert cities.current_weather(0,0,0)['current']['weather_code'] == 71
    else:
        with pytest.raises(cities.SourceUnavailable): cities.current_weather(0,0,0)
    cities.current_weather.cache_clear()
