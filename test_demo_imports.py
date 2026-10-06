"""Demo imports must not construct models, invoke them, or access the job cache."""

import importlib
import sys
from pathlib import Path

import pytest


@pytest.mark.parametrize("module_name", [
    "memory_test", "report_test", "structured_test", "system_prompt_test", "job_api_test",
])
def test_demo_import_has_no_live_side_effects(module_name, monkeypatch, capsys):
    from langchain_google_genai import ChatGoogleGenerativeAI

    def forbidden(*args, **kwargs):
        pytest.fail("A demo import attempted model construction/invocation or cache access")

    monkeypatch.setattr(ChatGoogleGenerativeAI, "__init__", forbidden)
    monkeypatch.setattr(ChatGoogleGenerativeAI, "invoke", forbidden)
    monkeypatch.setattr(ChatGoogleGenerativeAI, "ainvoke", forbidden)
    original_read_text = Path.read_text

    def guarded_read_text(path, *args, **kwargs):
        if path.name == "jobs_cache.json":
            forbidden()
        return original_read_text(path, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", guarded_read_text)
    sys.modules.pop(module_name, None)
    # job_api_test retains its pre-existing stdout setup.
    with capsys.disabled():
        module = importlib.import_module(module_name)
    if module_name != "job_api_test":
        assert callable(module.main)
