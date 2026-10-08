from search_intent import SearchIntent, extract_search_intent, filter_jobs, merge_search_intents, search_terms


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


def test_free_text_keyword_filters_when_no_known_role_or_skill_exists() -> None:
    jobs = [
        {"title": "Data Operations Specialist", "job_type": "full_time", "description": "Remote data quality work", "url": "https://example.com/data"},
        {"title": "Frontend Developer", "job_type": "full_time", "description": "Remote React interfaces", "url": "https://example.com/react"},
    ]
    result = filter_jobs(jobs, extract_search_intent("remote data jobs"))
    assert [job.title for job in result] == ["Data Operations Specialist"]


def test_loose_tag_or_description_alone_does_not_admit_generic_keyword_result() -> None:
    jobs = [
        {"title": "Backend Developer", "category": "Software Development", "job_type": "full_time", "tags": ["data"], "description": "Work with data occasionally.", "url": "https://example.com/backend"},
        {"title": "Operations Specialist", "category": "Data", "job_type": "full_time", "description": "Maintain reports.", "url": "https://example.com/operations"},
    ]
    result = filter_jobs(jobs, extract_search_intent("data jobs"))
    assert [job.title for job in result] == ["Operations Specialist"]


def test_requirement_prose_and_controlled_synonyms_restore_recall() -> None:
    jobs = [
        {"title": "Technology Consultant", "company_name": "Secure Co", "category": "Consulting", "job_type": "full_time", "description": "Requirements: hands-on cybersecurity experience.", "url": "https://example.com/security"},
        {"title": "SEO Specialist", "company_name": "Growth Co", "category": "Advertising", "job_type": "full_time", "description": "Own search campaigns.", "url": "https://example.com/seo"},
    ]
    security = filter_jobs(jobs, extract_search_intent("cybersecurity jobs"))
    marketing = filter_jobs(jobs, extract_search_intent("marketing jobs"))
    assert [job.title for job in security] == ["Technology Consultant"]
    assert [job.title for job in marketing] == ["SEO Specialist"]


def test_adjacent_privacy_role_is_not_admitted_as_cybersecurity() -> None:
    jobs = [{
        "title": "Director, Privacy and Data Protection Officer",
        "company_name": "Governance Co",
        "category": "Legal",
        "job_type": "full_time",
        "description": "Partner with Information Security on compliance requirements.",
        "url": "https://example.com/privacy",
    }]
    assert filter_jobs(jobs, extract_search_intent("cybersecurity jobs")) == []


def test_generic_engineering_manager_at_security_company_is_not_a_cyber_role() -> None:
    jobs = [{
        "title": "Engineering Manager - Software Testing",
        "company_name": "Security Vendor",
        "category": "Engineering",
        "job_type": "full_time",
        "description": "Lead test engineers at our cybersecurity company.",
        "url": "https://example.com/test-manager",
    }]
    assert filter_jobs(jobs, extract_search_intent("cybersecurity jobs")) == []


def test_backend_role_does_not_match_an_unrelated_frontend_title() -> None:
    jobs = [
        {"title": "Frontend Developer", "company_name": "Web Co", "category": "Software", "job_type": "full_time", "description": "Build browser interfaces.", "url": "https://example.com/frontend"},
        {"title": "Software Engineer", "company_name": "API Co", "category": "Software", "job_type": "full_time", "description": "Build server-side services and APIs.", "url": "https://example.com/backend"},
    ]
    result = filter_jobs(jobs, extract_search_intent("backend developer jobs"))
    assert [job.title for job in result] == ["Software Engineer"]


def test_web_developer_is_a_specific_role_instead_of_a_generic_developer_keyword() -> None:
    jobs = [
        {"title": "Frontend Web Application Developer", "category": "Software", "job_type": "full_time", "description": "Build web applications.", "url": "https://example.com/web"},
        {"title": "Senior FPGA Developer", "category": "Engineering", "job_type": "full_time", "description": "Develop SystemVerilog hardware.", "url": "https://example.com/fpga"},
    ]
    intent = extract_search_intent("web developer jobs")
    assert intent.role == "web developer"
    assert [job.title for job in filter_jobs(jobs, intent)] == ["Frontend Web Application Developer"]


def test_location_only_follow_up_does_not_turn_the_location_into_a_keyword() -> None:
    intent = extract_search_intent("Only show opportunities in Algeria")
    jobs = [
        {"title": "QA Engineer", "candidate_required_location": "Algeria", "job_type": "full_time", "url": "https://example.com/dz"},
        {"title": "QA Engineer", "candidate_required_location": "Germany", "job_type": "full_time", "url": "https://example.com/de"},
    ]
    assert intent.location == "Algeria"
    assert search_terms(intent) == ()
    assert [job.url for job in filter_jobs(jobs, intent)] == ["https://example.com/dz"]


def test_new_role_keeps_the_location_already_set_on_the_thread() -> None:
    previous = extract_search_intent("Only show opportunities in Algeria")
    merged = merge_search_intents(previous, extract_search_intent("web developer jobs"))
    assert merged.role == "web developer"
    assert merged.location == "Algeria"


def test_algeria_or_remote_accepts_only_local_or_geographically_available_remote_jobs() -> None:
    intent = extract_search_intent("web developer jobs in Algeria or remote")
    jobs = [
        {"title": "Web Developer", "candidate_required_location": "Algeria", "job_type": "full_time", "description": "On-site web development.", "url": "https://example.com/dz"},
        {"title": "Web Developer", "candidate_required_location": "Worldwide", "job_type": "full_time", "description": "Fully remote web development.", "url": "https://example.com/world"},
        {"title": "Web Developer", "candidate_required_location": "USA only", "job_type": "full_time", "description": "Fully remote web development.", "url": "https://example.com/us"},
        {"title": "Web Developer", "candidate_required_location": "Germany", "job_type": "full_time", "description": "On-site web development.", "url": "https://example.com/de"},
    ]
    assert intent.location == "Algeria"
    assert intent.remote_or_location is True
    assert [job.url for job in filter_jobs(jobs, intent)] == [
        "https://example.com/dz",
        "https://example.com/world",
    ]
