from datetime import timedelta
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest

from src import sources, air_history
from src.quality import air_quality, weather_quality
from tests.test_forecast_history import START, END, hour


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    sources._cooldowns.clear()
    air_history.clear_cache()
    monkeypatch.setenv('OPENAQ_API_KEY', 'test-key')
    yield
    sources._cooldowns.clear()
    air_history.clear_cache()


def test_retry_then_success(monkeypatch):
    responses = [httpx.ConnectError('secret must not escape'),
                 httpx.Response(503), httpx.Response(200, json={'ok': True})]
    sleeps = []
    def get(url, **kwargs):
        response = responses.pop(0)
        if isinstance(response, Exception):
            raise response
        response.request = httpx.Request('GET', url)
        return response
    monkeypatch.setattr(sources.httpx, 'get', get)
    monkeypatch.setattr(sources.time, 'sleep', sleeps.append)
    assert sources.get_json('https://example.test/data', {}) == {'ok': True}
    assert len(sleeps) == 2
    assert .5 <= sleeps[0] <= .7 and 1 <= sleeps[1] <= 1.2


@pytest.mark.parametrize('status', [400, 401, 403, 404, 200])
def test_permanent_errors_are_not_retried(monkeypatch, status):
    calls = []
    def get(url, **kwargs):
        calls.append(url)
        return httpx.Response(status, text='invalid json', request=httpx.Request('GET', url))
    monkeypatch.setattr(sources.httpx, 'get', get)
    with pytest.raises(LookupError if status == 404 else sources.SourceUnavailable):
        sources.get_json('https://example.test/data', {})
    assert len(calls) == 1


def test_rate_limit_cooldown_prevents_early_retry(monkeypatch):
    calls = []
    def get(url, **kwargs):
        calls.append(url)
        return httpx.Response(429, headers={'Retry-After': '120'})
    monkeypatch.setattr(sources.httpx, 'get', get)
    for _ in range(2):
        with pytest.raises(sources.SourceUnavailable):
            sources.get_json('https://example.test/data', {})
    assert len(calls) == 1


def test_timeout_stops_after_three_and_hides_secrets(monkeypatch):
    calls = []
    def get(*args, **kwargs):
        calls.append(1)
        raise httpx.ReadTimeout('secret-key')
    monkeypatch.setattr(sources.httpx, 'get', get)
    monkeypatch.setattr(sources.time, 'sleep', lambda _: None)
    with pytest.raises(sources.SourceUnavailable) as caught:
        sources.get_json('https://example.test/data', {})
    assert 'secret-key' not in str(caught.value)
    assert len(calls) == 3


