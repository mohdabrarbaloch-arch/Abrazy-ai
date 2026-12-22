"""LLM provider adapters: Ollama (local default), OpenAI, Groq, Anthropic, Gemini.

Every adapter speaks the same small protocol: a list of `Message`s in, a stream of
`CompletionChunk`s out. Tool calls and tool results are translated to each provider's own
format, so a multi-step tool loop works the same way everywhere.
"""
from __future__ import annotations

import json
import logging
import uuid
from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any

import httpx

from app.core.config import settings

log = logging.getLogger("llm")

TIMEOUT = httpx.Timeout(120, connect=10)
MAX_OUTPUT_TOKENS = 4096


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict
    # Provider data that must be sent back unchanged (Gemini thought signatures)
    extra: dict = field(default_factory=dict)


@dataclass
class Message:
    role: str  # system | user | assistant | tool
    content: str
    tool_call_id: str | None = None
    tool_calls: list[ToolCall] | None = None  # on assistant messages
    name: str | None = None  # tool name, on tool messages


@dataclass
class CompletionChunk:
    delta: str = ""
    tool_calls: list[ToolCall] | None = None
    done: bool = False


class LLMError(RuntimeError):
    """A provider call failed. `user_message` is safe to show; str(self) is for logs."""

    def __init__(self, provider: str, detail: str, status: int | None = None) -> None:
        super().__init__(f"{provider}: {status or ''} {detail}".strip())
        self.provider, self.status = provider, status
        name = {"openai": "OpenAI", "groq": "Groq", "anthropic": "Anthropic", "gemini": "Gemini", "ollama": "Ollama"}.get(provider, provider)
        if status in (401, 403):
            self.user_message = f"{name} rejected the API key. Check it in Settings."
        elif status == 429:
            self.user_message = f"{name} is rate-limiting requests right now. Please try again in a minute."
        elif status is None:
            self.user_message = f"Could not reach {name}. Please try again."
        else:
            self.user_message = f"{name} could not answer this request. Please try again or pick another model."


def _args(raw: Any) -> dict:
    if isinstance(raw, dict):
        return raw
    try:
        out = json.loads(raw or "{}")
        return out if isinstance(out, dict) else {}
    except (TypeError, ValueError):
        return {}


def _system_text(messages: list[Message]) -> str:
    return "\n\n".join(m.content for m in messages if m.role == "system" and m.content)


class LLMAdapter(ABC):
    provider: str
    # False: tools are described in the prompt and requested as <<tool {...}>> text
    native_tools: bool = True
    model: str = ""

    @abstractmethod
    def complete(
        self, messages: list[Message], model: str | None = None, tools: list[dict] | None = None, stream: bool = True
    ) -> AsyncIterator[CompletionChunk]: ...

    @abstractmethod
    async def list_models(self) -> list[str]: ...

    async def _sse(self, url: str, payload: dict, headers: dict) -> AsyncIterator[dict]:
        """POST and yield each JSON event. Raises LLMError for any failure."""
        try:
            async with httpx.AsyncClient(timeout=TIMEOUT) as c:
                async with c.stream("POST", url, json=payload, headers=headers) as resp:
                    if resp.status_code >= 400:
                        body = (await resp.aread()).decode(errors="replace")[:500]
                        raise LLMError(self.provider, body, resp.status_code)
                    async for line in resp.aiter_lines():
                        line = line.strip()
                        if line.startswith("data:"):
                            line = line[5:].strip()
                        elif not line.startswith("{"):
                            continue
                        if not line or line == "[DONE]":
                            continue
                        try:
                            yield json.loads(line)
                        except ValueError:
                            log.warning("%s sent an unreadable stream line", self.provider)
        except httpx.HTTPError as e:
            raise LLMError(self.provider, f"{type(e).__name__}: {e}") from e

    async def _with_model_fallback(self, run, model: str | None) -> AsyncIterator[CompletionChunk]:
        """Try the requested model, then this provider's default if the model does not exist."""
        candidates = list(dict.fromkeys(m for m in (model, *self.fallback_models()) if m))
        for i, name in enumerate(candidates):
            started = False
            try:
                async for chunk in run(name):
                    started = True
                    yield chunk
                return
            except LLMError as e:
                unknown_model = e.status in (400, 404) and "model" in str(e).lower()
                if started or not unknown_model or i == len(candidates) - 1:
                    raise
                log.warning("%s: model %s is not available, trying %s", self.provider, name, candidates[i + 1])

    def fallback_models(self) -> list[str]:
        return [self.model]


