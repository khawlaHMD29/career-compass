"""Fixed, offline search-quality evaluation for Stage 2A."""

from dataclasses import dataclass
from datetime import datetime, timezone

from career_context import CareerContext
from career_services import search_with_intent
from job_search import canonical_url
from job_sources import StaticJobSource
from search_intent import exclusion_reasons, extract_search_intent


EVALUATION_NOW = datetime(2026, 10, 6, tzinfo=timezone.utc)


def _job(
    job_id: str,
    title: str,
    company: str,
    *,
    location: str,
    job_type: str,
    tags: list[str],
    description: str,
    published: str | None,
) -> dict:
    value = {
        "id": job_id,
        "title": title,
        "company_name": company,
        "candidate_required_location": location,
        "url": f"https://jobs.example/{job_id}",
        "tags": tags,
        "job_type": job_type,
        "salary": "Not listed",
        "category": "Software Development",
        "description": description,
    }
    if published is not None:
        value["publication_date"] = published
    return value


EVALUATION_JOBS = (
    _job(
        "python-intern-new",
        "Python Backend Intern",
        "Alpha Labs",
        location="Europe",
        job_type="internship",
        tags=["Python", "FastAPI"],
        description="A fully remote internship building Python APIs.",
        published="2026-10-05T09:00:00Z",
    ),
    _job(
        "python-intern-old-copy",
        "Python Backend Intern",
        "Alpha Labs",
        location="Europe",
        job_type="internship",
        tags=["Python"],
        description="A fully remote internship building Python APIs.",
        published="2026-10-01T09:00:00Z",
    ),
    _job(
        "python-senior",
        "Senior Python Engineer",
        "Beta Systems",
        location="Worldwide",
        job_type="full_time",
        tags=["Python", "SQL"],
        description="A fully remote job maintaining Python services.",
        published="2026-09-28T09:00:00Z",
    ),
    _job(
        "python-onsite-intern",
        "Python Intern",
        "Paris Data",
        location="Paris, France",
        job_type="internship",
        tags=["Python"],
        description="An on-site internship in our Paris office.",
        published="2026-10-03T09:00:00Z",
    ),
    _job(
        "react-hybrid-germany",
        "Frontend Developer",
        "Gamma Web",
        location="Germany",
        job_type="full_time",
        tags=["React", "JavaScript"],
        description="Requirements: React experience for a hybrid role based in Germany.",
        published="2026-09-30T09:00:00Z",
    ),
    _job(
        "python-stale",
        "Python Backend Developer",
        "Old Systems",
        location="Worldwide",
        job_type="full_time",
        tags=["Python"],
        description="A fully remote Python job.",
        published="2026-05-01T09:00:00Z",
    ),
    _job(
        "data-analyst",
        "Data Analyst",
        "Metrics Co",
        location="Worldwide",
        job_type="full_time",
        tags=["SQL", "data"],
        description="A fully remote analytics job.",
        published="2026-10-02T09:00:00Z",
    ),
)


@dataclass(frozen=True)
class EvaluationCase:
    query: str
    relevant_urls: frozenset[str]


CASES = (
    EvaluationCase(
        "Remote Python internships in Europe",
        frozenset({"https://jobs.example/python-intern-new"}),
    ),
    EvaluationCase(
        "Remote Python jobs",
        frozenset({"https://jobs.example/python-senior"}),
    ),
    EvaluationCase(
        "Hybrid React frontend developer jobs in Germany",
        frozenset({"https://jobs.example/react-hybrid-germany"}),
    ),
    EvaluationCase(
        "data jobs",
        frozenset({"https://jobs.example/data-analyst"}),
    ),
)


@dataclass(frozen=True)
class EvaluationReport:
    cases: int
    results: int
    relevant_results: int
    expected_results: int
    precision_at_5: float
    recall_at_5: float
    constraint_violations: int
    duplicate_results: int
    stale_results: int


def run_evaluation() -> EvaluationReport:
    """Run deterministic fixtures through the production search service."""
    source = StaticJobSource("Evaluation", EVALUATION_JOBS)
    context = CareerContext("stage-2a-evaluation-thread", "cli")
    result_count = relevant_count = expected_count = 0
    violations = duplicate_results = stale_results = 0

    for case in CASES:
        intent = extract_search_intent(case.query)
        result = search_with_intent(
            context,
            intent,
            query=case.query,
            sources=(source,),
            now=EVALUATION_NOW,
        )
        top = result.items[:5]
        urls = [canonical_url(item.job.url) for item in top]
        result_count += len(urls)
        expected_count += len(case.relevant_urls)
        relevant_count += sum(url in case.relevant_urls for url in urls)
        violations += sum(bool(exclusion_reasons(item.job, intent)) for item in top)
        duplicate_results += len(urls) - len(set(urls))
        stale_results += sum(url.endswith("python-stale") for url in urls)

    return EvaluationReport(
        cases=len(CASES),
        results=result_count,
        relevant_results=relevant_count,
        expected_results=expected_count,
        precision_at_5=relevant_count / result_count if result_count else 0.0,
        recall_at_5=relevant_count / expected_count if expected_count else 0.0,
        constraint_violations=violations,
        duplicate_results=duplicate_results,
        stale_results=stale_results,
    )


if __name__ == "__main__":
    report = run_evaluation()
    for name, value in report.__dict__.items():
        print(f"{name}: {value}")
