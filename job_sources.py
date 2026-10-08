"""Provider boundary for job listings used by the search pipeline."""

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable, Literal, Mapping, Protocol, runtime_checkable


@dataclass(frozen=True)
class SourceJob:
    """One provider record with provenance kept outside untrusted payload data."""

    source: str
    raw: Mapping[str, Any]
    work_mode_hint: Literal["remote", "hybrid", "onsite"] | None = None


@runtime_checkable
class JobSource(Protocol):
    """A read-only provider that returns untrusted job records."""

    name: str

    def load(self) -> list[SourceJob]: ...


@dataclass(frozen=True)
class RemotiveJobSource:
    """Adapt the existing cached Remotive loader to the provider protocol."""

    loader: Callable[[], list[dict]]
    name: str = "Remotive"

    def load(self) -> list[SourceJob]:
        # Remotive's public feed contains remote jobs even when an individual
        # description does not repeat that fact.
        return [
            SourceJob(source=self.name, raw=dict(job), work_mode_hint="remote")
            for job in self.loader()
        ]


@dataclass(frozen=True)
class ArbeitnowJobSource:
    """Adapt Arbeitnow's keyless European feed to the canonical raw shape."""

    loader: Callable[[], list[dict]]
    name: str = "Arbeitnow"

    def load(self) -> list[SourceJob]:
        result = []
        for job in self.loader():
            created_at = job.get("created_at")
            publication_date = ""
            if isinstance(created_at, (int, float)):
                publication_date = datetime.fromtimestamp(created_at, timezone.utc).isoformat()
            job_types = job.get("job_types") if isinstance(job.get("job_types"), list) else []
            tags = job.get("tags") if isinstance(job.get("tags"), list) else []
            raw = {
                "title": job.get("title"),
                "company_name": job.get("company_name"),
                "candidate_required_location": job.get("location") or "Europe",
                "url": job.get("url"),
                "tags": tags,
                "job_type": " ".join(str(value) for value in job_types) or "job",
                "salary": "",
                # Arbeitnow exposes tags, not a separately curated category.
                # Keep them as loose metadata instead of promoting them into a
                # field that can independently admit a search result.
                "category": "",
                "description": job.get("description"),
                "publication_date": publication_date,
            }
            hint = "remote" if job.get("remote") is True else None
            result.append(SourceJob(source=self.name, raw=raw, work_mode_hint=hint))
        return result


@dataclass(frozen=True)
class StaticJobSource:
    """Deterministic provider used by offline evaluations and tests."""

    name: str
    jobs: tuple[Mapping[str, Any], ...]

    def load(self) -> list[SourceJob]:
        return [SourceJob(source=self.name, raw=dict(job)) for job in self.jobs]
