from typing import Literal

from pydantic import BaseModel, Field, ValidationError


class JobMatch(BaseModel):
    """How well one job matches one user's profile."""

    job_title: str = Field(description="Title of the job, copied exactly from the job text.")
    company: str = Field(description="Company name, copied exactly from the job text.")
    location: str = Field(description="Where the job can be done, copied from the job text.")
    url: str = Field(description="Link to the job, copied exactly from the job text.")
    source: str = Field(default="", description="Trusted provider name attached by application code.")
    match_score: int = Field(
        ge=0,
        le=100,
        description="How well the job fits the user, from 0 (no fit) to 100 (perfect fit).",
    )
    matching_skills: list[str] = Field(
        description="Skills the user HAS that the job asks for. Only use skills from the user profile."
    )
    missing_skills: list[str] = Field(
        description=(
            "At most 6 real technical skills (programming languages, frameworks, tools) "
            "that this job clearly needs and the user does NOT have. "
            "Never list business words such as 'startup' or 'insurance'."
        )
    )
    explanation: str = Field(
        description="Two or three sentences explaining the score, based only on the given data."
    )


class MatchList(BaseModel):
    """What the MODEL returns: only the matches. Python computes everything else."""

    matches: list[JobMatch] = Field(
        description="The best matching jobs, sorted from highest to lowest match_score."
    )


class SkillGap(BaseModel):
    """One skill the user is missing. Built by PYTHON from counts, not by the model."""

    skill: str = Field(description="Name of the skill, for example 'Docker'.")
    priority: Literal["high", "medium", "low"] = Field(
        description="Computed from how many relevant matches are missing this skill."
    )
    jobs_requiring: int = Field(description="Number of relevant matches that need this skill.")
    jobs_considered: int = Field(description="Number of relevant matches that were counted.")


class MatchReport(BaseModel):
    """The final result, assembled by our code: matches plus computed skill gaps."""

    matches: list[JobMatch]
    skill_gaps: list[SkillGap]


# This block only runs with `python schemas.py`. It tests the schemas
# by themselves, WITHOUT any AI.
if __name__ == "__main__":
    gap = SkillGap(skill="Docker", priority="high", jobs_requiring=3, jobs_considered=4)
    print("Valid SkillGap created:")
    print(gap.model_dump())
    print()

    print("Trying priority='very important' ...")
    try:
        SkillGap(skill="Docker", priority="very important", jobs_requiring=1, jobs_considered=1)
    except ValidationError as error:
        print("Pydantic REJECTED it:")
        print(error)
