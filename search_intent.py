"""Typed search intent and deterministic post-API job filtering."""

from __future__ import annotations

import html
import re
from typing import Literal
from urllib.parse import urlparse

from pydantic import BaseModel, Field


SEARCH_STOP_WORDS = {
    "a", "an", "and", "around", "find", "for", "in", "job", "jobs",
    "looking", "me", "near", "of", "only", "opportunities", "opportunity",
    "please", "remote", "role", "roles", "search", "show", "the", "work",
}
MIN_FREE_TEXT_RELEVANCE = 4
SEMANTIC_EXPANSIONS = {
    "backend": ("back-end", "back end", "server-side", "api", "django", "fastapi"),
    "frontend": ("front-end", "front end", "client-side", "react", "vue", "angular"),
    "data": ("analytics", "data science", "business intelligence", "etl"),
    "marketing": ("seo", "growth", "campaign", "content", "copywriter"),
    "security": ("cybersecurity", "infosec", "information security"),
    "cybersecurity": ("cyber security", "infosec", "information security", "devsecops", "siem", "soc", "incident response"),
    "devops": ("site reliability", "sre", "platform engineering", "infrastructure"),
}
ROLE_TERMS = {
    "backend developer": ("backend", "back-end", "back end", "server-side"),
    "frontend developer": ("frontend", "front-end", "front end", "client-side"),
    "web developer": (
        "web developer", "web development", "web engineer", "web application developer",
        "full-stack developer", "full stack developer", "frontend developer", "backend developer",
    ),
    "data science": ("data science", "data scientist", "machine learning", "ml engineer"),
    "data analyst": ("data analyst", "business intelligence analyst", "bi analyst"),
    "cybersecurity": ("cybersecurity", "cyber security", "infosec", "information security", "security engineer", "platform security", "devsecops", "siem", "soc analyst"),
    "Python": ("python",),
}


class SearchIntent(BaseModel):
    raw_query: str
    role: str | None = None
    skills: list[str] = Field(default_factory=list)
    opportunity_type: Literal["internship", "job", "any"] = "any"
    work_mode: Literal["remote", "hybrid", "onsite", "any"] = "any"
    location: str | None = None
    remote_or_location: bool = False
    experience_level: str | None = None
    keywords: list[str] = Field(default_factory=list)
    exclusions: list[str] = Field(default_factory=list)


class NormalizedJob(BaseModel):
    title: str
    company: str
    location: str
    job_type: str
    work_mode: Literal["remote", "hybrid", "onsite", "unknown"]
    opportunity_type: Literal["internship", "job", "unknown"]
    skills: list[str] = Field(default_factory=list)
    url: str
    description: str = ""
    source: str = "Remotive"
    category: str = Field(default="", exclude=True)


