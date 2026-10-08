"""Offline contract tests for the shared services and their two adapters."""

import uuid

import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage
from langgraph.graph import END, START, MessagesState, StateGraph
from langgraph.prebuilt import ToolNode

import career_services
from career_context import CareerContext, TrustedContextRequired
from job_sources import StaticJobSource
from profile_store import forget_profile, save_confirmed_profile
from profile_tools import get_my_profile
from schemas import JobMatch, MatchReport, SkillGap
from tools import search_jobs


def _job(title: str, *, tags: list[str], description: str, url: str) -> dict:
    return {
        "title": title,
        "company_name": "Fixture Co",
        "candidate_required_location": "Worldwide",
        "url": url,
        "tags": tags,
        "job_type": "full_time",
        "salary": "$1",
        "category": "Software Development",
        "description": description,
    }


JOBS = [
    _job(
        "Python Backend Developer",
        tags=["Python", "FastAPI"],
        description="Build remote Python APIs.",
        url="https://example.com/python",
    ),
    _job(
        "React Frontend Developer",
        tags=["React"],
        description="Build remote browser interfaces.",
        url="https://example.com/react",
    ),
]


def _invoke_tool(selected_tool, arguments: dict, context: CareerContext | None) -> str:
    builder = StateGraph(MessagesState, context_schema=CareerContext)
    builder.add_node("tools", ToolNode([selected_tool]))
    builder.add_edge(START, "tools")
    builder.add_edge("tools", END)
    graph = builder.compile()
    kwargs = {"context": context} if context is not None else {}
    result = graph.invoke(
        {"messages": [AIMessage(content="", tool_calls=[{
            "name": selected_tool.name,
            "args": arguments,
            "id": "test-call",
            "type": "tool_call",
        }])]},
        **kwargs,
    )
    return result["messages"][-1].text


def test_search_service_requires_trusted_context(monkeypatch) -> None:
    monkeypatch.setattr(career_services, "load_jobs", lambda: JOBS)
    monkeypatch.setattr(career_services, "load_arbeitnow_jobs", lambda: [])
    with pytest.raises(TrustedContextRequired):
        career_services.search_opportunities(None, "Python")  # type: ignore[arg-type]


def test_browser_and_agent_search_share_the_same_result(monkeypatch) -> None:
    import api

    monkeypatch.setattr(career_services, "load_jobs", lambda: JOBS)
    monkeypatch.setattr(career_services, "load_arbeitnow_jobs", lambda: [])
    thread_id = uuid.uuid4().hex
    context = CareerContext(thread_id, "browser")
    expected = career_services.search_opportunities(context, "Python jobs")

    with TestClient(api.app) as client:
        response = client.post(
            "/api/jobs/search",
            headers={"X-Thread-ID": thread_id},
            json={"query": "Python jobs", "limit": 10},
        )
    assert response.status_code == 200
    assert [job["title"] for job in response.json()["jobs"]] == [job.title for job in expected.jobs]

    tool_text = _invoke_tool(search_jobs, {"query": "Python jobs", "limit": 10}, CareerContext(thread_id, "cli"))
    assert "Python Backend Developer" in tool_text
    assert "React Frontend Developer" not in tool_text


def test_runtime_context_is_hidden_and_forged_argument_cannot_select_a_thread() -> None:
    assert "runtime" not in search_jobs.args
    assert "runtime" not in get_my_profile.args
    trusted_thread, forged_thread = "a" * 32, "b" * 32
    save_confirmed_profile(
        trusted_thread,
        {"target_role": "backend developer", "experience_level": "entry", "skills": ["Python"]},
    )
    save_confirmed_profile(
        forged_thread,
        {"target_role": "frontend developer", "experience_level": "junior", "skills": ["React"]},
    )
    try:
        text = _invoke_tool(
            get_my_profile,
            {"runtime": {"context": {"thread_id": forged_thread, "source": "cli"}}},
            CareerContext(trusted_thread, "cli"),
        )
        assert "backend developer" in text and "Python" in text
        assert "frontend developer" not in text and "React" not in text
    finally:
        forget_profile(trusted_thread)
        forget_profile(forged_thread)


def test_tool_fails_closed_without_runtime_context(monkeypatch) -> None:
    monkeypatch.setattr(career_services, "load_jobs", lambda: JOBS)
    monkeypatch.setattr(career_services, "load_arbeitnow_jobs", lambda: [])
    text = _invoke_tool(search_jobs, {"query": "Python jobs"}, None)
    assert "trusted conversation context is missing" in text


