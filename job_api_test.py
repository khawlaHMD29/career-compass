import sys

import httpx

# Job titles and company names can contain accents or symbols. This makes
# the Windows terminal print them without crashing.
sys.stdout.reconfigure(encoding="utf-8")

REMOTIVE_URL = "https://remotive.com/api/remote-jobs"


def fetch_jobs(search: str, limit: int = 5) -> list[dict]:
    """Ask Remotive for remote jobs matching a search word. Returns a list of jobs."""
    params = {"search": search, "limit": limit}

    # timeout=15: give up if the server doesn't answer within 15 seconds.
    response = httpx.get(REMOTIVE_URL, params=params, timeout=15)

    # If the server answered with an error code (404, 500...), stop with a clear error.
    response.raise_for_status()

    # The answer is JSON text. .json() turns it into Python dictionaries and lists.
    data = response.json()

    # The jobs are in the "jobs" key. .get() returns [] if the key is missing.
    return data.get("jobs", [])


if __name__ == "__main__":
    search_word = "python"
    print(f"Searching Remotive for: {search_word!r} (max 5 results)")
    print()

    jobs = fetch_jobs(search_word, limit=5)
    print(f"Jobs received: {len(jobs)}")
    print()

    # Print only the fields we care about, one job at a time.
    for job in jobs:
        print("Title:   ", job.get("title"))
        print("Company: ", job.get("company_name"))
        print("Location:", job.get("candidate_required_location"))
        print("Type:    ", job.get("job_type"))
        print("Tags:    ", job.get("tags"))
        print("URL:     ", job.get("url"))
        print("-" * 60)

    # Show what fields exist in one job, so we know what data we can use.
    if jobs:
        print()
        print("All available fields in one job:")
        print(list(jobs[0].keys()))