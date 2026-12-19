# Abrazy AI — Local-First AI Agent Platform

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![CI](https://github.com/mohdabrarbaloch-arch/Abrazy-ai/actions/workflows/ci.yml/badge.svg)](https://github.com/mohdabrarbaloch-arch/Abrazy-ai/actions/workflows/ci.yml)
[![FastAPI](https://img.shields.io/badge/Backend-FastAPI-009688.svg)](https://fastapi.tiangolo.com)
[![Next.js](https://img.shields.io/badge/Frontend-Next.js_14-black.svg)](https://nextjs.org)
[![Python](https://img.shields.io/badge/Python-3.11-3776AB.svg)](https://www.python.org)

Create AI agents, give them tasks across your tools (web, email, Slack, Notion, images),
schedule automations with cron, and connect services via OAuth or MCP. Inspired by
[abrazy.ai](https://abrazy.ai/).

> **Local-first by default.** The default LLM provider is **Ollama** — no API key, no cloud.
> Switch with one env var: `LLM_PROVIDER=ollama | openai | anthropic | groq | gemini`.

---

## Features

| Area | What you get |
|---|---|
| **Agents** | Create agents with their own instructions and tools; an orchestrator runs the tool-calling loop |
| **Built-in tools** | `web_search`, `read_url`, `scrape_url`, `image_generate`, `send_email`, `post_slack`, `notion_write` |
| **Chat** | Conversations with real-time updates over WebSockets |
| **Automations** | Cron-scheduled agent runs (APScheduler / Celery) |
| **Memory graph** | Long-term memory visualised as a graph (`/api/memory`) |
| **Feed & Studio** | Activity feed and "Abrazy Studio" endpoints |
| **MCP** | Built-in MCP client + server (`backend/mcp_server.py`) so agents can use external tools |
| **Auth** | Email/password, Google/GitHub/Microsoft OAuth, magic links (NextAuth on the frontend, JWT on the API) |
| **Security** | Rate limiting, CORS, security headers, hashed passwords (bcrypt), API keys + webhooks |
| **Billing** | Optional Stripe integration (`BILLING_ENABLED`) |

## Architecture

```
┌──────────────┐   REST + WebSocket   ┌────────────────────┐
│  Next.js 14  │ ───────────────────▶ │  FastAPI backend   │
│  (frontend/) │                      │  (backend/app)     │
└──────────────┘                      └─────────┬──────────┘
                                                │
        ┌───────────────┬───────────────┬───────┴────────┬──────────────┐
        ▼               ▼               ▼                ▼              ▼
   PostgreSQL        Redis        LLM provider        MCP servers   Integrations
 (SQLAlchemy +    (Celery broker)  (Ollama / OpenAI /               (Gmail, Slack,
   Alembic)                        Anthropic / Groq /                Notion, GitHub)
                                   Gemini)
```

```
backend/app/
  agents/      orchestrator + tool registry (tools.py)
  api/routes/  auth, agents, conversations, tasks, automations, memory, feed, mcp, billing ...
  core/        config, db, security
  mcp/         MCP client/server
  realtime/    WebSocket hub
  workers/     scheduler + Celery tasks
frontend/      Next.js app (chat, dashboard, automations, memory, discover, settings)
```

## Quick start

### 1. Backend

```bash
cd backend
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp ../.env.example .env                                # then edit values (see below)
alembic upgrade head
uvicorn app.main:app --reload --port 8000
```

API docs: <http://localhost:8000/docs> · Health check: <http://localhost:8000/api/health>

### 2. Frontend

```bash
cd frontend
cp .env.example .env.local
npm install
npm run dev
```

Open <http://localhost:3000>.

### 3. LLM provider

- **Offline (default):** install [Ollama](https://ollama.com), `ollama pull llama3.1`, keep `LLM_PROVIDER=ollama`.
- **Cloud:** set `LLM_PROVIDER` to `groq`, `gemini`, `openai` or `anthropic` and add the matching `*_API_KEY`.

### 4. Background workers (optional)

```bash
cd backend
celery -A app.workers.celery_app worker --loglevel=info
```

## Environment variables

Copy `.env.example` and fill it in. The important ones:

| Variable | Purpose |
|---|---|
| `SECRET_KEY` | JWT signing key — generate with `python -c "import secrets; print(secrets.token_hex(32))"` |
| `DATABASE_URL` | PostgreSQL URL (Neon works well); local default is used if unset |
| `REDIS_URL` | Celery broker / rate limiting (Upstash free tier works) |
| `LLM_PROVIDER` + key | Which model backend to use |
| `CORS_ORIGINS` | Allowed frontend origins |

> Never commit a real `.env`. Only `.env.example` belongs in git.

## Running the tests

```bash
cd backend
pytest
```

Tests cover agents, the REST API and security (see `backend/tests/`). They also run on every push via GitHub Actions.

## Deployment

- **Backend:** Render blueprint included (`render.yaml`) — also fine for Railway, Fly or any ASGI host.
- **Frontend:** Vercel (`vercel.json`) — set `NEXT_PUBLIC_API_URL` to the backend URL.
- **Workers:** run the Celery command above as a separate service.

**Status:** not deployed yet. Deploy the backend first, then import the repo on Vercel with the env vars
from `.env.example`.

## Roadmap

- [ ] Live demo deployment (Render + Vercel)
- [ ] Screenshots / demo GIF in this README
- [ ] Frontend tests
- [ ] More integrations (Calendar, Drive)

## License

[MIT](LICENSE) © 2026 Abrar Baloch
