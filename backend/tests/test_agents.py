"""Unit tests: LLM adapter selection + tool registry + orchestrator parsing."""
import pytest

from app.agents import tools as toolmod
from app.agents.llm import get_adapter
from app.core.config import settings


def test_get_adapter_ollama_default():
    settings.LLM_PROVIDER = "ollama"
    assert get_adapter().provider == "ollama"


def test_get_adapter_openai_without_key_falls_back_to_ollama(monkeypatch):
    """Without a usable key the router degrades to the local-first Ollama adapter."""
    for name in ("OPENAI_API_KEY", "GROQ_API_KEY", "GEMINI_API_KEY", "ANTHROPIC_API_KEY"):
        monkeypatch.setattr(settings, name, None)
    monkeypatch.setattr(settings, "LLM_PROVIDER", "openai")
    adapter = get_adapter("openai")
    assert adapter.__class__.__name__ == "OllamaAdapter"


def test_tool_registry_has_core_tools():
    names = {t.name for t in toolmod.all_tools()}
    assert {"web_search", "image_generate", "send_email", "post_slack", "notion_write"} <= names


def test_tool_schemas_structure():
    schemas = toolmod.tool_schemas(["web_search"])
    assert len(schemas) == 1
    s = schemas[0]
    assert s["name"] == "web_search"
    assert "parameters" in s and "required" in s["parameters"]


def test_web_search_tool_runs_offline():
    import asyncio

    out = asyncio.run(toolmod.WebSearchTool().run({"query": "ai agents"}, user_id="u1"))
    assert "results" in out


def test_email_tool_unconfigured_safe():
    import asyncio

    out = asyncio.run(toolmod.EmailTool().run({"to": "a@b.c", "subject": "s", "body": "b"}, user_id="u1", db=None))
    assert '"ok": false' in out