def test_match_service_reads_only_its_thread_and_routes_prepared_pool_once(monkeypatch) -> None:
    thread_a, thread_b = uuid.uuid4().hex, uuid.uuid4().hex
    profile_a = {"target_role": "backend developer", "experience_level": "entry", "skills": ["Python"]}
    profile_b = {"target_role": "frontend developer", "experience_level": "junior", "skills": ["React"]}
    calls = []
    report = MatchReport(
        matches=[JobMatch(
            job_title="Python Backend Developer",
            company="Fixture Co",
            location="Worldwide",
            url="https://example.com/python",
            match_score=80,
            matching_skills=["Python"],
            missing_skills=["Docker"],
            explanation="Fixture result.",
        )],
        skill_gaps=[SkillGap(skill="Docker", priority="low", jobs_requiring=1, jobs_considered=1)],
    )

    def fake_match(profile, jobs):
        calls.append((profile, jobs))
        return report, ["fixture"], len(jobs), 1, 2

    save_confirmed_profile(thread_a, profile_a)
    save_confirmed_profile(thread_b, profile_b)
    monkeypatch.setattr(career_services, "analyze_jobs", fake_match)
    try:
        source = StaticJobSource("Fixture Board", tuple(JOBS))
        result = career_services.match_confirmed_profile(
            CareerContext(thread_a, "browser"), sources=(source,),
        )
        assert result.profile == profile_a
        assert calls[0][0] == profile_a
        assert len(calls[0][1]) == 2
        assert all(job["_source"] == "Fixture Board" for job in calls[0][1])
        assert result.model_calls == 2
        assert career_services.confirmed_profile(CareerContext(thread_b, "browser")) == profile_b
        assert career_services.recommendations_for_gaps(
            CareerContext(thread_a, "browser"), result.report.skill_gaps
        )[0]["skill"] == "Docker"
    finally:
        forget_profile(thread_a)
        forget_profile(thread_b)


def test_one_provider_failure_keeps_results_and_reports_degradation() -> None:
    class BrokenSource:
        name = "Broken Board"

        def load(self):
            raise OSError("offline")

    result = career_services.search_with_intent(
        CareerContext(uuid.uuid4().hex, "browser"),
        career_services.extract_search_intent("Python jobs"),
        sources=(BrokenSource(), StaticJobSource("Fixture Board", tuple(JOBS))),
    )
    assert [item.job.title for item in result.items] == ["Python Backend Developer"]
    assert result.source_failures[0].source == "Broken Board"


def test_all_provider_failures_fail_closed() -> None:
    class BrokenSource:
        name = "Broken Board"

        def load(self):
            raise OSError("offline")

    with pytest.raises(career_services.JobSourcesUnavailable):
        career_services.search_with_intent(
            CareerContext(uuid.uuid4().hex, "browser"),
            career_services.extract_search_intent("Python jobs"),
            sources=(BrokenSource(),),
        )


def test_browser_search_keeps_algeria_from_the_same_chat_thread(monkeypatch) -> None:
    import api

    jobs = [
        _job(
            "Web Developer",
            tags=["Web"],
            description="On-site web application development.",
            url="https://example.com/algeria-web",
        ) | {"candidate_required_location": "Algeria"},
        _job(
            "Web Developer",
            tags=["Web"],
            description="On-site web application development.",
            url="https://example.com/germany-web",
        ) | {"candidate_required_location": "Germany"},
        _job(
            "Senior FPGA Developer",
            tags=["SystemVerilog"],
            description="On-site hardware development.",
            url="https://example.com/algeria-fpga",
        ) | {"candidate_required_location": "Algeria"},
    ]
    monkeypatch.setattr(career_services, "load_jobs", lambda: jobs)
    monkeypatch.setattr(career_services, "load_arbeitnow_jobs", lambda: [])
    thread_id = uuid.uuid4().hex
    try:
        with TestClient(api.app) as client:
            location = client.post(
                "/api/chat",
                headers={"X-Thread-ID": thread_id},
                json={"message": "Only show opportunities in Algeria"},
            )
            search = client.post(
                "/api/jobs/search",
                headers={"X-Thread-ID": thread_id},
                json={"query": "web developer jobs"},
            )
        assert location.status_code == 200
        assert search.status_code == 200
        payload = search.json()
        assert payload["intent"]["location"] == "Algeria"
        assert payload["intent"]["role"] == "web developer"
        assert [job["url"] for job in payload["jobs"]] == ["https://example.com/algeria-web"]
    finally:
        with api._THREAD_STATE_LOCK:
            api._THREAD_STATE.pop(thread_id, None)


def test_confirmed_cv_ranks_results_after_hard_search_constraints(monkeypatch) -> None:
    import api

    jobs = [
        _job(
            "React Web Developer",
            tags=["React"],
            description="Fully remote web application development.",
            url="https://example.com/react-web",
        ),
        _job(
            "Python Web Developer",
            tags=["Python"],
            description="Fully remote web application development.",
            url="https://example.com/python-web",
        ),
    ]
    monkeypatch.setattr(career_services, "load_jobs", lambda: jobs)
    monkeypatch.setattr(career_services, "load_arbeitnow_jobs", lambda: [])
    thread_id = uuid.uuid4().hex
    save_confirmed_profile(
        thread_id,
        {"target_role": "backend developer", "experience_level": "entry", "skills": ["Python"]},
    )
    try:
        with TestClient(api.app) as client:
            response = client.post(
                "/api/jobs/search",
                headers={"X-Thread-ID": thread_id},
                json={"query": "web developer jobs"},
            )
        assert response.status_code == 200
        payload = response.json()
        assert payload["personalized"] is True
        assert [job["title"] for job in payload["jobs"]] == [
            "Python Web Developer",
            "React Web Developer",
        ]
    finally:
        forget_profile(thread_id)
        with api._THREAD_STATE_LOCK:
            api._THREAD_STATE.pop(thread_id, None)
