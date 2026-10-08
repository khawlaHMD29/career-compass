"""Read-only CareerCompass MCP server.

Only deterministic search is exposed. Profile state and Gemini-backed matching
remain behind server-created HTTP/runtime context.
"""

from uuid import uuid4

from fastmcp import FastMCP

from career_context import CareerContext
from career_services import search_opportunities


mcp = FastMCP(
    "CareerCompass",
    instructions="Read-only career opportunity search with provider provenance and hard constraints.",
    mask_error_details=True,
)


@mcp.tool(
    annotations={"readOnlyHint": True, "idempotentHint": True, "openWorldHint": True},
)
def search_career_jobs(query: str, limit: int = 10) -> dict:
    """Search configured job providers; limit must be between 1 and 10."""
    if not 1 <= limit <= 10:
        raise ValueError("limit must be between 1 and 10")
    # Context is created here, not accepted as a model/tool argument.
    context = CareerContext(thread_id=f"mcp-{uuid4().hex}", source="mcp")
    result = search_opportunities(context, query)
    jobs = []
    for item in result.items[:limit]:
        jobs.append({
            "title": item.job.title,
            "company": item.job.company,
            "location": item.job.location,
            "work_mode": item.job.work_mode,
            "job_type": item.job.job_type,
            "url": item.job.url,
            "source": item.job.source,
            "salary": item.salary,
        })
    return {
        "query": result.query,
        "intent": result.intent.model_dump(),
        "jobs": jobs,
        "total": len(jobs),
        "pool_size": result.pool_size,
        "unavailable_sources": [failure.source for failure in result.source_failures],
    }


if __name__ == "__main__":
    mcp.run()
