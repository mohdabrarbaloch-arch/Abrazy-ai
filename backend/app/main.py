"""FastAPI application entrypoint.

Wires security (CORS + helmet-style headers), rate limiting, REST routers,
WebSocket live status, and the scheduler. The agent engine runs locally via
Ollama by default (no keys required); swap LLM_PROVIDER=openai|anthropic for prod.
"""
from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.deps import rate_limiter
from app.api.routes import abrazy_studio, actions, agents, auth, automations, billing, conversations, feed, integrations, keys_webhooks, mcp, memory, tasks
from app.core.config import check_security_settings, is_local_env, settings
from app.core.db import init_db
from app.realtime.ws import router as ws_router

logging.basicConfig(level=settings.LOG_LEVEL)
log = logging.getLogger("api")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan: startup and shutdown hooks."""
    # Startup
    log.info("🚀 Starting Abrazy.ai API with MCP Support...")
    problems = check_security_settings(settings)
    if problems:
        if not is_local_env(settings):
            # Audit S16: never run a real deployment with a guessable signing key.
            raise RuntimeError("Unsafe configuration: " + "; ".join(problems))
        log.warning("Unsafe configuration (allowed only in local development): %s", "; ".join(problems))
    await init_db()
    log.info("✅ Database initialized")
    from app.agents.catalog import sync_catalog

    await sync_catalog()
    
    scheduler_task = None
    if settings.SCHEDULER_ENABLED and settings.ENVIRONMENT != "test":
        from app.workers.scheduler import run_forever

        scheduler_task = asyncio.create_task(run_forever())
        log.info("✅ Scheduler started")

    yield

    # Shutdown
    log.info("🛑 Shutting down Abrazy.ai API...")
    if scheduler_task:
        scheduler_task.cancel()
    from app.workers.jobs import stop_inline_jobs

    await stop_inline_jobs()
    from app.mcp.client import shutdown_mcp_client

    await shutdown_mcp_client()


app = FastAPI(title=settings.APP_NAME, version="1.0.0", lifespan=lifespan)

# --- Security headers (helmet-like) ---
@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["X-XSS-Protection"] = "1; mode=block"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Strict-Transport-Security"] = "max-age=63072000; includeSubDomains"
    response.headers["Content-Security-Policy"] = "default-src 'self'; img-src 'self' data: https:; connect-src 'self' ws: wss:"
    return response


@app.middleware("http")
async def rate_limit_middleware(request: Request, call_next):
    # Return 429 directly: an HTTPException raised inside middleware becomes a 500 (audit F2).
    if request.url.path.startswith("/api") and request.method != "OPTIONS":
        retry_after = await rate_limiter.hit(request)
        if retry_after is not None:
            return JSONResponse(status_code=429, content={"detail": "Rate limit exceeded"},
                                headers={"Retry-After": str(retry_after)})
    return await call_next(request)


# --- CORS (added last so it wraps everything, including 429 responses) ---
_origins = settings.CORS_ORIGINS
if isinstance(_origins, str):  # "a,b" from an env var must not become a substring check (audit F21)
    _origins = [o.strip() for o in _origins.split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health", tags=["meta"])
async def health():
    return {"status": "ok", "environment": settings.ENVIRONMENT, "llm_provider": settings.LLM_PROVIDER}


@app.get("/", tags=["meta"])
async def root():
    """Root endpoint - API information"""
    return {
        "status": "online",
        "app": "Abrazy.ai",
        "version": "1.0.0",
        "docs": "/docs",
        "health": "/api/health",
        "endpoints": {
            "auth": "/api/auth/*",
            "agents": "/api/agents/*",
            "tasks": "/api/tasks/*",
            "memory": "/api/memory/*",
            "integrations": "/api/integrations/*",
        }
    }


@app.get("/api/models", tags=["meta"])
async def models():
    """Models this server can offer. `available` means it works without the user's own key."""
    from app.agents.llm import configured_providers

    have = configured_providers()
    rows = [
        ("groq", settings.GROQ_MODEL, "Groq"), ("gemini", settings.GEMINI_MODEL, "Google Gemini"),
        ("openai", settings.OPENAI_MODEL, "OpenAI"), ("anthropic", settings.ANTHROPIC_MODEL, "Anthropic Claude"),
        ("ollama", settings.OLLAMA_MODEL, "Local Ollama"),
    ]
    items = [{"id": m, "name": f"{label}: {m}", "provider": p, "available": have[p]} for p, m, label in rows]
    default = next((i for i in items if i["available"]), items[-1])
    return {"default": default["id"], "default_provider": default["provider"], "models": items}


app.include_router(auth.router, prefix="/api")
app.include_router(agents.router, prefix="/api")
app.include_router(conversations.router, prefix="/api")
app.include_router(tasks.router, prefix="/api")
app.include_router(integrations.router, prefix="/api")
app.include_router(actions.router, prefix="/api")
app.include_router(keys_webhooks.router, prefix="/api")
app.include_router(billing.router, prefix="/api")
app.include_router(memory.router, prefix="/api/memory", tags=["memory"])  # 🧠 Memory Graph
app.include_router(abrazy_studio.router, prefix="/api")  # 🎯 Abrazy Studio
app.include_router(automations.router, prefix="/api")  # ⚡ Automations
app.include_router(feed.router, prefix="/api")  # 📰 Feed
app.include_router(mcp.router, prefix="/api")  # 🔌 MCP Tools
app.include_router(ws_router)


@app.exception_handler(Exception)
async def unhandled(request: Request, exc: Exception):
    log.exception("unhandled error: %s", exc)
    return JSONResponse(status_code=500, content={"detail": "Internal server error"})
