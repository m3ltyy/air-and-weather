import json
import os
import sys
import time
from datetime import datetime, timezone

import httpx
import psycopg
from pydantic import ValidationError

from src.ingest import load_run, migrate, save_latest, save_location


def reconcile_location(db, client, location_id, load_id, started):
    time.sleep(2)
    response = client.get(f'locations/{location_id}')
    checked = datetime.now(timezone.utc)
    selector = "coalesce(payload->>'locationsId',payload->>'id')=%s AND resolved_at IS NULL"
    if response.status_code == 404:
        db.execute(f"UPDATE stg.reject SET checked_at=%s,check_result='source_location_404' WHERE {selector}", (checked, str(location_id)))
        return 'source_location_404'
    response.raise_for_status()
    results = response.json().get('results')
    if not isinstance(results, list) or len(results) != 1 or results[0].get('id') != location_id:
        raise ValueError('Unexpected location lookup response')
    with db.transaction():
        save_location(db, load_id, results[0], checked)
        rows = db.execute(f'SELECT hash,payload FROM stg.reject WHERE {selector}', (str(location_id),)).fetchall()
        for key, payload in rows:
            try:
                outcome = save_latest(db, load_id, payload, started, checked) if 'sensorsId' in payload else 'accepted'
            except ValidationError:
                outcome = 'rejected'
            db.execute('UPDATE stg.reject SET checked_at=%s,check_result=%s,resolved_at=%s WHERE hash=%s',
                       (checked, outcome, checked if outcome == 'accepted' else None, key))
    return 'metadata_loaded'


def main():
    ids = list(dict.fromkeys(int(value) for value in sys.argv[1:]))
    if not ids or any(value <= 0 for value in ids):
        raise ValueError('Provide positive OpenAQ location IDs')
    with psycopg.connect(autocommit=True) as db:
        migrate(db)
        with load_run(db) as (load_id, started, counts):
            with httpx.Client(base_url='https://api.openaq.org/v3/', headers={'X-API-Key': os.environ['OPENAQ_API_KEY']}, timeout=30) as client:
                for location_id in ids:
                    outcome = reconcile_location(db, client, location_id, load_id, started)
                    counts[outcome] = counts.get(outcome, 0) + 1
        print(json.dumps(counts))


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        print(f'Reconciliation failed: {type(exc).__name__}', file=sys.stderr)
        sys.exit(1)
