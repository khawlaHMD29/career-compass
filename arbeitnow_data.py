"""Fetch and cache the keyless Arbeitnow European job feed."""

import json
import time
from pathlib import Path

import httpx


ARBEITNOW_URL = "https://www.arbeitnow.com/api/job-board-api"
CACHE_FILE = Path(__file__).parent / "arbeitnow_jobs_cache.json"
CACHE_MAX_AGE_SECONDS = 6 * 60 * 60
REQUEST_TIMEOUT = httpx.Timeout(15.0, connect=5.0)
MAX_ATTEMPTS = 3


def _valid_jobs(value: object) -> list[dict]:
    if not isinstance(value, list) or not all(isinstance(job, dict) for job in value):
        raise ValueError("the Arbeitnow data field was not a list of objects")
    return value


def _fetch_jobs() -> list[dict]:
    last_error: Exception | None = None
    for attempt in range(MAX_ATTEMPTS):
        try:
            response = httpx.get(ARBEITNOW_URL, timeout=REQUEST_TIMEOUT)
            response.raise_for_status()
            payload = response.json()
            if not isinstance(payload, dict):
                raise ValueError("the Arbeitnow response was not an object")
            return _valid_jobs(payload.get("data", []))
        except (httpx.HTTPError, ValueError) as error:
            last_error = error
            if attempt + 1 < MAX_ATTEMPTS:
                time.sleep(0.25 * (2**attempt))
    raise ValueError(f"could not load Arbeitnow jobs ({type(last_error).__name__})") from last_error


def load_arbeitnow_jobs() -> list[dict]:
    """Return cached Arbeitnow records, refreshing an absent or old cache."""
    if CACHE_FILE.exists():
        age_seconds = time.time() - CACHE_FILE.stat().st_mtime
        if age_seconds < CACHE_MAX_AGE_SECONDS:
            try:
                return _valid_jobs(json.loads(CACHE_FILE.read_text(encoding="utf-8")))
            except (OSError, ValueError, json.JSONDecodeError):
                pass

    jobs = _fetch_jobs()
    temporary = CACHE_FILE.with_suffix(".tmp")
    temporary.write_text(json.dumps(jobs, ensure_ascii=False), encoding="utf-8")
    temporary.replace(CACHE_FILE)
    return jobs