def extract_search_intent(query: str) -> SearchIntent:
    """Parse common career constraints without trusting a raw sentence."""
    raw = " ".join(query.split())
    lowered = raw.lower()
    internship = bool(re.search(r"\b(internships?|interns?|trainee|student internships?|summer internships?)\b", lowered))
    hybrid = bool(re.search(r"\bhybrid\b", lowered))
    remote = bool(re.search(r"\b(remote|fully remote|work from home|remote-first)\b", lowered))
    onsite = bool(re.search(r"\b(on[- ]?site|office)\b", lowered))
    role = None
    if re.search(r"\bbackend\b|\bback[- ]end\b", lowered):
        role = "backend developer"
    elif re.search(r"\bfrontend\b|\bfront[- ]end\b", lowered):
        role = "frontend developer"
    elif re.search(r"\bweb (?:developer|development|engineer)\b|\bfull[- ]?stack developer\b", lowered):
        role = "web developer"
    elif re.search(r"\bdata science\b", lowered):
        role = "data science"
    elif re.search(r"\bdata analyst\b|\banalytics\b", lowered):
        role = "data analyst"
    elif re.search(r"\bcybersecurity\b|\bcyber security\b|\binfosec\b", lowered):
        role = "cybersecurity"
    elif re.search(r"\bpython\b", lowered):
        role = "Python"

    skills = []
    for skill in ("Python", "React", "JavaScript", "Docker", "Kubernetes", "SQL", "Data Science"):
        if re.search(rf"\b{re.escape(skill.lower())}\b", lowered):
            skills.append(skill)

    location = None
    remote_or_location = False
    either_match = re.search(
        r"\bin\s+([A-Za-z][A-Za-z -]{1,30}?)\s+or\s+remote\b",
        raw,
        re.I,
    )
    if either_match is None:
        either_match = re.search(
            r"\bremote\s+or\s+(?:in\s+)?([A-Za-z][A-Za-z -]{1,30}?)(?:\s+(?:jobs?|roles?|opportunities?)\b|$)",
            raw,
            re.I,
        )
    if either_match is None:
        either_match = re.fullmatch(
            r"(?:only\s+)?([A-Za-z][A-Za-z -]{1,30}?)\s+or\s+remote[.!]?",
            raw,
            re.I,
        )
    if either_match:
        location = either_match.group(1).strip(" ,.")
        remote_or_location = True
    location_match = re.search(r"\b(?:in|near|around)\s+([A-Za-z][A-Za-z -]{1,30}?)(?:\s+(?:for|jobs?|internships?|opportunities?)\b|$)", raw, re.I)
    if location_match and not remote_or_location:
        candidate = location_match.group(1).strip(" ,.")
        if candidate.lower() not in {"remote", "europe"}:
            location = candidate
    if re.search(r"\beurope\b", lowered) and not remote_or_location:
        location = "Europe"

    if remote_or_location:
        work_mode = "any"
    elif hybrid:
        work_mode = "hybrid"
    elif remote:
        work_mode = "remote"
    elif onsite:
        work_mode = "onsite"
    else:
        work_mode = "any"
    return SearchIntent(
        raw_query=raw,
        role=role,
        skills=skills,
        opportunity_type="internship" if internship else ("job" if role or "job" in lowered or re.search(r"\b(developer|engineer|junior|senior)\b", lowered) else "any"),
        work_mode=work_mode,
        location=location,
        remote_or_location=remote_or_location,
        experience_level="entry/internship" if internship else ("junior" if re.search(r"\bjunior\b", lowered) else None),
        keywords=raw.split(),
        exclusions=[],
    )


def normalize_job(
    job: dict,
    *,
    source: str = "Remotive",
    work_mode_hint: Literal["remote", "hybrid", "onsite"] | None = None,
) -> NormalizedJob:
    text = " ".join(
        str(value or "")
        for value in (
            job.get("title"),
            job.get("category"),
            job.get("job_type"),
            job.get("tags"),
            job.get("description"),
        )
    )
    lowered = text.lower()
    if re.search(r"\b(internships?|interns?|trainee|student internships?|summer internships?)\b", lowered):
        opportunity_type = "internship"
    elif re.search(
        r"\b(job|full[-_ ]?time|part[-_ ]?time|contract|contractor|freelance|temporary|permanent|employee|senior|junior)\b",
        lowered,
    ):
        opportunity_type = "job"
    else:
        opportunity_type = "unknown"
    if re.search(r"\b(fully remote|remote-first|remote|work from home)\b", lowered):
        work_mode = "remote"
    elif re.search(r"\bhybrid\b", lowered):
        work_mode = "hybrid"
    elif re.search(r"\b(on[- ]?site|onsite|office)\b", lowered):
        work_mode = "onsite"
    elif work_mode_hint is not None:
        work_mode = work_mode_hint
    else:
        work_mode = "unknown"
    url = str(job.get("url") or "").strip()
    parsed = urlparse(url)
    return NormalizedJob(
        title=str(job.get("title") or "Untitled role"),
        company=str(job.get("company_name") or "Company not listed"),
        location=str(job.get("candidate_required_location") or "Location not listed"),
        job_type=str(job.get("job_type") or "Not listed"),
        work_mode=work_mode,
        opportunity_type=opportunity_type,
        skills=[str(tag).strip() for tag in (job.get("tags") or [])[:20]],
        url=url if parsed.scheme == "https" and parsed.netloc else "",
        description=str(job.get("description") or ""),
        source=source,
        category=str(job.get("category") or ""),
    )


def _location_matches(job: NormalizedJob, requested: str | None) -> bool:
    if not requested:
        return True
    haystack = job.location.lower()
    if requested.lower() == "europe":
        regions = (
            "europe", "eu", "uk", "united kingdom", "germany", "france", "spain",
            "italy", "netherlands", "ireland", "portugal", "belgium", "austria",
            "switzerland", "norway", "sweden", "denmark", "finland", "poland",
            "worldwide", "global", "anywhere",
        )
        return any(_contains(haystack, region) for region in regions)
    return _contains(haystack, requested.lower())


