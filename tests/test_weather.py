from copy import deepcopy
from datetime import timedelta

import httpx
import pytest

from src.ingest import Country, load_run, reject, save_location
from src.reconcile import reconcile_location
from src.weather import UNITS, add_point, save_weather
from tests.test_ingest import LOCATION, START, db, reading, setup


def payload():
    return {'latitude': 0.1, 'longitude': 0.2, 'utc_offset_seconds': 0,
            'current_units': UNITS.copy(), 'current': {
                'time': int(START.timestamp()), 'interval': 900,
                'temperature_2m': -3.0, 'relative_humidity_2m': 70,
                'precipitation': 0, 'wind_speed_10m': 2, 'wind_direction_10m': 180}}


def weather_snapshot(db):
    return [db.execute(f'SELECT * FROM {table} ORDER BY location_id,measured_at').fetchall()
            for table in ('stg.weather_current', 'core.weather_current')]


def test_weather_replay_correction_and_no_forecast_storage(db):
    load = setup(db)
    add_point(db, LOCATION['id'])
    body = payload()
    body['hourly'] = {'time': ['2020-01-01'], 'temperature_2m': [50]}
    assert save_weather(db, load, LOCATION['id'], body, START, START) == 'accepted'
    before = weather_snapshot(db)
    raw_count = db.execute('SELECT count(*) FROM landing.record').fetchone()
    save_weather(db, load, LOCATION['id'], body, START, START + timedelta(minutes=10))
    assert weather_snapshot(db) == before
    assert db.execute('SELECT count(*) FROM landing.record').fetchone() == raw_count
    assert not db.execute("SELECT EXISTS (SELECT 1 FROM landing.record WHERE source='open-meteo/current' AND payload->'response' ? 'hourly')").fetchone()[0]
    body['current']['temperature_2m'] = -2
    save_weather(db, load, LOCATION['id'], body, START, START)
    assert db.execute('SELECT temperature_c FROM core.weather_current WHERE location_id=%s', (LOCATION['id'],)).fetchone()[0] == -2
    assert weather_snapshot(db)[0] == weather_snapshot(db)[1]


@pytest.mark.parametrize('case,expected', [('old','before_start'),('future','rejected'),('units','rejected'),('humidity','rejected'),('nan','rejected')])
def test_weather_boundary_cases(db, case, expected):
    load = setup(db)
    add_point(db, LOCATION['id'])
    body = payload()
    if case == 'old':
        body['current']['time'] -= 1
    elif case == 'future':
        body['current']['time'] += 1
    elif case == 'units':
        body['current_units']['wind_speed_10m'] = 'km/h'
    elif case == 'humidity':
        body['current']['relative_humidity_2m'] = 101
    elif case == 'nan':
        body['current']['temperature_2m'] = float('nan')
    before = weather_snapshot(db)
    assert save_weather(db, load, LOCATION['id'], body, START, START) == expected
    assert weather_snapshot(db) == before


def test_non_iso_territories_are_distinct(db):
    load = setup(db)
    for identifier in (999999997, 999999998):
        body = deepcopy(LOCATION)
        body['id'] = identifier
        body['sensors'] = []
        body['country'] = {'id': identifier, 'code': '-99', 'name': 'Synthetic territory'}
        save_location(db, load, body, START)
    assert db.execute("SELECT count(*) FROM core.country WHERE code IN ('openaq:999999997','openaq:999999998')").fetchone()[0] == 2
    with pytest.raises(ValueError):
        Country(code='-99', name='Missing ID')


def test_reconcile_404_preserves_reject_and_does_not_create_station(db, monkeypatch):
    monkeypatch.setattr('src.reconcile.time.sleep', lambda _: None)
    load = setup(db)
    body = reading()
    body['locationsId'] = 999999998
    reject(db, load, body, 'unknown_or_mismatched_sensor')
    with httpx.Client(base_url='https://example.test/', transport=httpx.MockTransport(lambda _: httpx.Response(404))) as client:
        assert reconcile_location(db, client, 999999998, load, START) == 'source_location_404'
    assert db.execute("SELECT check_result,resolved_at FROM stg.reject WHERE payload->>'locationsId'='999999998'").fetchone() == ('source_location_404', None)
    assert db.execute('SELECT count(*) FROM core.location WHERE id=999999998').fetchone()[0] == 0


def test_load_failure_logged_and_lock_released(db):
    with pytest.raises(RuntimeError):
        with load_run(db) as (load, _, counts):
            counts['accepted'] = 1
            raise RuntimeError('Synthetic transport error')
    assert db.execute('SELECT status FROM ops.load WHERE id=%s', (load,)).fetchone()[0] == 'failed'
    assert not db.execute('SELECT pg_advisory_unlock(140163)').fetchone()[0]
