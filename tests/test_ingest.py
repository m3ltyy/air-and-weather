from datetime import datetime, timedelta, timezone

import httpx
import psycopg
import pytest
from pydantic import ValidationError

from src.ingest import Latest, migrate, pages, save_latest, save_location

START = datetime(2030, 1, 1, tzinfo=timezone.utc)
LOCATION = {
    'id': 999999999, 'name': 'Synthetic test station',
    'country': {'code': 'ZZ', 'name': 'Synthetic'},
    'coordinates': {'latitude': 0, 'longitude': 0},
    'sensors': [{'id': 999999999, 'name': 'Synthetic PM2.5',
                 'parameter': {'id': 2, 'name': 'pm25', 'units': 'µg/m³'}}],
}


def reading(value=12.5, stamp=START):
    return {'sensorsId': 999999999, 'locationsId': 999999999,
            'datetime': {'utc': stamp.isoformat()}, 'value': value}


@pytest.fixture
def db():
    with psycopg.connect(autocommit=True) as conn:
        migrate(conn)
        with conn.transaction(force_rollback=True):
            yield conn


def setup(db):
    load = db.execute("INSERT INTO ops.load(status) VALUES ('running') RETURNING id").fetchone()[0]
    save_location(db, load, LOCATION, START)
    return load


def snapshot(db):
    return [db.execute(f"SELECT count(*),md5(coalesce(string_agg(row_to_json(t)::text,',' ORDER BY sensor_id,measured_at),'')) FROM {table} t").fetchone()
            for table in ('stg.observation', 'core.observation')]


def test_replay_is_identical_and_correction_updates_value(db):
    load = setup(db)
    assert save_latest(db, load, reading(), START, START) == 'accepted'
    before = snapshot(db)
    raw_before = db.execute('SELECT count(*) FROM landing.record').fetchone()
    save_latest(db, load, reading(), START, START + timedelta(hours=1))
    assert snapshot(db) == before
    assert db.execute('SELECT count(*) FROM landing.record').fetchone() == raw_before
    save_latest(db, load, reading(-1), START, START)
    assert db.execute('SELECT value,dq_flag FROM core.observation WHERE sensor_id=999999999').fetchone() == (-1, 'negative')


def test_cutoff_future_and_unknown_sensor(db):
    load = setup(db)
    before = snapshot(db)
    assert save_latest(db, load, reading(stamp=START-timedelta(seconds=1)), START, START) == 'before_start'
    assert save_latest(db, load, reading(stamp=START+timedelta(hours=1)), START, START) == 'rejected'
    payload = reading()
    payload['sensorsId'] = 999999998
    assert save_latest(db, load, payload, START, START) == 'rejected'
    assert snapshot(db) == before


def test_failed_chunk_rolls_back(db):
    load = setup(db)
    before = snapshot(db)
    with pytest.raises(RuntimeError):
        with db.transaction():
            save_latest(db, load, reading(), START, START)
            raise RuntimeError('synthetic interrupted chunk')
    assert snapshot(db) == before


@pytest.mark.parametrize('value', [float('nan'), float('inf'), 'not a number'])
def test_invalid_values_rejected(value):
    with pytest.raises(ValidationError):
        Latest.model_validate(reading(value))


def test_naive_timestamp_rejected():
    with pytest.raises(ValidationError):
        Latest.model_validate(reading(stamp=datetime(2030, 1, 1)))


def test_rate_limit_stops_without_retry(monkeypatch):
    monkeypatch.setattr('src.ingest.time.sleep', lambda _: None)
    calls = []
    def respond(request):
        calls.append(request)
        return httpx.Response(429)
    with httpx.Client(base_url='https://example.test/', transport=httpx.MockTransport(respond)) as client:
        with pytest.raises(httpx.HTTPStatusError):
            list(pages(client, 'latest', {}))
    assert len(calls) == 1