def _remote_accessible_from(job: NormalizedJob, requested: str | None) -> bool:
    """Accept remote listings whose stated hiring region includes the requested place."""
    if job.work_mode != "remote":
        return False
    if not requested:
        return True
    location = job.location.lower().strip()
    if _contains(location, requested.lower()):
        return True
    broad_regions = ("worldwide", "global", "anywhere")
    if any(_contains(location, region) for region in broad_regions):
        return True
    if requested.lower() == "algeria":
        return any(_contains(location, region) for region in ("africa", "emea"))
    return location == "remote"


def search_terms(intent: SearchIntent) -> tuple[str, ...]:
    """Return meaningful free-text terms not already represented as constraints."""
    terms = []
    location_terms = {
        re.sub(r"[^a-z0-9+#.-]+", "", part.lower())
        for part in (intent.location or "").split()
    }
    for raw in intent.keywords:
        term = re.sub(r"[^a-z0-9+#.-]+", "", raw.lower())
        if len(term) < 2 or term in SEARCH_STOP_WORDS or term in location_terms:
            continue
        if term not in terms:
            terms.append(term)
    return tuple(terms)


def _term_variants(term: str) -> tuple[str, ...]:
    return (term, *SEMANTIC_EXPANSIONS.get(term, ()))


def _contains(text: str, term: str) -> bool:
    return re.search(rf"(?<![a-z0-9]){re.escape(term)}(?![a-z0-9])", text) is not None


def _description_requirement_score(job: NormalizedJob, intent: SearchIntent) -> int:
    """Credit prose only when it looks like repeated or requirement evidence."""
    text = re.sub(r"<[^>]+>", " ", html.unescape(job.description)).lower()
    text = re.sub(r"\s+", " ", text)
    markers = r"requirements?|required|qualifications?|experience with|skills?|what you need|responsibilities|you will"
    for term in search_terms(intent):
        for variant in _term_variants(term):
            escaped = re.escape(variant)
            if re.search(rf"(?:{markers}).{{0,120}}(?<![a-z0-9]){escaped}(?![a-z0-9])", text):
                return MIN_FREE_TEXT_RELEVANCE
            if re.search(rf"(?<![a-z0-9]){escaped}(?![a-z0-9]).{{0,120}}(?:{markers})", text):
                return MIN_FREE_TEXT_RELEVANCE
    return 0


def _description_requires(description: str, terms: tuple[str, ...]) -> bool:
    text = re.sub(r"<[^>]+>", " ", html.unescape(description)).lower()
    text = re.sub(r"\s+", " ", text)
    markers = r"requirements?|required|qualifications?|experience with|skills?|what you need|must have|proficien(?:t|cy)"
    for term in terms:
        escaped = re.escape(term)
        if re.search(rf"(?:{markers}).{{0,140}}(?<![a-z0-9]){escaped}(?![a-z0-9])", text):
            return True
        if re.search(rf"(?<![a-z0-9]){escaped}(?![a-z0-9]).{{0,140}}(?:{markers})", text):
            return True
    return False


def relevance_score(job: NormalizedJob, intent: SearchIntent) -> int:
    """Score literal query evidence, favoring titles and declared skills."""
    title = job.title.lower()
    skills = " ".join(job.skills).lower()
    company = job.company.lower()
    category = job.category.lower()
    description = job.description.lower()
    score = 0
    for term in search_terms(intent):
        for variant in _term_variants(term):
            score += 5 * _contains(title, variant)
            score += 4 * _contains(skills, variant)
            score += 4 * _contains(category, variant)
            score += 2 * _contains(company, variant)
            score += _contains(description, variant)
    return score


def primary_relevance_score(job: NormalizedJob, intent: SearchIntent) -> int:
    """Measure strong query evidence; loose tags and prose cannot admit a job."""
    score = 0
    for term in search_terms(intent):
        for variant in _term_variants(term):
            score += 5 * _contains(job.title.lower(), variant)
            score += 4 * _contains(job.category.lower(), variant)
    return max(score, _description_requirement_score(job, intent))


