"""Offline quality-policy and evaluation tests for Stage 2A search."""

from datetime import datetime, timezone

from job_search import SearchPolicy, canonical_url, prepare_search
from job_sources import ArbeitnowJobSource, JobSource, SourceJob, StaticJobSource
from search_evaluation import run_evaluation
from search_intent import extract_search_intent


NOW = datetime(2026, 10, 6, tzinfo=timezone.utc)


def _job(
    title: str,
    company: str,
    url: str,
    *,
    published: str | None,
    description: str = "A fully remote Python job.",
) -> dict:
    result = {
        "title": title,
        "company_name": company,
        "candidate_required_location": "Worldwide",
        "url": url,
        "tags": ["Python"],
        "job_type": "full_time",
        "description": description,
    }
    if published is not None:
        result["publication_date"] = published
    return result


def test_provider_protocol_and_provenance() -> None:
    source = StaticJobSource(
        "Fixture Board",
        (_job("Python Developer", "A", "https://example.com/a", published=None),),
    )
    assert isinstance(source, JobSource)
    loaded = source.load()
    assert loaded[0].source == "Fixture Board"
    assert loaded[0].raw["title"] == "Python Developer"


def test_remotive_adapter_supplies_remote_hint_for_contract_jobs() -> None:
    from job_sources import RemotiveJobSource

    raw = _job(
        "Python Contractor",
        "Remote Co",
        "https://example.com/contract",
        published="2026-10-05T00:00:00Z",
        description="Build Python services.",
    )
    raw["job_type"] = "contract"
    prepared = prepare_search(
        RemotiveJobSource(loader=lambda: [raw]).load(),
        extract_search_intent("Remote Python jobs"),
        now=NOW,
    )
    assert len(prepared.items) == 1
    assert prepared.items[0].job.work_mode == "remote"
    assert prepared.items[0].job.opportunity_type == "job"


def test_arbeitnow_adapter_maps_provenance_date_and_remote_hint() -> None:
    source = ArbeitnowJobSource(loader=lambda: [{
        "title": "Backend Engineer",
        "company_name": "Europe Co",
        "location": "Berlin",
        "url": "https://example.com/eu",
        "tags": ["Python", "API"],
        "job_types": ["full_time"],
        "description": "Required: Python API experience.",
        "created_at": 1791244800,
        "remote": True,
    }])
    loaded = source.load()
    assert loaded[0].source == "Arbeitnow"
    assert loaded[0].work_mode_hint == "remote"
    assert loaded[0].raw["candidate_required_location"] == "Berlin"
    assert loaded[0].raw["publication_date"].startswith("2026-10-06")


def test_pipeline_keeps_freshest_duplicate_and_reports_exclusions() -> None:
    jobs = [
        SourceJob("Board A", _job(
            "Python Developer", "Same Co", "https://example.com/new?tracking=1",
            published="2026-10-05T00:00:00Z",
        )),
        SourceJob("Board B", _job(
            "Python Developer", "Same Co", "https://other.example/duplicate",
            published="2026-09-20T00:00:00Z",
        )),
        SourceJob("Board A", _job(
            "Old Python Developer", "Old Co", "https://example.com/old",
            published="2026-05-01T00:00:00Z",
        )),
        SourceJob("Board A", _job(
            "Python Developer", "Office Co", "https://example.com/office",
            published="2026-10-05T00:00:00Z",
            description="An on-site Python job in an office.",
        )),
    ]
    prepared = prepare_search(jobs, extract_search_intent("Remote Python jobs"), now=NOW)
    assert [item.job.company for item in prepared.items] == ["Same Co"]
    assert prepared.items[0].job.source == "Board A"
    assert prepared.diagnostics.raw_count == 4
    assert prepared.diagnostics.accepted_count == 1
    assert prepared.diagnostics.exclusions() == {"duplicate": 1, "stale": 1, "work_mode": 1}


def test_freshness_policy_for_undated_listings_is_explicit() -> None:
    undated = [SourceJob(
        "Board",
        _job("Python Developer", "No Date Co", "https://example.com/no-date", published=None),
    )]
    intent = extract_search_intent("Remote Python jobs")
    assert len(prepare_search(undated, intent, now=NOW).items) == 1
    rejected = prepare_search(
        undated,
        intent,
        policy=SearchPolicy(reject_undated=True),
        now=NOW,
    )
    assert not rejected.items
    assert rejected.diagnostics.exclusions() == {"undated": 1}


def test_invalid_and_future_dated_listings_are_rejected() -> None:
    future = _job(
        "Python Developer",
        "Future Co",
        "https://example.com/future",
        published="2026-12-01T00:00:00Z",
    )
    invalid = _job(
        "Python Developer",
        "",
        "javascript:alert(1)",
        published="2026-10-05T00:00:00Z",
    )
    prepared = prepare_search(
        [SourceJob("Board", future), SourceJob("Board", invalid)],
        extract_search_intent("Remote Python jobs"),
        now=NOW,
    )
    assert not prepared.items
    assert prepared.diagnostics.exclusions() == {"future_dated": 1, "invalid_listing": 1}


def test_canonical_url_removes_tracking_without_accepting_unsafe_urls() -> None:
    assert canonical_url("https://Example.com/job/1/?utm_source=x#apply") == "https://example.com/job/1"
    assert canonical_url("javascript:alert(1)") == ""


def test_fixed_search_evaluation_has_no_quality_regressions() -> None:
    report = run_evaluation()
    assert report.cases == 4
    assert report.precision_at_5 == 1.0
    assert report.recall_at_5 == 1.0
    assert report.constraint_violations == 0
    assert report.duplicate_results == 0
    assert report.stale_results == 0
