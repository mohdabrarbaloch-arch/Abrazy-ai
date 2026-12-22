"""Tool registry with real live tools.

Included tools:
1. web_search: Live web search via ddgs, with httpx fallback (DuckDuckGo Instant Answer + Wikipedia API)
2. image_generate: Real image generation via Pollinations.ai with direct markdown and artifact payload
3. read_url: Live webpage scraper & reader using Jina Reader (r.jina.ai) with fallback direct HTML text extraction
4. send_email, post_slack, notion_write, github_*: the user's connected apps. Anything that sends
   or creates something is proposed first and runs only after the user approves it.
"""
from __future__ import annotations

import abc
import asyncio
import json
import logging
import random
import re
import urllib.parse
from typing import Any, Callable

import httpx

logger = logging.getLogger(__name__)


class Tool(abc.ABC):
    name: str
    description: str
    parameters: dict

    @abc.abstractmethod
    async def run(self, args: dict, *, user_id: str = "user", db: Any = None) -> str:
        """Execute the tool."""

    def schema(self) -> dict:
        return {
            "name": self.name,
            "description": self.description,
            "parameters": self.parameters,
        }


def _search_web(query: str) -> list[dict]:
    from ddgs import DDGS

    return list(DDGS(timeout=8).text(query, max_results=5) or [])


class WebSearchTool(Tool):
    name = "web_search"
    description = (
        "Search the live public web for up-to-date information, facts, news, documentation, "
        "or current statistics. Returns a list of real search results with titles, URLs, and snippets."
    )
    parameters = {
        "type": "object",
        "properties": {
            "query": {"type": "string", "description": "The search query keywords to look up"}
        },
        "required": ["query"],
    }

    async def run(self, args: dict, *, user_id: str = "user", db: Any = None) -> str:
        query = args.get("query", "").strip()
        if not query:
            return json.dumps({"ok": False, "error": "Search query cannot be empty"}, ensure_ascii=False)

        results: list[dict[str, str]] = []

        # 1. Real web results. The library blocks, so it runs in a thread: one user's search must
        # not freeze everyone else's requests.
        try:
            for item in await asyncio.wait_for(asyncio.to_thread(_search_web, query), timeout=20):
                results.append({"title": item.get("title", ""), "url": item.get("href", ""), "snippet": item.get("body", "")})
        except Exception as e:
            logger.warning("web search failed, trying the encyclopedia sources: %s", e)

        # 2. Fallback: DuckDuckGo Instant Answer API
        if not results:
            try:
                async with httpx.AsyncClient(timeout=10.0, follow_redirects=True) as client:
                    resp = await client.get(
                        "https://api.duckduckgo.com/",
                        params={"q": query, "format": "json", "no_html": "1", "skip_disambig": "1"},
                    )
                    if resp.status_code == 200:
                        data = resp.json()
                        abstract = data.get("AbstractText")
                        source_url = data.get("AbstractURL")
                        if abstract:
                            results.append({
                                "title": data.get("Heading") or query,
                                "url": source_url or "https://duckduckgo.com",
                                "snippet": abstract,
                            })
                        for topic in data.get("RelatedTopics", [])[:4]:
                            if isinstance(topic, dict) and "Text" in topic:
                                results.append({
                                    "title": topic.get("FirstURL", "").split("/")[-1].replace("_", " ") or "Topic",
                                    "url": topic.get("FirstURL", ""),
                                    "snippet": topic.get("Text", ""),
                                })
            except Exception as e:
                logger.warning("DuckDuckGo instant answer fallback failed: %s", e)

        # 3. Fallback: Wikipedia OpenSearch API
        if not results:
            try:
                async with httpx.AsyncClient(timeout=10.0, follow_redirects=True) as client:
                    resp = await client.get(
                        "https://en.wikipedia.org/w/api.php",
                        params={
                            "action": "opensearch",
                            "search": query,
                            "limit": 4,
                            "namespace": 0,
                            "format": "json",
                        },
                    )
                    if resp.status_code == 200:
                        data = resp.json()
                        if len(data) >= 4:
                            for title, desc, url in zip(data[1], data[2], data[3]):
                                results.append({
                                    "title": title,
                                    "url": url,
                                    "snippet": desc or title,
                                })
            except Exception as e:
                logger.warning("Wikipedia API fallback failed: %s", e)

        if not results:
            return json.dumps({
                "ok": False,
                "query": query,
                "message": f"No live search results found for '{query}'.",
            }, ensure_ascii=False)

        return json.dumps({
            "ok": True,
            "query": query,
            "results": results,
            "count": len(results),
        }, ensure_ascii=False)


