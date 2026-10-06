import re
from collections import Counter

from schemas import JobMatch, SkillGap

# A very low score should not drive learning advice, even when the whole pool
# is weak. The actual threshold is also scaled from the best returned score.
MIN_RELEVANT_SCORE = 30

# Never count more than this many missing skills from one job.
MAX_SKILLS_PER_JOB = 6

# If the user has the skill on the left, they are also credited with the
# skills on the right. All lowercase.
SKILL_IMPLIES = {
    "fastapi": ["rest", "rest api", "rest apis", "api", "apis"],
    "django": ["python", "rest", "rest api", "rest apis", "api", "apis"],
    "flask": ["python", "rest", "rest api", "rest apis", "api", "apis"],
    "postgresql": ["sql"],
    "mysql": ["sql"],
}


def normalize(skill: str) -> str:
    """Lowercase a skill and remove extra spaces, so 'Docker ' equals 'docker'."""
    return " ".join(skill.lower().split())


def expand_skills(skills: list[str]) -> set[str]:
    """Return everything the user has: their skills plus the skills those imply."""
    have = set()
    for skill in skills:
        key = normalize(skill)
        if not key:
            continue
        have.add(key)
        have.update(SKILL_IMPLIES.get(key, []))
    return have


def skill_is_covered(catalog_skill: str, have: set[str]) -> bool:
    """Does the user's (expanded) skill set cover this catalog skill?

    Two ways to say yes:
    1. The whole skill name matches: 'rest apis' is in the set.
    2. One WHOLE WORD of it matches: 'python' covers 'Python (pandas)'.
    We compare whole words, so a skill like 'c' does not match 'css'.
    """
    key = normalize(catalog_skill)
    if key in have:
        return True
    words = re.findall(r"[a-z0-9]+", key)
    return any(word in have for word in words)


def priority_from_count(count: int) -> str:
    """Turn a count into a priority label."""
    if count >= 3:
        return "high"
    if count == 2:
        return "medium"
    return "low"


def relevant_matches(matches: list[JobMatch]) -> list[JobMatch]:
    """Select matches that are meaningful relative to this result set.

    Scaling from the best score prevents a fixed cutoff from treating a weak
    pool as equally relevant to a strong pool, while the floor filters out
    obvious non-matches.
    """
    if not matches:
        return []
    best_score = max(match.match_score for match in matches)
    threshold = max(MIN_RELEVANT_SCORE, round(best_score * 0.5))
    return [match for match in matches if match.match_score >= threshold]


def compute_skill_gaps(
    matches: list[JobMatch],
    profile_skills: list[str],
    top_n: int = 3,
) -> list[SkillGap]:
    """Count which skills are missing most often across the RELEVANT matches."""
    # 1. Everything the user has, including what their skills imply.
    have = expand_skills(profile_skills)

    # 2. Keep only the matches that are relevant enough.
    relevant = relevant_matches(matches)

    # 3. Count how many relevant matches are missing each skill.
    counter = Counter()
    display_name = {}  # remembers a nice spelling for each skill
    for match in relevant:
        already_counted = set()  # a skill counts once per job
        for skill in match.missing_skills[:MAX_SKILLS_PER_JOB]:
            key = normalize(skill)
            if not key or key in have or key in already_counted:
                continue
            already_counted.add(key)
            counter[key] += 1
            display_name.setdefault(key, " ".join(skill.split()))

    # 4. Most common first. Ties are sorted alphabetically so the result is stable.
    ranked = sorted(counter.items(), key=lambda item: (-item[1], item[0]))

    return [
        SkillGap(
            skill=display_name[key],
            priority=priority_from_count(count),
            jobs_requiring=count,
            jobs_considered=len(relevant),
        )
        for key, count in ranked[:top_n]
    ]


# This block only runs with `python matching.py`. It tests the counting
# with INVENTED matches, WITHOUT any AI.
if __name__ == "__main__":

    def fake_match(title: str, score: int, missing: list[str]) -> JobMatch:
        return JobMatch(
            job_title=title,
            company="Test Co",
            location="Worldwide",
            url=f"https://example.com/{title}",
            match_score=score,
            matching_skills=["Python"],
            missing_skills=missing,
            explanation="test data",
        )

    test_matches = [
        fake_match("job-a", 70, ["Docker", "Testing", "REST"]),
        fake_match("job-b", 55, ["Docker", "Kubernetes", "testing"]),
        fake_match("job-c", 30, ["Docker", "Go"]),  # below 40: must be ignored
    ]
    profile = ["Python", "FastAPI", "SQL", "Git"]

    gaps = compute_skill_gaps(test_matches, profile)
    print("Skill gaps:")
    for gap in gaps:
        print(f"- {gap.skill} [{gap.priority}] {gap.jobs_requiring}/{gap.jobs_considered} relevant jobs")