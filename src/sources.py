"""Bounded retries for read-only external requests; no credentials in errors."""
import random
import time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from threading import Lock
from urllib.parse import urlsplit

import httpx


class SourceUnavailable(Exception):
    pass


_cooldowns = {}
_lock = Lock()


def retry_after(value):
    try:
        seconds = float(value)
    except (TypeError, ValueError):
        try:
            seconds = (parsedate_to_datetime(value) - datetime.now(timezone.utc)).total_seconds()
        except (TypeError, ValueError, OverflowError):
            return None
    return max(0, seconds) if 0 <= seconds < float('inf') else None


def get_json(url, params, headers=None):
    host = urlsplit(url).netloc
    for attempt in range(3):
        with _lock:
            if _cooldowns.get(host, 0) > time.monotonic():
                raise SourceUnavailable('Source rate limit; retry later')
        delay = .5 * 2**attempt + random.uniform(0, .2)
        try:
            response = httpx.get(url, params=params, headers=headers, timeout=4)
            if response.status_code == 404:
                raise LookupError('Source resource not found')
            if response.status_code in {429, 500, 502, 503, 504}:
                requested = retry_after(response.headers.get('Retry-After'))
                if requested is not None or response.status_code == 429:
                    delay = max(delay, requested or 0)
                    with _lock:
                        _cooldowns[host] = time.monotonic() + delay
                if attempt == 2 or delay > 2:
                    raise SourceUnavailable('Source temporarily unavailable; retry later')
            else:
                response.raise_for_status()
                body = response.json()
                if not isinstance(body, dict):
                    raise ValueError('Expected an object')
                return body
        except (httpx.TimeoutException, httpx.NetworkError, httpx.RemoteProtocolError):
            if attempt == 2:
                raise SourceUnavailable('Source connection failed') from None
        except (httpx.HTTPError, ValueError):
            raise SourceUnavailable('Invalid or unavailable source response') from None
        time.sleep(delay)
    raise SourceUnavailable('Source unavailable')
