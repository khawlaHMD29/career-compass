"""Shared application services used by HTTP and LangChain adapters."""

from dataclasses import dataclass
from datetime import datetime
import re
from typing import Iterable, Mapping, Sequence

import httpx

from career_context import CareerContext, require_context
from arbeitnow_data import load_arbeitnow_jobs
from job_search import ExcludedJob, SearchDiagnostics, SearchPolicy, prepare_search
from job_sources import ArbeitnowJobSource, JobSource, RemotiveJobSource, SourceJob
from jobs_data import load_jobs
from analysis_graph import analyze_jobs
from profile_store import get_confirmed_profile
from resources import recommend_resources
from schemas import MatchReport, SkillGap
from search_intent import NormalizedJob, SearchIntent, extract_search_intent, relevance_score


class ProfileRequired(RuntimeError):
    """The trusted thread has no human-confirmed profile."""


class JobSourcesUnavailable(ValueError):
    """Every configured provider failed before returning a job pool."""


@dataclass(frozen=True)
class SourceFailure:
    source: str
    error_type: str


@dataclass(frozen=True)
class SearchItem:
    job: NormalizedJob
    salary: str


@dataclass(frozen=True)
class SearchResult:
    query: str
    intent: SearchIntent
    items: tuple[SearchItem, ...]
    pool_size: int
    diagnostics: SearchDiagnostics
    excluded: tuple[ExcludedJob, ...]
    source_failures: tuple[SourceFailure, ...] = ()
    personalized: bool = False

    @property
    def jobs(self) -> tuple[NormalizedJob, ...]:
        return tuple(item.job for item in self.items)


@dataclass(frozen=True)
class MatchResult:
    profile: dict
    report: MatchReport
    notes: tuple[str, ...]
    pool_size: int
    sent_to_model: int
    model_calls: int
    source_failures: tuple[SourceFailure, ...] = ()


def _default_sources() -> tuple[JobSource, ...]:
    """Build adapters at call time so tests can replace the legacy loader safely."""
    return (
        RemotiveJobSource(loader=load_jobs),
        ArbeitnowJobSource(loader=load_arbeitnow_jobs),
    )


def _load_sources(sources: Sequence[JobSource]) -> tuple[list[SourceJob], tuple[SourceFailure, ...]]:
    """Load providers independently so one outage can degrade without erasing results."""
    jobs: list[SourceJob] = []
    failures = []
    successful_sources = 0
    for source in sources:
        try:
            jobs.extend(source.load())
            successful_sources += 1
        except (OSError, ValueError, httpx.HTTPError) as error:
            failures.append(SourceFailure(source.name, type(error).__name__))
    if successful_sources == 0:
        raise JobSourcesUnavailable("all configured job sources are unavailable")
    return jobs, tuple(failures)


def search_opportunities(context: CareerContext, query: str) -> SearchResult:
    """Extract typed intent and apply the canonical hard filters."""
    require_context(context)
    clean_query = " ".join(query.split())
    if not clean_query:
        raise ValueError("a search query is required")
    intent = extract_search_intent(clean_query)
    return search_with_intent(context, intent, query=clean_query)


def search_with_intent(
    context: CareerContext,
    intent: SearchIntent,
    *,
    query: str | None = None,
    sources: Sequence[JobSource] | None = None,
    policy: SearchPolicy = SearchPolicy(),
    now: datetime | None = None,
    profile: Mapping[str, object] | None = None,
) -> SearchResult:
    """Apply an already-validated intent, for example after a location follow-up."""
    require_context(context)
    selected_sources = tuple(sources) if sources is not None else _default_sources()
    source_jobs, source_failures = _load_sources(selected_sources)
    prepared = prepare_search(source_jobs, intent, policy=policy, now=now)
    ranked_items = [SearchItem(job=item.job, salary=item.salary) for item in prepared.items]
    def profile_score(job: NormalizedJob) -> int:
        if not profile:
            return 0
        title = job.title.lower()
        tags = " ".join(job.skills).lower()
        description = re.sub(r"<[^>]+>", " ", job.description).lower()
        score = 0
        role = str(profile.get("target_role") or "").strip().lower()
        role_terms = [term for term in re.findall(r"[a-z0-9+#.]+", role) if term not in {"developer", "engineer"}]
        if role and role in title:
            score += 20
        score += 5 * sum(bool(re.search(rf"(?<![a-z0-9]){re.escape(term)}(?![a-z0-9])", title)) for term in role_terms)
        for skill in profile.get("skills") or []:
            if not isinstance(skill, str) or not skill.strip():
                continue
            pattern = rf"(?<![a-z0-9]){re.escape(skill.strip().lower())}(?![a-z0-9])"
            score += 8 * bool(re.search(pattern, title))
            score += 4 * bool(re.search(pattern, tags))
            score += bool(re.search(pattern, description))
        if str(profile.get("experience_level") or "").lower() in {"entry", "junior"}:
            if re.search(r"\b(senior|staff|principal|lead|director|head)\b", title):
                score -= 20
        return score

    ranked_items.sort(
        key=lambda item: (relevance_score(item.job, intent), profile_score(item.job)),
        reverse=True,
    )
    return SearchResult(
        query=query if query is not None else intent.raw_query,
        intent=intent,
        items=tuple(ranked_items),
        pool_size=len(source_jobs),
        diagnostics=prepared.diagnostics,
        excluded=prepared.excluded,
        source_failures=source_failures,
        personalized=profile is not None,
    )


def confirmed_profile(context: CareerContext) -> dict | None:
    """Read only the profile belonging to the trusted thread."""
    trusted = require_context(context)
    return get_confirmed_profile(trusted.thread_id)


def match_confirmed_profile(
    context: CareerContext,
    *,
    profile: dict | None = None,
    sources: Sequence[JobSource] | None = None,
    policy: SearchPolicy = SearchPolicy(),
    now: datetime | None = None,
) -> MatchResult:
    """Match a confirmed profile against the shared fresh, deduplicated pool."""
    trusted = require_context(context)
    selected = profile if profile is not None else get_confirmed_profile(trusted.thread_id)
    if selected is None:
        raise ProfileRequired("a confirmed profile is required")
    selected_sources = tuple(sources) if sources is not None else _default_sources()
    source_jobs, source_failures = _load_sources(selected_sources)
    pool = prepare_search(
        source_jobs,
        SearchIntent(raw_query=""),
        policy=policy,
        now=now,
    )
    raw_jobs = [dict(item.raw) for item in pool.items]
    report, notes, pool_size, sent, model_calls = analyze_jobs(selected, raw_jobs)
    return MatchResult(
        profile=dict(selected),
        report=report,
        notes=tuple(notes),
        pool_size=pool_size,
        sent_to_model=sent,
        model_calls=model_calls,
        source_failures=source_failures,
    )


def recommendations_for_gaps(
    context: CareerContext,
    gaps: Iterable[SkillGap | Mapping[str, object]],
) -> list[dict]:
    """Select trusted resources for already-computed skill gaps."""
    require_context(context)
    skills = []
    for gap in gaps:
        skill = gap.skill if isinstance(gap, SkillGap) else gap.get("skill")
        if isinstance(skill, str):
            skills.append(skill)
    return recommend_resources(skills)
