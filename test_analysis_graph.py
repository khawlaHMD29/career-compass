"""Offline tests for the bounded specialist analysis graph."""

from analysis_graph import JobRequirements, RequirementList, build_analysis_graph
from match_jobs import JobJudgment, JudgmentList


PROFILE = {
    "target_role": "backend developer",
    "experience_level": "entry",
    "skills": ["Python"],
}


def _job() -> dict:
    return {
        "title": "Python Backend Developer",
        "company_name": "Fixture Co",
        "candidate_required_location": "Remote",
        "url": "https://example.com/job",
        "tags": ["Python", "Kubernetes"],
        "job_type": "job",
        "description": "Required: Python, FastAPI and Docker. Build APIs for our team.",
        "_source": "Fixture Board",
    }


def test_specialists_run_once_and_verifier_grounds_requirements() -> None:
    calls = []

    def fit(profile, candidates):
        calls.append(("fit", profile, len(candidates)))
        return JudgmentList(judgments=[JobJudgment(
            job_number=1,
            match_score=82,
            missing_skills=["FastAPI", "Kubernetes"],
            explanation="Strong Python evidence with two additional requirements.",
        )])

    def requirements(candidates):
        calls.append(("requirements", len(candidates)))
        return RequirementList(requirements=[JobRequirements(
            job_number=1,
            required_skills=["Docker", "Terraform"],
        )])

    result = build_analysis_graph(
        fit_analyzer=fit,
        requirements_analyzer=requirements,
    ).invoke({"profile": PROFILE, "jobs": [_job()]})

    assert sorted(item[0] for item in calls) == ["fit", "requirements"]
    assert result["model_calls"] == 2
    assert result["sent_to_model"] == 1
    match = result["report"].matches[0]
    assert match.source == "Fixture Board"
    assert match.missing_skills == ["FastAPI", "Docker"]
    assert any("without title or description evidence" in note for note in result["notes"])


def test_empty_candidate_pool_skips_both_specialists() -> None:
    def should_not_run(*_args):
        raise AssertionError("specialist should not run")

    result = build_analysis_graph(
        fit_analyzer=should_not_run,
        requirements_analyzer=should_not_run,
    ).invoke({"profile": PROFILE, "jobs": []})
    assert result["model_calls"] == 0
    assert result["sent_to_model"] == 0
    assert result["report"].matches == []