def _role_matches(job: NormalizedJob, role: str) -> bool:
    terms = ROLE_TERMS.get(role, (role.lower(),))
    declared = f"{job.title} {job.category}".lower()
    if any(_contains(declared, term) for term in terms):
        return True
    description = re.sub(r"<[^>]+>", " ", html.unescape(job.description)).lower()
    if role == "cybersecurity" and re.search(r"\b(privacy|data protection|engineering manager)\b", job.title.lower()):
        return False
    if role == "cybersecurity":
        technical_title = re.search(
            r"\b(?:"
            r"(?:backend|software|security|devsecops|systems?|network|cloud|platform)\s+"
            r"(?:engineer|developer|architect|administrator)"
            r"|technology consultant|it[- ]?projektmanager"
            r")\b",
            job.title.lower(),
        )
        if not technical_title:
            return False
        if re.search(r"\b(cybersecurity|cyber security|infosec)\b", description):
            return True
    if role in {"backend developer", "frontend developer"}:
        generic_title = bool(re.fullmatch(
            r"(?:junior |senior |staff |lead )?(?:software (?:engineer|developer)|developer|engineer)",
            job.title.lower().strip(),
        ))
        return generic_title and any(_contains(description, term) for term in terms)
    return _description_requires(description, terms)


def _skill_matches(job: NormalizedJob, skill: str) -> bool:
    variants = _term_variants(skill.lower())
    # Provider tags are loose discovery metadata. They can improve ranking but
    # cannot admit a result without title/category or requirement-prose evidence.
    declared = f"{job.title} {job.category}".lower()
    return any(_contains(declared, term) for term in variants) or _description_requires(job.description, variants)


def exclusion_reasons(job: NormalizedJob, intent: SearchIntent) -> tuple[str, ...]:
    """Explain every hard constraint a normalized listing fails."""
    reasons = []
    haystack = f"{job.title} {job.company} {job.skills} {job.description}".lower()
    if intent.opportunity_type != "any" and job.opportunity_type != intent.opportunity_type:
        reasons.append("opportunity_type")
    location_matches = _location_matches(job, intent.location)
    if intent.remote_or_location:
        if not location_matches and not _remote_accessible_from(job, intent.location):
            reasons.append("location_or_remote")
    else:
        if intent.work_mode != "any" and job.work_mode != intent.work_mode:
            reasons.append("work_mode")
        if not location_matches:
            reasons.append("location")
    if intent.skills and not any(_skill_matches(job, skill) for skill in intent.skills):
        reasons.append("skills")
    if intent.role and not _role_matches(job, intent.role):
        reasons.append("role")
    if any(exclusion.lower() in haystack for exclusion in intent.exclusions):
        reasons.append("excluded_term")
    if (
        not intent.role
        and not intent.skills
        and search_terms(intent)
        and primary_relevance_score(job, intent) < MIN_FREE_TEXT_RELEVANCE
    ):
        reasons.append("keywords")
    return tuple(reasons)


def merge_search_intents(previous: SearchIntent | None, requested: SearchIntent) -> SearchIntent:
    """Carry thread constraints forward while letting a new search replace its focus."""
    if previous is None:
        return requested
    has_new_focus = bool(requested.role or requested.skills or search_terms(requested))
    return requested.model_copy(update={
        "role": requested.role if has_new_focus else previous.role,
        "skills": requested.skills if has_new_focus else previous.skills,
        "opportunity_type": (
            requested.opportunity_type
            if requested.opportunity_type != "any"
            else previous.opportunity_type
        ),
        "work_mode": (
            requested.work_mode
            if requested.work_mode != "any" or requested.remote_or_location
            else previous.work_mode
        ),
        "location": requested.location or previous.location,
        "remote_or_location": requested.remote_or_location or (
            previous.remote_or_location and requested.location is None
        ),
        "experience_level": requested.experience_level or previous.experience_level,
        "exclusions": list(dict.fromkeys([*previous.exclusions, *requested.exclusions])),
    })


def filter_jobs(jobs: list[dict], intent: SearchIntent) -> list[NormalizedJob]:
    """Apply explicit constraints; never silently relax a user's request."""
    normalized = (normalize_job(raw_job) for raw_job in jobs)
    return [job for job in normalized if not exclusion_reasons(job, intent)]
