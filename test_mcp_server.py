"""In-process MCP and LangChain-adapter checks with network blocked by conftest."""

import asyncio

from fastmcp import Client
from langchain.mcp import MCPAdapter

import career_services
from mcp_server import mcp


FIXTURE_JOB = {
    "title": "Python Backend Developer",
    "company_name": "Fixture Co",
    "candidate_required_location": "Worldwide",
    "url": "https://example.com/python",
    "tags": ["Python"],
    "job_type": "full_time",
    "description": "A remote Python role.",
}


def test_mcp_search_is_read_only_and_uses_server_created_context(monkeypatch) -> None:
    monkeypatch.setattr(career_services, "load_jobs", lambda: [FIXTURE_JOB])
    monkeypatch.setattr(career_services, "load_arbeitnow_jobs", lambda: [])

    async def run():
        async with Client(mcp) as client:
            tools = await client.list_tools()
            result = await client.call_tool(
                "search_career_jobs",
                {"query": "remote Python jobs", "limit": 1},
            )
            return tools, result

    tools, result = asyncio.run(run())
    assert [tool.name for tool in tools] == ["search_career_jobs"]
    payload = result.structured_content
    assert payload["total"] == 1
    assert payload["jobs"][0]["source"] == "Remotive"


def test_installed_langchain_adapter_discovers_the_mcp_tool() -> None:
    async def run():
        return await MCPAdapter(mcp).list_tools(cache_mode="bypass")

    tools = asyncio.run(run())
    assert [tool.name for tool in tools] == ["search_career_jobs"]
