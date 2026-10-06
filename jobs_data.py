import json
import sys
import time
from pathlib import Path

import httpx

# Makes the Windows terminal print emoji and accents without crashing.
sys.stdout.reconfigure(encoding="utf-8")

REMOTIVE_URL = "https://remotive.com/api/remote-jobs"

# The cache file lives next to this script.
CACHE_FILE = Path(__file__).parent / "jobs_cache.json"

# Reuse the saved jobs for 6 hours before calling the API again.
CACHE_MAX_AGE_SECONDS = 6 * 60 * 60
REQUEST_TIMEOUT = httpx.Timeout(15.0, connect=5.0)
MAX_ATTEMPTS = 3


def _valid_jobs(value: object) -> list[dict]:
    if not isinstance(value, list) or not all(isinstance(job, dict) for job in value):
        raise ValueError("the jobs field was not a list of objects")
    return value


def _fetch_jobs() -> list[dict]:
    last_error: Exception | None = None
    for attempt in range(MAX_ATTEMPTS):
        try:
            response = httpx.get(REMOTIVE_URL, timeout=REQUEST_TIMEOUT)
            if response.status_code == 429 or response.status_code >= 500:
                response.raise_for_status()
            response.raise_for_status()
            payload = response.json()
            if not isinstance(payload, dict):
                raise ValueError("the API response was not an object")
            return _valid_jobs(payload.get("jobs", []))
        except (httpx.HTTPError, ValueError) as error:
            last_error = error
            if attempt + 1 < MAX_ATTEMPTS:
                time.sleep(0.25 * (2**attempt))
    raise ValueError(f"could not load a valid job response ({type(last_error).__name__})") from last_error


def load_jobs() -> list[dict]:
    """Return the list of jobs, calling the API only if the cache is missing or old."""
    if CACHE_FILE.exists():
        age_seconds = time.time() - CACHE_FILE.stat().st_mtime
        if age_seconds < CACHE_MAX_AGE_SECONDS:
            try:
                return _valid_jobs(json.loads(CACHE_FILE.read_text(encoding="utf-8")))
            except (OSError, ValueError, json.JSONDecodeError):
                pass  # The cache file is damaged: ignore it and fetch fresh data.

    # No usable cache: fetch and validate the complete remote-jobs response.
    jobs = _fetch_jobs()

    # Replace the cache atomically so a concurrent reader never sees a partial JSON file.
    temporary = CACHE_FILE.with_suffix(".tmp")
    temporary.write_text(json.dumps(jobs, ensure_ascii=False), encoding="utf-8")
    temporary.replace(CACHE_FILE)
    return jobs


if __name__ == "__main__":
    had_cache = CACHE_FILE.exists()
    print("Cache file existed before this run:", had_cache)

    start = time.time()
    jobs = load_jobs()
    elapsed = time.time() - start

    print(f"Jobs loaded: {len(jobs)} (in {elapsed:.2f} seconds)")
    print("Cache file exists now:", CACHE_FILE.exists())