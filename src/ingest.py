import hashlib
import json
import os
import sys
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

import httpx
import psycopg
from psycopg.types.json import Jsonb
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, ValidationError, model_validator


class Contract(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)


class Entity(Contract):
    id: int = Field(gt=0, strict=True)
    name: str


class Parameter(Entity):
    units: str


class Sensor(Entity):
    parameter: Parameter


class Country(Contract):
    id: int | None = Field(default=None, gt=0, strict=True)
    code: str = Field(pattern=r'^(?:[A-Z]{2}|-99)$')
    name: str

    @model_validator(mode='after')
    def special_territory(self):
        if self.code == '-99' and self.id is None:
            raise ValueError('Non-ISO territory requires source ID')
        return self

    @property
    def key(self):
        return f'openaq:{self.id}' if self.code == '-99' else self.code


class Coordinates(Contract):
    latitude: float | None = Field(ge=-90, le=90)
    longitude: float | None = Field(ge=-180, le=180)


class Location(Contract):
    id: int = Field(gt=0, strict=True)
    name: str | None
    country: Country
    coordinates: Coordinates
    sensors: list[Sensor]


class Timestamp(Contract):
    utc: AwareDatetime


class Latest(Contract):
    sensorsId: int = Field(gt=0, strict=True)
    locationsId: int = Field(gt=0, strict=True)
    datetime: Timestamp
    value: float


def digest(payload):
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def migrate(db):
    with db.transaction():
        db.execute('SELECT pg_advisory_xact_lock(140162)')
        db.execute('CREATE SCHEMA IF NOT EXISTS ops')
        db.execute('CREATE TABLE IF NOT EXISTS ops.migration (name text PRIMARY KEY, hash text NOT NULL)')
        for path in sorted(Path('sql/migrations').glob('*.sql')):
            content = path.read_text()
            checksum = hashlib.sha256(content.encode()).hexdigest()
            applied = db.execute('SELECT hash FROM ops.migration WHERE name=%s', (path.name,)).fetchone()
            if applied:
                if applied[0] != checksum:
                    raise RuntimeError('Applied migration changed')
                continue
            db.execute(content)
            db.execute('INSERT INTO ops.migration VALUES (%s,%s)', (path.name, checksum))


def raw(db, load_id, source, payload, fetched):
    db.execute('INSERT INTO landing.record VALUES (%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING',
               (digest(payload), load_id, source, fetched, Jsonb(payload)))


def reject(db, load_id, payload, reason):
    try:
        json.dumps(payload, allow_nan=False)
    except ValueError:
        # Preserve invalid JSON numbers as evidence without sending NaN to PostgreSQL JSONB.
        payload = {'invalid_json_text': json.dumps(payload, ensure_ascii=False)}
    db.execute('INSERT INTO stg.reject(hash,load_id,reason,payload) VALUES (%s,%s,%s,%s) ON CONFLICT DO NOTHING',
               (digest(payload), load_id, reason, Jsonb(payload)))


def save_location(db, load_id, payload, fetched):
    loc = Location.model_validate(payload)
    raw(db, load_id, 'openaq/location', payload, fetched)
    db.execute('INSERT INTO core.country(code,name,source_code) VALUES (%s,%s,%s) ON CONFLICT(code) DO UPDATE SET name=excluded.name,source_code=excluded.source_code',
               (loc.country.key, loc.country.name, loc.country.code))
    db.execute('INSERT INTO core.location VALUES (%s,%s,%s,%s,%s) ON CONFLICT(id) DO UPDATE SET country_code=excluded.country_code,name=excluded.name,latitude=excluded.latitude,longitude=excluded.longitude',
               (loc.id, loc.country.key, loc.name, loc.coordinates.latitude, loc.coordinates.longitude))
    for sensor in loc.sensors:
        p = sensor.parameter
        db.execute('INSERT INTO core.parameter VALUES (%s,%s,%s) ON CONFLICT(id) DO UPDATE SET name=excluded.name,unit=excluded.unit', (p.id, p.name, p.units))
        db.execute('INSERT INTO core.sensor VALUES (%s,%s,%s) ON CONFLICT(id) DO UPDATE SET location_id=excluded.location_id,parameter_id=excluded.parameter_id', (sensor.id, loc.id, p.id))