class OllamaAdapter(LLMAdapter):
    provider = "ollama"
    native_tools = False  # most local models have no tool support and Ollama then returns an error

    def __init__(self, base_url: str = settings.OLLAMA_BASE_URL, model: str | None = None) -> None:
        self.base = base_url.rstrip("/")
        self.model = model or settings.OLLAMA_MODEL

    async def list_models(self) -> list[str]:
        async with httpx.AsyncClient(timeout=10) as c:
            r = await c.get(f"{self.base}/api/tags")
            r.raise_for_status()
            return [m["name"] for m in r.json().get("models", [])]

    async def complete(self, messages, model=None, tools=None, stream=True):
        async def run(name):
            payload = {
                "model": name,
                "messages": [{"role": "user" if m.role == "tool" else m.role, "content": m.content} for m in messages],
                "stream": True,
            }
            async for data in self._sse(f"{self.base}/api/chat", payload, {}):
                if data.get("error"):
                    raise LLMError(self.provider, str(data["error"]), 500)
                delta = (data.get("message") or {}).get("content")
                if delta:
                    yield CompletionChunk(delta=delta)
            yield CompletionChunk(done=True)

        async for chunk in self._with_model_fallback(run, model):
            yield chunk

    def fallback_models(self) -> list[str]:
        return [self.model, settings.OLLAMA_MODEL]


class _OpenAICompatible(LLMAdapter):
    url: str

    @staticmethod
    def wire(messages: list[Message]) -> list[dict]:
        out = []
        for m in messages:
            if m.role == "assistant" and m.tool_calls:
                out.append({
                    "role": "assistant",
                    "content": m.content or None,
                    "tool_calls": [
                        {"id": tc.id, "type": "function",
                         "function": {"name": tc.name, "arguments": json.dumps(tc.arguments, ensure_ascii=False)}}
                        for tc in m.tool_calls
                    ],
                })
            elif m.role == "tool":
                out.append({"role": "tool", "tool_call_id": m.tool_call_id, "content": m.content})
            else:
                out.append({"role": m.role, "content": m.content})
        return out

    async def complete(self, messages, model=None, tools=None, stream=True):
        headers = {"Authorization": f"Bearer {self.api_key}"}

        async def run(name):
            payload: dict[str, Any] = {"model": name, "messages": self.wire(messages), "stream": True}
            if tools:
                payload["tools"] = [{"type": "function", "function": t} for t in tools]
            calls: dict[int, dict] = {}
            async for data in self._sse(self.url, payload, headers):
                if data.get("error"):
                    raise LLMError(self.provider, str(data["error"])[:300], 500)
                choice = (data.get("choices") or [None])[0]
                if not choice:
                    continue
                delta = choice.get("delta") or {}
                for tc in delta.get("tool_calls") or []:
                    acc = calls.setdefault(tc.get("index", 0), {"id": "", "name": "", "arguments": ""})
                    fn = tc.get("function") or {}
                    acc["id"] = tc.get("id") or acc["id"]
                    acc["name"] += fn.get("name") or ""
                    acc["arguments"] += fn.get("arguments") or ""
                if delta.get("content"):
                    yield CompletionChunk(delta=delta["content"])
            if calls:
                yield CompletionChunk(tool_calls=[
                    ToolCall(id=c["id"] or f"call_{uuid.uuid4().hex[:12]}", name=c["name"], arguments=_args(c["arguments"]))
                    for c in calls.values() if c["name"]
                ])
            yield CompletionChunk(done=True)

        async for chunk in self._with_model_fallback(run, model):
            yield chunk


class OpenAIAdapter(_OpenAICompatible):
    provider = "openai"
    url = "https://api.openai.com/v1/chat/completions"

    def __init__(self, api_key: str | None = None, model: str | None = None) -> None:
        self.api_key = api_key if api_key is not None else settings.OPENAI_API_KEY
        if not self.api_key:
            raise RuntimeError("OPENAI_API_KEY not set")
        self.model = model or settings.OPENAI_MODEL

    def fallback_models(self) -> list[str]:
        return [self.model, settings.OPENAI_MODEL]

    async def list_models(self) -> list[str]:
        return [self.model]


