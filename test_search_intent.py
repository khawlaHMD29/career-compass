from search_intent import SearchIntent, extract_search_intent, filter_jobs


def test_intent_examples() -> None:
    intent = extract_search_intent("Remote Python internships")
    assert intent.work_mode == "remote"
    assert intent.opportunity_type == "internship"
    assert "Python" in intent.skills

    intent = extract_search_intent("Backend developer jobs in Germany")
    assert intent.role == "backend developer"
    assert intent.location == "Germany"
    assert intent.opportunity_type == "job"

    intent = extract_search_intent("Remote data science internships in Europe")
    assert intent.work_mode == "remote"
    assert intent.opportunity_type == "internship"
    assert intent.location == "Europe"

    assert extract_search_intent("Junior React developer").opportunity_type == "job"
    hybrid = extract_search_intent("Hybrid Python internship")
    assert hybrid.work_mode == "hybrid" and hybrid.opportunity_type == "internship"


def test_constraints_exclude_non_matching_jobs() -> None:
    intent = extract_search_intent("Remote Python internships")
    jobs = [
        {"title": "Remote Python Intern", "job_type": "internship", "candidate_required_location": "Europe", "tags": ["Python"], "description": "fully remote internship", "url": "https://example.com/1"},
        {"title": "Senior Python Developer", "job_type": "full_time", "candidate_required_location": "Remote", "tags": ["Python"], "description": "remote full-time role", "url": "https://example.com/2"},
        {"title": "Python Intern", "job_type": "internship", "candidate_required_location": "Paris", "tags": ["Python"], "description": "on-site internship", "url": "https://example.com/3"},
    ]
    result = filter_jobs(jobs, intent)
    assert [job.title for job in result] == ["Remote Python Intern"]