def save_latest(db, load_id, payload, started, fetched):
    row = Latest.model_validate(payload)
    stamp = row.datetime.utc
    if stamp < started:
        return 'before_start'
    if stamp > fetched:
        reject(db, load_id, payload, 'future_timestamp')
        return 'rejected'
    sensor = db.execute('SELECT s.location_id,p.id,p.unit FROM core.sensor s JOIN core.parameter p ON p.id=s.parameter_id WHERE s.id=%s', (row.sensorsId,)).fetchone()
    if not sensor or sensor[0] != row.locationsId or sensor[1] != 2:
        reject(db, load_id, payload, 'unknown_or_mismatched_sensor')
        return 'rejected'
    if sensor[2] not in ('µg/m³', 'μg/m³', 'ug/m3'):
        reject(db, load_id, payload, 'unsupported_unit')
        return 'rejected'
    raw(db, load_id, 'openaq/latest/pm25', payload, fetched)
    db.execute('INSERT INTO stg.observation VALUES (%s,%s,%s,%s,%s) ON CONFLICT(sensor_id,measured_at) DO UPDATE SET value=excluded.value WHERE stg.observation.value IS DISTINCT FROM excluded.value',
               (row.sensorsId, stamp, row.value, sensor[2], fetched))
    db.execute('INSERT INTO core.observation VALUES (%s,%s,%s,%s,%s) ON CONFLICT(sensor_id,measured_at) DO UPDATE SET value=excluded.value,dq_flag=excluded.dq_flag WHERE core.observation.value IS DISTINCT FROM excluded.value',
               (row.sensorsId, stamp, row.value, fetched, 'negative' if row.value < 0 else None))
    return 'accepted'


def pages(client, path, params):
    for page in range(1, 1001):
        time.sleep(2)
        response = client.get(path, params={**params, 'limit': 1000, 'page': page})
        # shortcut: stop on HTTP errors; add quota-aware retries before unattended scheduling.
        response.raise_for_status()
        body = response.json()
        if not isinstance(body.get('results'), list):
            raise ValueError('API response has no results array')
        yield body['results']
        if len(body['results']) < 1000:
            return
    raise RuntimeError('Pagination safety limit reached')


@contextmanager
def load_run(db):
    if not db.execute('SELECT pg_try_advisory_lock(140163)').fetchone()[0]:
        raise RuntimeError('Another load is running')
    load_id = None
    counts = {}
    try:
        db.execute('INSERT INTO ops.collection DEFAULT VALUES ON CONFLICT DO NOTHING')
        started = db.execute('SELECT started_at FROM ops.collection').fetchone()[0]
        load_id = db.execute("INSERT INTO ops.load(status) VALUES ('running') RETURNING id").fetchone()[0]
        yield load_id, started, counts
        db.execute("UPDATE ops.load SET status='complete',finished_at=now(),counts=%s WHERE id=%s", (Jsonb(counts), load_id))
    except Exception:
        if load_id is not None:
            db.execute("UPDATE ops.load SET status='failed',finished_at=now(),counts=%s WHERE id=%s", (Jsonb(counts), load_id))
        raise
    finally:
        db.execute('SELECT pg_advisory_unlock(140163)')


def run(db, kind):
    with load_run(db) as (load_id, started, counts):
        with httpx.Client(base_url='https://api.openaq.org/v3/', headers={'X-API-Key': os.environ['OPENAQ_API_KEY']}, timeout=60, follow_redirects=False) as client:
            path = 'locations' if kind == 'catalog' else 'parameters/2/latest'
            params = {'order_by': 'id', 'sort_order': 'asc'} if kind == 'catalog' else {'datetime_min': started.isoformat()}
            for batch in pages(client, path, params):
                fetched = datetime.now(timezone.utc)
                page_counts = {}
                with db.transaction():
                    for payload in batch:
                        try:
                            if kind == 'catalog':
                                save_location(db, load_id, payload, fetched)
                                outcome = 'locations'
                            else:
                                outcome = save_latest(db, load_id, payload, started, fetched)
                        except ValidationError:
                            reject(db, load_id, payload, 'schema_contract')
                            outcome = 'rejected'
                        page_counts[outcome] = page_counts.get(outcome, 0) + 1
                for outcome, count in page_counts.items():
                    counts[outcome] = counts.get(outcome, 0) + count
                print(json.dumps({'load': load_id, 'counts': counts}), flush=True)
    return counts


def main():
    command = sys.argv[1] if len(sys.argv) > 1 else 'status'
    if command not in ('migrate', 'catalog', 'latest', 'status'):
        raise ValueError('Expected migrate, catalog, latest or status')
    with psycopg.connect(autocommit=True) as db:
        migrate(db)
        if command in ('catalog', 'latest'):
            print(json.dumps(run(db, command)))
        elif command == 'status':
            for table in ('core.location', 'core.sensor', 'core.observation', 'stg.reject'):
                print(table, db.execute(f'SELECT count(*) FROM {table}').fetchone()[0])
            print('collection_started_at', db.execute('SELECT started_at FROM ops.collection').fetchone())


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        print(f'Failed: {type(exc).__name__}; inspect ops.load and connection settings.', file=sys.stderr)
        sys.exit(1)
