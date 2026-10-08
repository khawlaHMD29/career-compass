"""Collect and score a point-in-time, human-reviewed live-provider snapshot."""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from career_context import CareerContext
from career_services import search_opportunities


DEFAULT_QUERIES = (
    "remote Python jobs",
    "remote backend developer jobs in Europe",
    "data analyst jobs",
    "cybersecurity jobs",
)


def collect_snapshot(*, limit: int = 5) -> dict:
    """Fetch current providers and build an unreviewed, reproducible label set."""
    cases = []
    for query in DEFAULT_QUERIES:
        result = search_opportunities(
            CareerContext(f"live-eval-{uuid4().hex}", "cli"),
            query,
        )
        cases.append({
            "query": query,
            "pool_size": result.pool_size,
            "unavailable_sources": [item.source for item in result.source_failures],
            "results": [
                {
                    "title": item.job.title,
                    "company": item.job.company,
                    "location": item.job.location,
                    "work_mode": item.job.work_mode,
                    "source": item.job.source,
                    "url": item.job.url,
                    "relevant": None,
                    "review_reason": "",
                }
                for item in result.items[:limit]
            ],
        })
    return {
        "schema_version": 1,
        "collected_at": datetime.now(timezone.utc).isoformat(),
        "reviewer": "",
        "review_standard": (
            "Relevant means the visible title and listing metadata satisfy the role/keyword "
            "and every explicit location or work-mode constraint. Reviewers may open the saved URL."
        ),
        "cases": cases,
    }


def score_snapshot(snapshot: dict) -> dict:
    """Calculate precision only after every returned listing has a human label."""
    if not str(snapshot.get("reviewer") or "").strip():
        raise ValueError("a reviewer name is required before scoring")
    labels = []
    by_query = []
    for case in snapshot.get("cases", []):
        case_labels = []
        for result in case.get("results", []):
            label = result.get("relevant")
            if not isinstance(label, bool):
                raise ValueError("every live result must be reviewed as relevant=true or false")
            if not str(result.get("review_reason") or "").strip():
                raise ValueError("every live result requires a review_reason")
            labels.append(label)
            case_labels.append(label)
        by_query.append({
            "query": case.get("query", ""),
            "reviewed": len(case_labels),
            "precision": sum(case_labels) / len(case_labels) if case_labels else None,
        })
    if not labels:
        raise ValueError("the snapshot contains no results to score")
    return {
        "reviewer": snapshot["reviewer"],
        "collected_at": snapshot.get("collected_at"),
        "reviewed_results": len(labels),
        "precision_at_5": sum(labels) / len(labels),
        "queries": by_query,
    }


def review_snapshot(path: Path, reviewer: str | None = None) -> None:
    """Interactively label an existing snapshot and save after every answer."""
    snapshot = json.loads(path.read_text(encoding="utf-8"))
    name = " ".join((reviewer or snapshot.get("reviewer") or input("Reviewer name: ")).split())
    if not name:
        raise ValueError("a reviewer name is required")
    snapshot["reviewer"] = name
    pending = [
        (case, result)
        for case in snapshot.get("cases", [])
        for result in case.get("results", [])
        if not isinstance(result.get("relevant"), bool)
    ]
    if not pending:
        path.write_text(json.dumps(snapshot, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print("No unreviewed results remain. Run the score command.")
        return

    print(f"Reviewing {len(pending)} result(s). Enter y, n, or q to save and stop.\n")
    for number, (case, result) in enumerate(pending, start=1):
        print(f"[{number}/{len(pending)}] Query: {case.get('query', '')}")
        print(f"Title: {result.get('title', '')}")
        print(f"Company: {result.get('company', '')}")
        print(f"Location: {result.get('location', '')}")
        print(f"Source: {result.get('source', '')}")
        print(f"URL: {result.get('url', '')}")
        while True:
            answer = input("Relevant to this query? [y/n/q]: ").strip().lower()
            if answer in {"y", "yes", "n", "no", "q", "quit"}:
                break
            print("Enter y for relevant, n for not relevant, or q to stop.")
        if answer in {"q", "quit"}:
            path.write_text(json.dumps(snapshot, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            print(f"Saved progress to {path}.")
            return
        reason = " ".join(input("Short review reason: ").split())
        while not reason:
            reason = " ".join(input("A review reason is required: ").split())
        result["relevant"] = answer in {"y", "yes"}
        result["review_reason"] = reason
        path.write_text(json.dumps(snapshot, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print("Saved.\n")
    print(f"Review complete. Run: uv run python {Path(__file__).name} score")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("collect", "review", "score"))
    parser.add_argument(
        "--file",
        type=Path,
        default=Path("evaluation/live_search_review.json"),
    )
    parser.add_argument("--reviewer", help="Reviewer name for the interactive review command.")
    args = parser.parse_args()
    if args.command == "collect":
        snapshot = collect_snapshot()
        args.file.parent.mkdir(parents=True, exist_ok=True)
        args.file.write_text(json.dumps(snapshot, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"Wrote {args.file}. Review every result before running score.")
        return
    if args.command == "review":
        try:
            review_snapshot(args.file, args.reviewer)
        except ValueError as error:
            raise SystemExit(f"Review could not start: {error}") from None
        return
    snapshot = json.loads(args.file.read_text(encoding="utf-8"))
    try:
        report = score_snapshot(snapshot)
    except ValueError as error:
        raise SystemExit(
            f"Cannot score this snapshot: {error}. "
            f"Run: uv run python {Path(__file__).name} review"
        ) from None
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