def test_incremental_overlap_correction_removal_and_failure_watermark(monkeypatch):
    bucket = int(END.timestamp()//600)
    calls = []
    def get(url, params, headers):
        calls.append(params)
        if len(calls) == 1:
            return {'results': [hour(i, i) for i in range(24)]}
        if len(calls) == 2:
            return {'results': [hour(22, 80), hour(24, 25)]}
        raise sources.SourceUnavailable()
    monkeypatch.setattr(air_history, 'get_json', get)
    first = air_history.hourly_air(1, bucket)
    second = air_history.hourly_air(1, bucket+6)
    assert second['update']['mode'] == 'incremental'
    assert calls[1]['datetime_from'] == (END-timedelta(hours=2)).isoformat()
    assert second['points'][-2]['value'] == 80
    assert len(second['points']) == 23  # expired first hour and withdrawn last hour
    failed = air_history.hourly_air(1, bucket+12)
    assert failed['stale']
    assert failed['fetched_at'] == second['fetched_at']
    assert failed['update']['last_successful_end'] == END+timedelta(hours=1)
    assert min(p['measured_at'] for p in failed['points']) > START+timedelta(hours=2)
    assert first['points'][22]['value'] == 22  # earlier responses are immutable


def test_gap_recovery_and_periodic_full_reconciliation(monkeypatch):
    bucket = int(END.timestamp()//600)
    calls = []
    def get(url, params, headers):
        calls.append(params)
        return {'results': [hour(i, i) for i in range(30) if len(calls)>1 or i != 5]}
    monkeypatch.setattr(air_history, 'get_json', get)
    air_history.hourly_air(1, bucket)
    result = air_history.hourly_air(1, bucket+1)
    assert calls[1]['datetime_from'] == (START+timedelta(hours=5)).isoformat()
    assert result['quality']['valid_hours'] == 24
    result = air_history.hourly_air(1, bucket+36)
    assert result['update']['mode'] == 'full'
    assert result['quality']['valid_hours'] == 24


def test_cold_failure_and_concurrent_requests(monkeypatch):
    def fail(*args, **kwargs):
        raise sources.SourceUnavailable()
    monkeypatch.setattr(air_history, 'get_json', fail)
    bucket = int(END.timestamp()//600)
    with pytest.raises(sources.SourceUnavailable):
        air_history.hourly_air(1, bucket)
    calls = []
    def get(*args, **kwargs):
        calls.append(1)
        return {'results': [hour(i, i) for i in range(24)]}
    monkeypatch.setattr(air_history, 'get_json', get)
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda _: air_history.hourly_air(1, bucket), range(8)))
    assert len(calls) == 1 and all(r is results[0] for r in results)


def test_dq_completeness_spikes_constant_values_and_missing_coverage():
    rows = [hour(i, 0) for i in range(6)] + [hour(6, 200), hour(7, 5, coverage=None),
                                            hour(8, -1), hour(9, None)]
    points, report = air_quality(air_history.normalize_hours({'results': rows}, START, END), END)
    assert all('constant for 6+ hours' in p['warnings'] for p in points[:6])
    assert 'abrupt change' in points[6]['warnings']
    assert 'coverage unknown' in points[7]['warnings']
    assert report['valid_hours'] == 8 and report['missing_hours'] == 14
    assert report['excluded_hours'] == 2 and report['stale']
    assert sum(not p['dq_flag'] for p in points) == 8  # warnings do not erase real events


def test_weather_quality_warns_without_inventing_values():
    report = weather_quality([{'time': 0, 'temperature_2m': 80, 'weather_code': 4,
                               'surface_pressure': None}], 10000, 'current')
    assert report['status'] == 'warning' and report['missing_fields'] == 1
    assert len(report['warnings']) == 4


def test_invalid_update_preserves_last_successful_cache(monkeypatch):
    calls = []
    def get(*args, **kwargs):
        calls.append(1)
        return {'results': [hour(i, i) for i in range(24)] if len(calls)==1 else [hour(23), hour(23)]}
    monkeypatch.setattr(air_history, 'get_json', get)
    bucket = int(END.timestamp()//600)
    first = air_history.hourly_air(1, bucket)
    second = air_history.hourly_air(1, bucket+1)
    assert second['stale'] and second['points'] == first['points']
    assert second['fetched_at'] == first['fetched_at']


def test_cache_eviction_and_restart_trigger_full_window(monkeypatch):
    monkeypatch.setattr(air_history, 'get_json', lambda *args, **kwargs: {'results': []})
    bucket = int(END.timestamp()//600)
    for sensor in range(130):
        air_history.hourly_air(sensor, bucket)
    assert len(air_history._cache) == 128 and 0 not in air_history._cache
    air_history.clear_cache()
    assert air_history.hourly_air(1, bucket+1)['update']['mode'] == 'full'


def test_retry_after_http_date():
    from datetime import datetime, timezone
    from email.utils import format_datetime
    future = format_datetime(datetime.now(timezone.utc)+timedelta(seconds=60), usegmt=True)
    assert 58 <= sources.retry_after(future) <= 60
    assert sources.retry_after('not a date') is None
    assert sources.retry_after('inf') is None


def test_outlook_rejects_shifted_hours():
    from src.forecast import normalize_outlook
    from tests.test_forecast_history import outlook_body
    body = outlook_body()
    body['hourly']['time'] = [t+1800 for t in body['hourly']['time']]
    with pytest.raises(sources.SourceUnavailable):
        normalize_outlook(body)


def test_solar_consistency_and_daily_warning():
    from src.forecast import normalize_forecast
    from tests.test_forecast_history import daily
    body = daily()
    body['daily']['sunrise'][0] = '2026-12-08T07:00'
    body['daily']['sunset'][1] = '2026-12-10T06:00'
    quality = weather_quality(normalize_forecast(body), 0, 'daily')
    assert 'Solar time falls outside its forecast date' in quality['warnings']
    assert 'Solar times are inconsistent' in quality['warnings']
