"""Deterministic job preparation: constraints, freshness, and deduplication."""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Iterable, Mapping
from urllib.parse import urlsplit, urlunsplit

from job_sources import SourceJob
from search_intent import NormalizedJob, SearchIntent, exclusion_reasons, normalize_job


@dataclass(frozen=True)
class SearchPolicy:
    """Explicit quality policy applied consistently to every provider."""

    max_age_days: int = 60
    reject_undated: bool = False

    def __post_init__(self) -> None:
        if self.max_age_days < 1:
            raise ValueError("max_age_days must be positive")


@dataclass(frozen=True)
class PreparedJob:
    job: NormalizedJob
    salary: str
    published_at: datetime | None
    raw: Mapping[str, Any]


@dataclass(frozen=True)
class ExcludedJob:
    source: str
    title: str
    reasons: tuple[str, ...]


@dataclass(frozen=True)
class SearchDiagnostics:
    raw_count: int
    accepted_count: int
    source_counts: tuple[tuple[str, int], ...]
    exclusion_counts: tuple[tuple[str, int], ...]

    def exclusions(self) -> dict[str, int]:
        return dict(self.exclusion_counts)


@dataclass(frozen=True)
class PreparedSearch:
    items: tuple[PreparedJob, ...]
    excluded: tuple[ExcludedJob, ...]
    diagnostics: SearchDiagnostics


def parse_publication_date(value: object) -> datetime | None:
    """Parse an ISO timestamp as UTC; invalid or absent values remain unknown."""
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip().replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def canonical_url(value: str) -> str:
    """Return a stable HTTPS identity without query, fragment, or trailing slash."""
    parsed = urlsplit(value)
    if parsed.scheme.lower() != "https" or not parsed.netloc:
        return ""
    path = parsed.path.rstrip("/") or "/"
    return urlunsplit(("https", parsed.netloc.lower(), path, "", ""))


def _identity(job: NormalizedJob) -> str:
    clean = lambda text: re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()
    return f"{clean(job.company)}|{clean(job.title)}"


def _quality_key(item: PreparedJob) -> tuple[int, float, int]:
    published = item.published_at.timestamp() if item.published_at else 0.0
    completeness = sum(bool(value) for value in (item.job.url, item.job.description, item.job.location, item.job.skills))
    return (item.published_at is not None, published, completeness)


def prepare_search(
    source_jobs: Iterable[SourceJob],
    intent: SearchIntent,
    *,
    policy: SearchPolicy = SearchPolicy(),
    now: datetime | None = None,
) -> PreparedSearch:
    """Normalize provider data, enforce constraints, remove stale jobs and duplicates."""
    reference_time = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    cutoff = reference_time - timedelta(days=policy.max_age_days)
    future_limit = reference_time + timedelta(days=1)
    source_counts: Counter[str] = Counter()
    exclusions: list[ExcludedJob] = []
    candidates: list[PreparedJob] = []

    for source_job in source_jobs:
        source_counts[source_job.source] += 1
        raw = dict(source_job.raw)
        raw["_source"] = source_job.source
        job = normalize_job(
            raw,
            source=source_job.source,
            work_mode_hint=source_job.work_mode_hint,
        )
        reasons = list(exclusion_reasons(job, intent))
        published_at = parse_publication_date(raw.get("publication_date"))
        if not str(raw.get("title") or "").strip() or not str(raw.get("company_name") or "").strip() or not job.url:
            reasons.append("invalid_listing")
        if published_at is not None and published_at > future_limit:
            reasons.append("future_dated")
        elif published_at is not None and published_at < cutoff:
            reasons.append("stale")
        elif published_at is None and policy.reject_undated:
            reasons.append("undated")
        if reasons:
            exclusions.append(ExcludedJob(job.source, job.title, tuple(reasons)))
            continue
        candidates.append(
            PreparedJob(
                job=job,
                salary=str(raw.get("salary") or "Not listed"),
                published_at=published_at,
                raw=raw,
            )
        )

    # Prefer the freshest, most complete representation when providers overlap.
    candidates.sort(key=_quality_key, reverse=True)
    accepted: list[PreparedJob] = []
    seen_urls: set[str] = set()
    seen_identities: set[str] = set()
    for item in candidates:
        url_key = canonical_url(item.job.url)
        identity_key = _identity(item.job)
        if (url_key and url_key in seen_urls) or identity_key in seen_identities:
            exclusions.append(ExcludedJob(item.job.source, item.job.title, ("duplicate",)))
            continue
        accepted.append(item)
        if url_key:
            seen_urls.add(url_key)
        seen_identities.add(identity_key)

    exclusion_counts = Counter(reason for item in exclusions for reason in item.reasons)
    diagnostics = SearchDiagnostics(
        raw_count=sum(source_counts.values()),
        accepted_count=len(accepted),
        source_counts=tuple(sorted(source_counts.items())),
        exclusion_counts=tuple(sorted(exclusion_counts.items())),
    )
    return PreparedSearch(tuple(accepted), tuple(exclusions), diagnostics)
