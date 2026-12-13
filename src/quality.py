"""Quality warnings describe evidence, not a diagnosis of sensor failure."""
from datetime import timedelta

WMO_CODES = {0, 1, 2, 3, 45, 48, 51, 53, 55, 56, 57, 61, 63, 65, 66, 67,
             71, 73, 75, 77, 80, 81, 82, 85, 86, 95, 96, 99}


def air_quality(points, end):
    points = [{**p, 'warnings': []} for p in points]
    run = []
    previous = None
    for p in points:
        if p['dq_flag']:
            previous = None
            run = []
            continue
        if p['coverage_pct'] is None:
            p['warnings'].append('coverage unknown')
        if p['value'] > 1000:
            p['warnings'].append('extreme concentration')
        consecutive = previous and p['measured_at'] - previous['measured_at'] == timedelta(hours=1)
        if consecutive and abs(p['value']-previous['value']) >= 100 and max(p['value'], previous['value']) >= 3 * max(1, min(p['value'], previous['value'])):
            p['warnings'].append('abrupt change')
        run = run + [p] if consecutive and p['value'] == previous['value'] else [p]
        if len(run) >= 6:
            for item in run:
                if 'constant for 6+ hours' not in item['warnings']:
                    item['warnings'].append('constant for 6+ hours')
        previous = p
    good = [p for p in points if not p['dq_flag']]
    missing = 24-len(points)
    flagged = len(points)-len(good)
    suspect = sum(bool(p['warnings']) for p in points)
    stale = not good or end-good[-1]['measured_at'] > timedelta(hours=2)
    return points, {'status': 'warning' if missing or flagged or suspect or stale else 'ok',
                    'expected_hours': 24, 'received_hours': len(points), 'valid_hours': len(good),
                    'missing_hours': missing, 'excluded_hours': flagged, 'warning_hours': suspect,
                    'completeness_pct': round(len(good)/24*100, 1), 'stale': stale,
                    'latest_valid_at': good[-1]['measured_at'] if good else None}


def weather_quality(rows, now, kind):
    warnings = []
    missing = sum(v is None for row in rows for v in row.values())
    if missing:
        warnings.append(f'{missing} missing fields')
    for row in rows:
        if row.get('weather_code') is not None and row['weather_code'] not in WMO_CODES:
            warnings.append('Unknown weather code')
        for key, value in row.items():
            if value is None:
                continue
            if ('temperature' in key and not -100 <= value <= 65
                    or key.startswith('wind_speed') and value > 120
                    or key == 'surface_pressure' and not 300 <= value <= 1100
                    or key == 'uv_index_max' and value > 25):
                warnings.append(f'Unusual {key.replace("_", " ")}')
        if kind == 'daily':
            for key in ('sunrise', 'sunset'):
                if row[key] is not None and row[key].date().isoformat() != row['time']:
                    warnings.append('Solar time falls outside its forecast date')
            if row['sunrise'] is not None and row['sunset'] is not None:
                if row['sunrise'].tzinfo != row['sunset'].tzinfo or row['sunrise'] > row['sunset']:
                    warnings.append('Solar times are inconsistent')
    if kind in {'current', 'hourly'}:
        age = now-rows[0]['time']
        if age > (7200 if kind == 'current' else 3600) or age < -3600:
            warnings.append('Source time is outside the current window')
    return {'status': 'warning' if warnings else 'ok', 'missing_fields': missing,
            'warnings': list(dict.fromkeys(warnings))}