class ImageGenTool(Tool):
    name = "image_generate"
    description = (
        "Generate a real, high-quality image from a descriptive prompt using Pollinations AI. "
        "Returns direct image URL, markdown preview syntax, and artifact metadata."
    )
    parameters = {
        "type": "object",
        "properties": {
            "prompt": {"type": "string", "description": "Detailed text description of the image to generate"},
            "width": {"type": "integer", "description": "Image width in pixels (default 1024)", "default": 1024},
            "height": {"type": "integer", "description": "Image height in pixels (default 1024)", "default": 1024},
        },
        "required": ["prompt"],
    }

    async def run(self, args: dict, *, user_id: str = "user", db: Any = None) -> str:
        prompt = args.get("prompt", "").strip()
        if not prompt:
            return json.dumps({"ok": False, "error": "Prompt cannot be empty"}, ensure_ascii=False)

        def _dim(v) -> int:
            try:
                return max(64, min(2048, int(v)))
            except (TypeError, ValueError):
                return 1024

        width = _dim(args.get("width") or 1024)
        height = _dim(args.get("height") or 1024)
        prompt = prompt[:1000]
        seed = random.randint(10000, 999999)
        encoded_prompt = urllib.parse.quote(prompt)

        # Pollinations.ai free public endpoint
        image_url = f"https://image.pollinations.ai/prompt/{encoded_prompt}?width={width}&height={height}&seed={seed}&nologo=true"
        markdown_syntax = f"![{prompt}]({image_url})"

        return json.dumps({
            "ok": True,
            "prompt": prompt,
            "image_url": image_url,
            "markdown": markdown_syntax,
            "artifact": {
                "type": "image",
                "title": prompt,
                "url": image_url,
                "width": width,
                "height": height,
            },
        }, ensure_ascii=False)


class ReadUrlTool(Tool):
    name = "read_url"
    description = (
        "Read, fetch, and extract readable text/markdown from any live webpage or article URL. "
        "Useful for summarizing articles, reading documentation, and analyzing shared links."
    )
    parameters = {
        "type": "object",
        "properties": {
            "url": {"type": "string", "description": "The web URL to fetch and read (e.g. https://example.com)"}
        },
        "required": ["url"],
    }

    async def run(self, args: dict, *, user_id: str = "user", db: Any = None) -> str:
        url = args.get("url", "").strip()
        if not url:
            return json.dumps({"ok": False, "error": "URL cannot be empty"}, ensure_ascii=False)

        if not url.startswith("http://") and not url.startswith("https://"):
            url = f"https://{url}"

        # SSRF guard: refuse private, loopback, link-local and metadata addresses before any fetch
        # (also before sending the URL to the Jina reader, so internal URLs never leave the server).
        from app.agents.safe_fetch import BlockedURL, check_url, fetch_public

        try:
            await check_url(url)
        except BlockedURL as e:
            return json.dumps({"ok": False, "url": url, "error": f"URL not allowed: {e}"}, ensure_ascii=False)

        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
            "Accept": "text/html,application/xhtml+xml,text/plain",
        }

        content_text = ""
        # 1. Primary: Jina Reader (r.jina.ai)
        try:
            jina_url = f"https://r.jina.ai/{url}"
            async with httpx.AsyncClient(timeout=14.0, follow_redirects=False) as client:
                resp = await client.get(jina_url, headers=headers)
                if resp.status_code == 200 and len(resp.text.strip()) > 40:
                    content_text = resp.text.strip()[:200_000]
        except Exception as e:
            logger.warning("Jina Reader call failed, falling back to direct fetch: %s", e)

        # 2. Fallback: Direct HTTP GET and clean HTML
        if not content_text:
            try:
                resp = await fetch_public(url, headers=headers)
                if resp.status_code == 200:
                    raw_html = resp.text
                    cleaned = re.sub(r"<(script|style).*?</\1>", " ", raw_html, flags=re.DOTALL | re.IGNORECASE)
                    cleaned = re.sub(r"<[^>]+>", " ", cleaned)
                    cleaned = re.sub(r"\s+", " ", cleaned).strip()
                    content_text = cleaned
            except Exception as e:
                return json.dumps({
                    "ok": False,
                    "url": url,
                    "error": f"Failed to retrieve URL: {str(e)}",
                }, ensure_ascii=False)

        if not content_text:
            return json.dumps({
                "ok": False,
                "url": url,
                "error": "No readable content could be extracted from this URL.",
            }, ensure_ascii=False)

        # Truncate to reasonable context size
        truncated = content_text[:4000]
        if len(content_text) > 4000:
            truncated += "\n\n... [Content truncated for agent context length]"

        return json.dumps({
            "ok": True,
            "url": url,
            "content": truncated,
            "total_length": len(content_text),
        }, ensure_ascii=False)


