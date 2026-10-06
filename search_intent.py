"""Typed search intent and deterministic post-API job filtering."""

from __future__ import annotations

import re
from typing import Literal
from urllib.parse import urlparse

from pydantic import BaseModel, Field


class SearchIntent(BaseModel):
    raw_query: str
    role: str | None = None
    skills: list[str] = Field(default_factory=list)
    opportunity_type: Literal["internship", "job", "any"] = "any"
    work_mode: Literal["remote", "hybrid", "onsite", "any"] = "any"
    location: str | None = None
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
    elif re.search(r"\bdata science\b", lowered):
        role = "data science"
    elif re.search(r"\bdata analyst\b|\banalytics\b", lowered):
        role = "data analyst"
    elif re.search(r"\bpython\b", lowered):
        role = "Python"

    skills = []
    for skill in ("Python", "React", "JavaScript", "Docker", "Kubernetes", "SQL", "Data Science"):
        if re.search(rf"\b{re.escape(skill.lower())}\b", lowered):
            skills.append(skill)

    location = None
    location_match = re.search(r"\b(?:in|near|around)\s+([A-Za-z][A-Za-z -]{1,30}?)(?:\s+(?:for|jobs?|internships?|opportunities?)\b|$)", raw, re.I)
    if location_match:
        candidate = location_match.group(1).strip(" ,.")
        if candidate.lower() not in {"remote", "europe"}:
            location = candidate
    if re.search(r"\beurope\b", lowered):
        location = "Europe"

    if hybrid:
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
        experience_level="entry/internship" if internship else ("junior" if re.search(r"\bjunior\b", lowered) else None),
        keywords=raw.split(),
        exclusions=[],
    )


def normalize_job(job: dict) -> NormalizedJob:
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
    elif re.search(r"\b(full[- ]?time|part[- ]?time|permanent|employee|senior|junior)\b", lowered):
        opportunity_type = "job"
    else:
        opportunity_type = "unknown"
    if re.search(r"\b(fully remote|remote-first|remote|work from home)\b", lowered):
        work_mode = "remote"
    elif re.search(r"\bhybrid\b", lowered):
        work_mode = "hybrid"
    elif re.search(r"\b(on[- ]?site|onsite|office)\b", lowered):
        work_mode = "onsite"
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
    )


def _location_matches(job: NormalizedJob, requested: str | None) -> bool:
    if not requested:
        return True
    haystack = f"{job.location} {job.description}".lower()
    if requested.lower() == "europe":
        return any(region in haystack for region in ("europe", "eu", "uk", "germany", "france", "spain", "italy", "netherlands"))
    return requested.lower() in haystack


def filter_jobs(jobs: list[dict], intent: SearchIntent) -> list[NormalizedJob]:
    """Apply explicit constraints; never silently relax a user's request."""
    result = []
    for raw_job in jobs:
        job = normalize_job(raw_job)
        haystack = f"{job.title} {job.company} {job.skills} {job.description}".lower()
        if intent.opportunity_type == "internship" and job.opportunity_type != "internship":
            continue
        if intent.opportunity_type == "job" and job.opportunity_type != "job":
            continue
        if intent.work_mode == "remote" and job.work_mode != "remote":
            continue
        if intent.work_mode == "hybrid" and job.work_mode != "hybrid":
            continue
        if intent.work_mode == "onsite" and job.work_mode != "onsite":
            continue
        if not _location_matches(job, intent.location):
            continue
        if intent.skills and not any(re.search(rf"(?<![a-z0-9]){re.escape(skill.lower())}(?![a-z0-9])", haystack) for skill in intent.skills):
            continue
        if intent.role and intent.role.lower() not in haystack and not any(word in haystack for word in intent.role.lower().split()):
            continue
        if any(exclusion.lower() in haystack for exclusion in intent.exclusions):
            continue
        result.append(job)
    return result
