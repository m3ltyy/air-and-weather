"""On-demand OpenAQ hourly means; never inserted as raw observations."""
import os
from datetime import datetime, timedelta, timezone
from collections import OrderedDict
from threading import Lock
from pydantic import AwareDatetime, Field, ValidationError

from src.sources import SourceUnavailable, get_json
from src.ingest import Contract
from src.quality import air_quality


class Stamp(Contract):
    utc: AwareDatetime


class Period(Contract):
    datetimeFrom: Stamp
    datetimeTo: Stamp


class Parameter(Contract):
    id: int = Field(ge=2, le=2)
    units: str


class Flags(Contract):
    hasFlags: bool


class Coverage(Contract):
    percentCoverage: float | None = Field(default=None, ge=0, le=100)


class Hour(Contract):
    value: float | None
    parameter: Parameter
    period: Period
    flagInfo: Flags
    coverage: Coverage | None = None


def normalize_hours(body, start, end):
    try:
        points = {}
        for raw in body['results']:
            row = Hour.model_validate(raw)
            if row.parameter.units not in {'µg/m³', 'μg/m³', 'ug/m3'}:
                raise ValueError('Unexpected PM2.5 units')
            left = row.period.datetimeFrom.utc.astimezone(timezone.utc)
            right = row.period.datetimeTo.utc.astimezone(timezone.utc)
            if left < start or right > end:
                continue
            if right-left != timedelta(hours=1) or right.minute or right.second or right.microsecond:
                raise ValueError('Expected aligned hourly intervals')
            if right in points:
                raise ValueError('Duplicate hourly interval')
            coverage = row.coverage.percentCoverage if row.coverage else None
            flag = ('missing value' if row.value is None else 'negative' if row.value < 0
                    else 'source flag' if row.flagInfo.hasFlags else
                    'partial coverage' if coverage is not None and coverage < 100 else None)
            points[right] = {'measured_at': right, 'value': row.value, 'dq_flag': flag,
                             'coverage_pct': coverage}
        return [points[key] for key in sorted(points)]
    except (KeyError, TypeError, ValidationError, ValueError) as exc:
        raise SourceUnavailable('Invalid hourly air response') from exc


_cache = OrderedDict()
_cache_lock = Lock()


def clear_cache():
    with _cache_lock:
        _cache.clear()


def hourly_air(sensor_id, bucket):
    with _cache_lock:
        if sensor_id not in _cache:
            _cache[sensor_id] = {'lock': Lock()}
        entry = _cache[sensor_id]
        _cache.move_to_end(sensor_id)
        while len(_cache) > 128:
            _cache.popitem(last=False)
    with entry['lock']:
        if entry.get('bucket') == bucket:
            return entry['result']
        return refresh_air(entry, sensor_id, bucket)


def refresh_air(entry, sensor_id, bucket):
    end = datetime.fromtimestamp(bucket * 600, timezone.utc).replace(minute=0, second=0, microsecond=0)
    start = end - timedelta(hours=24)
    old = entry.get('raw', [])
    previous_end = entry.get('end')
    full = previous_end is None or end < previous_end or end-entry['full_at'] >= timedelta(hours=6)
    query_start = start if full else max(start, previous_end-timedelta(hours=2))
    if not full:
        present = {p['measured_at'] for p in old if not p['dq_flag']}
        # Retry gaps and partial hours too; late source data can arrive outside the overlap.
        for i in range(24):
            left = start+timedelta(hours=i)
            if left+timedelta(hours=1) not in present:
                query_start = min(query_start, left)
                break
    key = os.environ.get('OPENAQ_API_KEY')
    if not key:
        raise SourceUnavailable('OpenAQ key is not configured')
    stale = False
    try:
        body = get_json(f'https://api.openaq.org/v3/sensors/{sensor_id}/hours',
                             params={'datetime_from': query_start.isoformat(), 'datetime_to': end.isoformat(),
                                     'limit': 1000, 'page': 1},
                             headers={'X-API-Key': key})
        if not isinstance(body.get('results'), list) or len(body['results']) >= 1000:
            raise SourceUnavailable('Invalid or oversized hourly response')
        received = normalize_hours(body, query_start, end)
        # Replacing the queried interval also removes readings withdrawn by the source.
        points = [p for p in old if start < p['measured_at'] <= query_start] + received
        entry.update(raw=points, end=end, fetched_at=datetime.now(timezone.utc))
        if full:
            entry['full_at'] = end
    except (SourceUnavailable, LookupError):
        if 'fetched_at' not in entry:
            raise SourceUnavailable('Hourly air data is unavailable') from None
        stale = True
        points = [p for p in old if start < p['measured_at'] <= end]
    points, quality = air_quality(points, end)
    if stale:
        quality['status'] = 'warning'
    good = [p['value'] for p in points if p['dq_flag'] is None]
    result = {'sensor_id': sensor_id, 'points': points, 'window_from': start, 'window_to': end,
            'fetched_at': entry['fetched_at'], 'stale': stale, 'quality': quality,
            'update': {'mode': 'full' if query_start == start else 'incremental',
                       'requested_from': query_start, 'requested_to': end,
                       'last_successful_end': entry['end']},
            'summary': {
                'available_hours': len(good), 'expected_hours': 24,
                'mean': sum(good)/len(good) if good else None,
                'min': min(good) if good else None, 'max': max(good) if good else None}}
    entry.update(bucket=bucket, result=result)
    return result


hourly_air.cache_clear = clear_cache