class GroqAdapter(_OpenAICompatible):
    provider = "groq"
    url = "https://api.groq.com/openai/v1/chat/completions"

    def __init__(self, api_key: str | None = None, model: str | None = None) -> None:
        self.api_key = api_key if api_key is not None else settings.GROQ_API_KEY
        if not self.api_key:
            raise RuntimeError("GROQ_API_KEY not set")
        self.model = model or settings.GROQ_MODEL

    def fallback_models(self) -> list[str]:
        return [self.model, settings.GROQ_MODEL, "openai/gpt-oss-120b", "openai/gpt-oss-20b"]

    async def list_models(self) -> list[str]:
        return ["openai/gpt-oss-120b", "openai/gpt-oss-20b"]


class AnthropicAdapter(LLMAdapter):
    provider = "anthropic"

    def __init__(self, api_key: str | None = None, model: str | None = None) -> None:
        self.api_key = api_key if api_key is not None else settings.ANTHROPIC_API_KEY
        if not self.api_key:
            raise RuntimeError("ANTHROPIC_API_KEY not set")
        self.model = model or settings.ANTHROPIC_MODEL

    def fallback_models(self) -> list[str]:
        return [self.model, settings.ANTHROPIC_MODEL]

    async def list_models(self) -> list[str]:
        return [self.model]

    @staticmethod
    def wire(messages: list[Message]) -> list[dict]:
        out: list[dict] = []
        for m in messages:
            if m.role == "system":
                continue
            if m.role == "assistant":
                role = "assistant"
                blocks: list[dict] = [{"type": "text", "text": m.content}] if m.content else []
                blocks += [{"type": "tool_use", "id": tc.id, "name": tc.name, "input": tc.arguments} for tc in m.tool_calls or []]
            elif m.role == "tool":
                role, blocks = "user", [{"type": "tool_result", "tool_use_id": m.tool_call_id, "content": m.content}]
            else:
                role, blocks = "user", [{"type": "text", "text": m.content}]
            if not blocks:
                continue
            if out and out[-1]["role"] == role:  # all results of one step belong in one message
                out[-1]["content"] += blocks
            else:
                out.append({"role": role, "content": blocks})
        return out

    async def complete(self, messages, model=None, tools=None, stream=True):
        headers = {"x-api-key": self.api_key, "anthropic-version": "2023-06-01"}

        async def run(name):
            payload: dict[str, Any] = {"model": name, "max_tokens": MAX_OUTPUT_TOKENS, "messages": self.wire(messages), "stream": True}
            system = _system_text(messages)
            if system:
                payload["system"] = system
            if tools:
                payload["tools"] = [
                    {"name": t["name"], "description": t.get("description", ""),
                     "input_schema": t.get("parameters") or {"type": "object", "properties": {}}}
                    for t in tools
                ]
            blocks: dict[int, dict] = {}
            async for data in self._sse("https://api.anthropic.com/v1/messages", payload, headers):
                kind = data.get("type")
                if kind == "error":
                    raise LLMError(self.provider, str(data.get("error"))[:300], 500)
                if kind == "content_block_start" and (data.get("content_block") or {}).get("type") == "tool_use":
                    cb = data["content_block"]
                    blocks[data["index"]] = {"id": cb["id"], "name": cb["name"], "json": ""}
                elif kind == "content_block_delta":
                    d = data.get("delta") or {}
                    if d.get("type") == "input_json_delta" and data["index"] in blocks:
                        blocks[data["index"]]["json"] += d.get("partial_json", "")
                    elif d.get("type") == "text_delta" and d.get("text"):
                        yield CompletionChunk(delta=d["text"])
            if blocks:
                yield CompletionChunk(tool_calls=[ToolCall(id=b["id"], name=b["name"], arguments=_args(b["json"])) for b in blocks.values()])
            yield CompletionChunk(done=True)

        async for chunk in self._with_model_fallback(run, model):
            yield chunk