class ScrapeUrlTool(ReadUrlTool):
    """Alias for read_url."""
    name = "scrape_url"


class OutboundTool(Tool):
    """A tool that changes something outside Abrazy.

    `run` (what the agent can call) only proposes the action. `execute` does it, and is called
    from the approval endpoint after the user has pressed Approve.
    """

    provider: str

    def clean(self, args: dict) -> dict:
        """Validate and normalise. Raises IntegrationError with a message for the user."""
        raise NotImplementedError

    def summary(self, args: dict) -> str:
        raise NotImplementedError

    async def execute(self, user_id: str, args: dict) -> dict:
        raise NotImplementedError

    async def run(self, args: dict, *, user_id: str = "user", db: Any = None) -> str:
        from app.services import actions, integrations

        try:
            if self.name not in await integrations.enabled_tools(user_id):
                name = integrations.PROVIDERS[self.provider].name
                raise integrations.IntegrationError(f"{name} is not connected. The user can connect it under Connectors.")
            cleaned = self.clean(args)
        except integrations.IntegrationError as e:
            return json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False)
        action = await actions.propose(user_id, self.name, cleaned, self.summary(cleaned))
        return json.dumps({
            "ok": True,
            "sent": False,
            "status": "waiting_for_approval",
            "note": "NOT done yet. Tell the user it is ready and that they must press Approve. Never say it was sent.",
            "artifact": {"type": "action", "action_id": action.id, "tool": self.name,
                         "title": action.summary, "args": cleaned},
        }, ensure_ascii=False)


def _object(required: list[str], **props: str) -> dict:
    return {"type": "object", "properties": {k: {"type": "string", "description": v} for k, v in props.items()},
            "required": required}


class EmailTool(OutboundTool):
    name = "send_email"
    provider = "gmail"
    description = "Prepare an email from the user's Gmail account. It is sent after the user approves it."
    parameters = _object(["to", "subject", "body"], to="Recipient email address", subject="Subject line", body="Plain-text body")

    def clean(self, args: dict) -> dict:
        from app.services.integrations import clean_email
        return clean_email(args)

    def summary(self, args: dict) -> str:
        return f"Email to {args['to']}: {args['subject']}"

    async def execute(self, user_id: str, args: dict) -> dict:
        from app.services.integrations import send_email
        return await send_email(user_id, args)


