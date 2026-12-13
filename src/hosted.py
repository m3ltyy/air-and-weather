"""Render entry point for the public dashboard."""
import json
import os
from threading import Event, Thread
from http import HTTPStatus

import psycopg
from psycopg.rows import dict_row
from waitress import serve

from src.dashboard import FILES, STATIC, api, encode
from src.ingest import migrate, run
from src.sources import SourceUnavailable

ready_to_serve = Event()


def bootstrap(db):
    migrate(db)
    ready = db.execute("""
        SELECT EXISTS (SELECT FROM ops.load WHERE status='complete'
                       AND counts ? 'locations')
           AND EXISTS (SELECT FROM core.sensor WHERE parameter_id=2)
    """).fetchone()[0]
    if not ready:
        run(db, 'catalog')


def application(environ, start_response):
    def respond(status, body, mime='application/json'):
        if isinstance(body, dict) or isinstance(body, list):
            body = json.dumps(body, default=encode, allow_nan=False).encode()
        headers = [('Content-Type', mime + '; charset=utf-8'),
                   ('Content-Length', str(len(body))), ('Cache-Control', 'no-store'),
                   ('X-Content-Type-Options', 'nosniff'),
                   ('Content-Security-Policy', "default-src 'self'; img-src 'self' data:; "
                    "connect-src 'self' https://api.open-meteo.com; "
                    "object-src 'none'; base-uri 'none'; frame-ancestors 'none'")]
        start_response(f'{status} {HTTPStatus(status).phrase}', headers)
        return [] if environ['REQUEST_METHOD'] == 'HEAD' else [body]

    if environ['REQUEST_METHOD'] not in ('GET', 'HEAD'):
        return respond(405, {'error': 'Read-only service'})
    if not ready_to_serve.is_set():
        return respond(503, {'status': 'Preparing the station catalogue'})
    path = environ['PATH_INFO']
    query = environ.get('QUERY_STRING', '')
    if path == '/healthz':
        return respond(200, {'status': 'ok'})
    if path in FILES:
        name, mime = FILES[path]
        return respond(200, (STATIC / name).read_bytes(), mime)
    try:
        if path in ('/api/cities', '/api/forecast', '/api/outlook'):
            result = api(None, path, query)
        elif path in ('/api/city', '/api/air24'):
            with psycopg.connect(os.environ['DATABASE_URL'], row_factory=dict_row,
                                 connect_timeout=5, options='-c default_transaction_read_only=on '
                                 '-c statement_timeout=10000') as db:
                result = api(db, path, query)
        else:
            return respond(404, {'error': 'Not found'})
        return respond(200, result)
    except ValueError:
        return respond(400, {'error': 'Invalid request'})
    except LookupError:
        return respond(404, {'error': 'Not found'})
    except psycopg.Error:
        return respond(503, {'error': 'Database unavailable'})
    except SourceUnavailable:
        return respond(502, {'error': 'External source unavailable'})


def prepare_catalogue():
    with psycopg.connect(os.environ['DATABASE_URL'], autocommit=True) as connection:
        bootstrap(connection)
    ready_to_serve.set()


if __name__ == '__main__':
    if not os.environ.get('OPENAQ_API_KEY'):
        raise SystemExit('Set OPENAQ_API_KEY in the service environment.')
    # Bind immediately for Render's port scan. A failed import must still exit the process.
    server = Thread(target=serve, args=(application,), daemon=True, kwargs={
        'host': '0.0.0.0', 'port': int(os.environ.get('PORT', '10000')),
        'threads': 6, 'max_request_body_size': 16384, 'max_request_header_size': 16384,
    })
    server.start()
    prepare_catalogue()
    server.join()