class GeminiAdapter(LLMAdapter):
    provider = "gemini"

    def __init__(self, api_key: str | None = None, model: str | None = None) -> None:
        self.api_key = api_key if api_key is not None else settings.GEMINI_API_KEY
        if not self.api_key:
            raise RuntimeError("GEMINI_API_KEY not set")
        self.model = model or settings.GEMINI_MODEL

    def fallback_models(self) -> list[str]:
        return [self.model, settings.GEMINI_MODEL]

    async def list_models(self) -> list[str]:
        return [self.model]

    @staticmethod
    def wire(messages: list[Message]) -> list[dict]:
        out: list[dict] = []
        for m in messages:
            if m.role == "system":
                continue
            if m.role == "assistant":
                role = "model"
                parts: list[dict] = [{"text": m.content}] if m.content else []
                parts += [{"functionCall": {"name": tc.name, "args": tc.arguments}, **tc.extra} for tc in m.tool_calls or []]
            elif m.role == "tool":
                role, parts = "user", [{"functionResponse": {"name": m.name or "tool", "response": {"result": m.content}}}]
            else:
                role, parts = "user", [{"text": m.content}]
            if not parts:
                continue
            if out and out[-1]["role"] == role:
                out[-1]["parts"] += parts
            else:
                out.append({"role": role, "parts": parts})
        return out

    async def complete(self, messages, model=None, tools=None, stream=True):
        # Key in a header, never in the URL: httpx logs full URLs
        headers = {"x-goog-api-key": self.api_key}

        async def run(name):
            payload: dict[str, Any] = {"contents": self.wire(messages)}
            system = _system_text(messages)
            if system:
                payload["system_instruction"] = {"parts": [{"text": system}]}
            if tools:
                payload["tools"] = [{"function_declarations": tools}]
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{name}:streamGenerateContent?alt=sse"
            calls: list[ToolCall] = []
            async for data in self._sse(url, payload, headers):
                if data.get("error"):
                    raise LLMError(self.provider, str(data["error"])[:300], 500)
                candidate = (data.get("candidates") or [{}])[0]
                for part in (candidate.get("content") or {}).get("parts") or []:
                    fc = part.get("functionCall")
                    if fc:
                        extra = {"thoughtSignature": part["thoughtSignature"]} if part.get("thoughtSignature") else {}
                        calls.append(ToolCall(id=f"call_{uuid.uuid4().hex[:12]}", name=fc["name"], arguments=_args(fc.get("args")), extra=extra))
                    elif part.get("text") and not part.get("thought"):
                        yield CompletionChunk(delta=part["text"])
            if calls:
                yield CompletionChunk(tool_calls=calls)
            yield CompletionChunk(done=True)

        async for chunk in self._with_model_fallback(run, model):
            yield chunk


_ADAPTERS: dict[str, type[LLMAdapter]] = {
    "groq": GroqAdapter, "gemini": GeminiAdapter, "openai": OpenAIAdapter, "anthropic": AnthropicAdapter,
}


def configured_providers() -> dict[str, bool]:
    """Which providers this server has a usable key for."""
    def ok(key: str | None) -> bool:
        return bool(key) and "your-" not in key

    return {
        "groq": ok(settings.GROQ_API_KEY), "gemini": ok(settings.GEMINI_API_KEY),
        "openai": ok(settings.OPENAI_API_KEY), "anthropic": ok(settings.ANTHROPIC_API_KEY),
        "ollama": settings.LLM_PROVIDER == "ollama",
    }


def _provider_from_key(key: str) -> str | None:
    for prefix, provider in (("gsk_", "groq"), ("AIza", "gemini"), ("sk-ant-", "anthropic"), ("sk-", "openai")):
        if key.startswith(prefix):
            return provider
    return None


def _provider_from_model(model: str) -> str | None:
    m = model.lower()
    if "gpt-oss" in m or "llama" in m or "mixtral" in m or "qwen" in m:
        return "groq"
    if "gemini" in m:
        return "gemini"
    if "claude" in m:
        return "anthropic"
    if m.startswith(("gpt", "o1", "o3", "o4")):
        return "openai"
    return None


def get_adapter(provider: str | None = None, api_key: str | None = None, model: str | None = None) -> LLMAdapter:
    """Pick a provider. With the user's own key: exactly that provider, nothing else.

    Otherwise the requested provider if this server has a key for it, then any provider it does
    have a key for, then local Ollama.
    """
    if api_key:
        name = _provider_from_key(api_key) or provider or settings.LLM_PROVIDER
        if name in _ADAPTERS:
            return _ADAPTERS[name](api_key=api_key, model=model)  # type: ignore[call-arg]
        return OllamaAdapter()

    have = configured_providers()
    if not provider and model:
        guess = _provider_from_model(model)
        provider = guess if guess and have.get(guess) else None
    provider = provider or settings.LLM_PROVIDER
    if provider in _ADAPTERS and have[provider]:
        return _ADAPTERS[provider](model=model)  # type: ignore[call-arg]
    if provider != "ollama":
        for name in ("groq", "gemini", "openai", "anthropic"):
            if have[name]:
                return _ADAPTERS[name]()  # that provider's own default model, not the one asked for
    return OllamaAdapter()
