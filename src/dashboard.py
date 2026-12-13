"""Local, read-only dashboard. Run with python -m src.dashboard."""
import json
import logging
import time
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import psycopg
from psycopg.rows import dict_row
from src.cities import SourceUnavailable, city_data, search_cities
from src.forecast import forecast, outlook
from src.air_history import hourly_air

STATIC = Path(__file__).with_name('web')
FILES = {'/': ('index.html', 'text/html'), '/app.js': ('app.js', 'text/javascript'),
         '/style.css': ('style.css', 'text/css')}


def positive_id(value):
    if not value.isascii() or not value.isdecimal() or not 0 < int(value) < 2**63:
        raise ValueError('Invalid ID')
    return int(value)


def overview(db):
    counts = db.execute("""
        SELECT (SELECT count(*) FROM core.location) AS catalog_stations,
               (SELECT count(*) FROM core.country) AS catalog_countries,
               (SELECT count(*) FROM core.observation) AS observations,
               (SELECT started_at FROM ops.collection) AS collection_start,
               (SELECT max(fetched_at) FROM core.observation) AS last_air_fetch,
               now() AS server_time
    """).fetchone()
    countries = db.execute("""
        SELECT c.code,c.name,count(DISTINCT a.location_id) AS stations,
               count(*) FILTER (WHERE a.measured_at >= now()-interval '48 hours'
                                AND a.dq_flag IS NULL) AS fresh_sensors
        FROM mart.latest_air a JOIN core.country c ON c.code=a.country_code
        GROUP BY c.code,c.name ORDER BY c.name
    """).fetchall()
    return {'counts': counts, 'countries': countries}


def stations(db, country):
    return db.execute("""
        SELECT l.id,l.name,max(a.measured_at) AS measured_at,
               EXISTS(SELECT 1 FROM core.weather_point w WHERE w.location_id=l.id) AS weather_enabled
        FROM core.location l JOIN mart.latest_air a ON a.location_id=l.id
        WHERE l.country_code=%s GROUP BY l.id ORDER BY weather_enabled DESC,l.name NULLS LAST,l.id
    """, (country,)).fetchall()


def station(db, location_id, hours, sensor_id=None):
    location = db.execute("""SELECT l.*,c.name AS country_name,
        EXISTS(SELECT 1 FROM core.weather_point w WHERE w.location_id=l.id) AS weather_enabled
        FROM core.location l JOIN core.country c ON c.code=l.country_code WHERE l.id=%s""",
        (location_id,)).fetchone()
    if location is None:
        raise LookupError('Station not found')
    sensors = db.execute('SELECT * FROM mart.latest_air WHERE location_id=%s ORDER BY sensor_id',
                         (location_id,)).fetchall()
    if sensor_id is None and sensors:
        sensor_id = sensors[0]['sensor_id']
    if sensor_id is not None and sensor_id not in {s['sensor_id'] for s in sensors}:
        raise ValueError('Sensor does not belong to this station')
    points = db.execute("""SELECT measured_at,value,dq_flag FROM core.observation
        WHERE sensor_id=%s AND (%s=0 OR measured_at >= now() - %s * interval '1 hour')
        ORDER BY measured_at DESC LIMIT 2001""", (sensor_id, hours, hours)).fetchall()
    weather = db.execute('SELECT * FROM mart.latest_weather WHERE location_id=%s',
                         (location_id,)).fetchone()
    return {'location': location, 'sensors': sensors, 'sensor_id': sensor_id,
            'points': list(reversed(points[:2000])), 'truncated': len(points) > 2000,
            'weather': weather, 'server_time': db.execute('SELECT now() AS t').fetchone()['t']}


def api(db, path, query):
    args = parse_qs(query, keep_blank_values=True, strict_parsing=True)
    allowed = {'/api/overview': set(), '/api/stations': {'country'},
               '/api/station': {'id', 'hours', 'sensor'},
               '/api/cities': {'q'}, '/api/city': {'id', 'hours'},
               '/api/forecast': {'id'}, '/api/outlook': {'id'}, '/api/air24': {'sensor'}}
    if path not in allowed:
        raise LookupError('Unknown endpoint')
    if set(args) - allowed[path] or any(len(v) != 1 for v in args.values()):
        raise ValueError('Invalid parameters')
    if path == '/api/overview':
        return overview(db)
    if path == '/api/forecast':
        return forecast(positive_id(args.get('id', [''])[0]), int(time.time() // 300))
    if path == '/api/outlook':
        return outlook(positive_id(args.get('id', [''])[0]), int(time.time() // 300))
    if path == '/api/air24':
        sensor_id = positive_id(args.get('sensor', [''])[0])
        if not db.execute('SELECT 1 FROM core.sensor WHERE id=%s AND parameter_id=2', (sensor_id,)).fetchone():
            raise LookupError('PM2.5 sensor not found')
        return hourly_air(sensor_id, int(time.time() // 600))
    if path == '/api/cities':
        query = args.get('q', [''])[0].strip()
        if not 2 <= len(query) <= 100:
            raise ValueError('Search needs 2 to 100 characters')
        return search_cities(query, int(time.time() // 3600))
    if path == '/api/stations':
        country = args.get('country', [''])[0]
        if not country or len(country) > 32:
            raise ValueError('Invalid country')
        return stations(db, country)
    location_id = positive_id(args.get('id', [''])[0])
    hours = args.get('hours', ['24'])[0]
    if hours not in {'24', '168', '0'}:
        raise ValueError('Invalid period')
    if path == '/api/city':
        return city_data(db, location_id, int(hours))
    sensor = positive_id(args['sensor'][0]) if 'sensor' in args else None
    return station(db, location_id, int(hours), sensor)


def encode(value):
    if isinstance(value, datetime):
        return value.isoformat()
    raise TypeError(type(value).__name__)


class Handler(BaseHTTPRequestHandler):
    def respond(self, status, body, content_type='application/json'):
        self.send_response(status)
        self.send_header('Content-Type', content_type + '; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Content-Security-Policy', "default-src 'self'; img-src 'self' data:; connect-src 'self' https://api.open-meteo.com; object-src 'none'; base-uri 'none'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        url = urlsplit(self.path)
        if url.path in FILES:
            filename, mime = FILES[url.path]
            self.respond(200, (STATIC / filename).read_bytes(), mime)
            return
        try:
            if not url.path.startswith('/api/'):
                raise LookupError()
            if url.path in {'/api/cities', '/api/forecast', '/api/outlook'}:
                data = api(None, url.path, url.query)
            else:
                with psycopg.connect('', row_factory=dict_row, connect_timeout=5,
                                     options='-c default_transaction_read_only=on -c statement_timeout=10000') as db:
                    db.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ')
                    data = api(db, url.path, url.query)
            self.respond(200, json.dumps(data, default=encode, allow_nan=False).encode())
        except ValueError:
            self.respond(400, b'{"error":"Invalid request"}')
        except LookupError:
            self.respond(404, b'{"error":"Not found"}')
        except psycopg.Error:
            logging.warning('Dashboard database request failed')
            self.respond(503, b'{"error":"Database unavailable"}')
        except SourceUnavailable:
            self.respond(502, b'{"error":"External source unavailable"}')


if __name__ == '__main__':
    # shortcut: stdlib server is for localhost; use a production server and auth before public hosting.
    ThreadingHTTPServer(('0.0.0.0', 8080), Handler).serve_forever()