class SlackTool(OutboundTool):
    name = "post_slack"
    provider = "slack"
    description = "Prepare a Slack message. It is posted after the user approves it."
    parameters = _object(["channel", "text"], channel="Channel name or ID, e.g. #general", text="Message text")

    def clean(self, args: dict) -> dict:
        from app.services.integrations import clean_slack
        return clean_slack(args)

    def summary(self, args: dict) -> str:
        return f"Slack message to {args['channel']}"

    async def execute(self, user_id: str, args: dict) -> dict:
        from app.services.integrations import post_slack
        return await post_slack(user_id, args)


class NotionTool(OutboundTool):
    name = "notion_write"
    provider = "notion"
    description = "Prepare a new Notion page. It is created after the user approves it."
    parameters = _object(["title"], title="Page title", content="Page text; blank lines separate paragraphs")

    def clean(self, args: dict) -> dict:
        from app.services.integrations import clean_notion
        return clean_notion(args)

    def summary(self, args: dict) -> str:
        return f"Notion page: {args['title']}"

    async def execute(self, user_id: str, args: dict) -> dict:
        from app.services.integrations import notion_write
        return await notion_write(user_id, args)


class GitHubCreateIssueTool(OutboundTool):
    name = "github_create_issue"
    provider = "github"
    description = "Prepare a new GitHub issue. It is created after the user approves it."
    parameters = _object(["repo", "title"], repo="Repository as owner/name", title="Issue title", body="Issue text (Markdown)")

    def clean(self, args: dict) -> dict:
        from app.services.integrations import clean_issue
        return clean_issue(args)

    def summary(self, args: dict) -> str:
        return f"GitHub issue in {args['repo']}: {args['title']}"

    async def execute(self, user_id: str, args: dict) -> dict:
        from app.services.integrations import github_create_issue
        return await github_create_issue(user_id, args)


class GitHubListIssuesTool(Tool):
    name = "github_list_issues"
    description = "List open issues in one of the user's GitHub repositories."
    parameters = _object(["repo"], repo="Repository as owner/name")

    async def run(self, args: dict, *, user_id: str = "user", db: Any = None) -> str:
        from app.services import integrations

        try:
            if self.name not in await integrations.enabled_tools(user_id):
                raise integrations.IntegrationError("GitHub is not connected. The user can connect it under Connectors.")
            return json.dumps({"ok": True, **await integrations.github_list_issues(user_id, args)}, ensure_ascii=False)
        except integrations.IntegrationError as e:
            return json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False)


# What an agent can use when it has no tool list of its own
DEFAULT_TOOLS = ("web_search", "read_url", "image_generate")


async def tools_for(agent_tools: list[str] | None, user_id: str) -> list[str]:
    """The exact tools one agent run may use: the agent's own list (or the defaults), plus the
    apps this user has connected and left switched on."""
    from app.services.integrations import PROVIDERS, enabled_tools

    app_tools = {t for p in PROVIDERS.values() for t in p.tools}
    base = [t for t in (agent_tools or DEFAULT_TOOLS) if t in _REGISTRY and t not in app_tools]
    if agent_tools and not base:
        base = list(DEFAULT_TOOLS)  # older agents list tools that never existed
    return list(dict.fromkeys(base + sorted(await enabled_tools(user_id))))


_REGISTRY: dict[str, Tool] = {}


def register(tool: Tool) -> None:
    _REGISTRY[tool.name] = tool


def get_tool(name: str) -> Tool | None:
    return _REGISTRY.get(name)


def all_tools() -> list[Tool]:
    return list(_REGISTRY.values())


def tool_schemas(names: list[str] | None = None) -> list[dict]:
    tools = all_tools() if names is None else [t for t in all_tools() if t.name in names]
    return [t.schema() for t in tools]


def _init() -> None:
    for t in (
        WebSearchTool(),
        ImageGenTool(),
        ReadUrlTool(),
        ScrapeUrlTool(),
        EmailTool(),
        SlackTool(),
        NotionTool(),
        GitHubCreateIssueTool(),
        GitHubListIssuesTool(),
    ):
        register(t)


_init()
