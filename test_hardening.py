"""Offline regressions: synthetic listings and stubbed CV/model processing."""

import uuid
from pathlib import Path

import pytest


@pytest.fixture
def matcher(capsys):
    # Existing application modules reconfigure stdout on import.
    with capsys.disabled():
        import match_jobs
    return match_jobs


@pytest.mark.parametrize(
    "title,description,tags,skill,expected",
    [
        ("Developer", "Requires <b>Docker</b>.", [], "docker", ["docker"]),
        ("Kubernetes Engineer", "Build services.", [], "Kubernetes", ["Kubernetes"]),
        ("Developer", "Requires Docker.", [], "Kubernetes", []),
        ("Developer", "Build services.", ["Docker"], "Docker", []),
        ("Developer", "Use PostgreSQL.", [], "SQL", []),
        ("Developer", "Use Dockerized services.", [], "Docker", []),
        ("Dockerized Developer", "Build services.", [], "Docker", []),
        ("Developer", "Requires <b>SQL</b>, Docker, and testing.", [], "SQL", ["SQL"]),
        ("Developer", "Build services.", ["Kubernetes"], "Kubernetes", []),
        ("Developer", "Requires Python.", [], "Python", []),
    ],
)
def test_missing_skills_require_listing_evidence(matcher, title, description, tags, skill, expected):
    profile = {"target_role": "backend developer", "skills": ["Python"], "experience_level": "entry"}
    job = {"title": title, "description": description, "tags": tags, "url": "https://example.com/job"}
    judgment = matcher.JobJudgment(job_number=1, match_score=70, missing_skills=[skill, skill], explanation="Fixture")
    report, _ = matcher.build_report([judgment], [(job, matcher.find_evidence(job, profile["skills"]))], profile)
    assert report.matches[0].missing_skills == expected
    assert [gap.skill for gap in report.skill_gaps] == expected


@pytest.fixture
def api_module(capsys):
    with capsys.disabled():
        import api
    return api


@pytest.mark.parametrize("failure_stage", ["reader", "builder"])
def test_analysis_value_error_is_private_and_temp_file_is_removed(api_module, monkeypatch, failure_stage):
    from fastapi.testclient import TestClient

    temporary_paths = []
    sentinel = "SYNTHETIC_PRIVATE_EXCEPTION_DETAIL"

    def read_cv(path):
        temporary_paths.append(Path(path))
        assert Path(path).exists()
        if failure_stage == "reader":
            raise ValueError(sentinel)
        return object()

    def build_profile(cv):
        raise ValueError(sentinel)

    monkeypatch.setattr(api_module, "load_cv_text", read_cv)
    monkeypatch.setattr(api_module, "build_profile", build_profile)
    with TestClient(api_module.app) as client:
        response = client.post(
            "/api/profile/analyze",
            headers={"X-Thread-ID": uuid.uuid4().hex},
            files={"file": ("fixture.pdf", b"%PDF-1.4 synthetic", "application/pdf")},
        )
    if failure_stage == "reader":
        assert response.status_code == 400
        assert response.json() == {"detail": "The PDF could not be read. Export it as a standard PDF and try again."}
    else:
        assert response.status_code == 502
        assert response.json() == {"detail": "CV analysis could not be completed. Please try again."}
    assert sentinel not in response.text
    assert len(temporary_paths) == 1
    assert not temporary_paths[0].exists()


@pytest.mark.parametrize(
    "reader_error,expected_detail",
    [
        (
            "The PDF is password-protected. Remove the password first.",
            "This PDF is password-protected. Remove the password and upload it again.",
        ),
        (
            "No readable text found in the file. A scanned PDF would need OCR.",
            "No readable text was found. Upload a text-based PDF rather than a scanned image.",
        ),
    ],
)
def test_analysis_explains_safe_pdf_failures(api_module, monkeypatch, reader_error, expected_detail):
    from fastapi.testclient import TestClient

    monkeypatch.setattr(api_module, "load_cv_text", lambda path: (_ for _ in ()).throw(ValueError(reader_error)))
    with TestClient(api_module.app) as client:
        response = client.post(
            "/api/profile/analyze",
            headers={"X-Thread-ID": uuid.uuid4().hex},
            files={"file": ("fixture.pdf", b"%PDF-1.4 synthetic", "application/pdf")},
        )
    assert response.status_code == 400
    assert response.json() == {"detail": expected_detail}
