"""Offline sizing from saved discovery responses; no API key required."""
import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'docs' / 'discovery-global'


def estimate(sensors, days):
    rows = sensors * 24 * days
    return {
        'sensors': sensors, 'days': days, 'rows': rows,
        'backfill_requests_30day_chunks': sensors * ((days + 29) // 30),
        'cycle_requests_48h_overlap': sensors,
        'cycle_quota_hours': sensors / 2000,
        'cycle_planned_hours_1800rph': sensors / 1800,
        'structured_GB_600bytes': rows * 600 / 1e9,
        'structured_GB_1200bytes': rows * 1200 / 1e9,
    }


if __name__ == '__main__':
    assert estimate(10, 90)['rows'] == 21600
    assert estimate(10, 90)['backfill_requests_30day_chunks'] == 30
    s = json.loads((DATA / 'summary.json').read_text(encoding='utf-8-sig'))
    countries = s['countries']
    assert sum(c['locations'] for c in countries) == s['locations']
    assert sum(c['fresh_pm25_sensors'] for c in countries) + s['unmatched_fresh_sensors'] == s['fresh_pm25_sensors']
    n = s['fresh_pm25_sensors']
    rows = [estimate(count, days) for count in (n, 1000) for days in (30, 90, 365)]
    requests = s['requests']
    latest_requests = [r for r in requests if r['name'] == 'pm25-latest']
    latest_bytes = sum(r['bytes'] for r in latest_requests)
    air_rows = []
    for p in (ROOT / 'docs' / 'discovery').glob('*.hours.json'):
        air_rows.extend(json.loads(p.read_text(encoding='utf-8-sig'))['results'])
    raw_bytes_per_hour = sum(len(json.dumps(r, ensure_ascii=False, separators=(',', ':')).encode()) for r in air_rows) / len(air_rows)
    result = {
        'countries_in_catalog': len([c for c in countries if c['country']]),
        'countries_with_fresh_pm25': sum(c['fresh_pm25_sensors'] > 0 for c in countries),
        'pm25_sensors_in_catalog': sum(c['pm25_sensors'] for c in countries),
        'latest_requests_per_full_cycle': len(latest_requests),
        'latest_cycle_observed_network_seconds': sum(r['seconds'] for r in latest_requests),
        'latest_cycle_seconds_with_pauses': sum(r['seconds'] for r in latest_requests) + 2 * max(0, len(latest_requests) - 1),
        'catalog_payload_MB': sum(r['bytes'] for r in requests if r['name'] == 'locations') / 1e6,
        'latest_payload_MB': latest_bytes / 1e6,
        'latest_raw_GB_30days_hourly_snapshots': latest_bytes * 24 * 30 / 1e9,
        'sample_hourly_records': len(air_rows),
        'sample_compact_raw_bytes_per_hour': raw_bytes_per_hour,
        'global_raw_GB_30days_48h_overlap_hourly': n * 48 * 24 * 30 * raw_bytes_per_hour / 1e9,
        'scenarios': rows,
    }
    (DATA / 'estimates.json').write_text(json.dumps(result, indent=2), encoding='utf-8')
    with (DATA / 'countries.csv').open('w', encoding='utf-8', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=countries[0].keys())
        writer.writeheader()
        writer.writerows(sorted(countries, key=lambda c: c['fresh_pm25_sensors'], reverse=True))
    print(json.dumps(result, indent=2))
