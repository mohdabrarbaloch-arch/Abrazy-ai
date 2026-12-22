# Abrazy AI

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![CI](https://github.com/mohdabrarbaloch-arch/Abrazy-ai/actions/workflows/ci.yml/badge.svg)](https://github.com/mohdabrarbaloch-arch/Abrazy-ai/actions/workflows/ci.yml)
[![FastAPI](https://img.shields.io/badge/Backend-FastAPI-009688.svg)](https://fastapi.tiangolo.com)
[![Next.js](https://img.shields.io/badge/Frontend-Next.js_15-black.svg)](https://nextjs.org)
[![Python](https://img.shields.io/badge/Python-3.11-3776AB.svg)](https://www.python.org)

Chat with specialist AI agents, let several of them work on one problem, connect your apps, and run
daily work on a schedule. Nothing is sent from your accounts until you press Approve.

Runs with a local model (Ollama) or a cloud one: `LLM_PROVIDER=ollama | groq | gemini | openai | anthropic`.

---

## Features

| Area | What works today |
|---|---|
| **Agents** | 35 ready-made agents and 5 teams (`backend/app/agents/catalog.py`), plus your own agents |
| **Chat** | Streaming answers, group chats where agents answer in turn, history, text file attachments, voice typing (Chrome, Edge) |
| **Tools** | Web search, reading web pages, images. Agents can use several in one answer |
| **Apps** | Gmail, Slack, Notion and GitHub. Agents prepare the action; you approve or reject it. Other apps are listed as "Coming soon" |
| **Automations** | Daily, weekly, every few hours or cron, in the user's time zone. Failures are shown with the reason |
| **Memory** | Notes from chats, used only when relevant. Users can see, add and delete them |
| **Login** | Email and password, Google, login links by email, log out on all devices |
| **For developers** | API keys, signed webhooks, MCP server (`backend/mcp_server.py`) |

Not finished: payments (plans exist, checkout does not), usage limits per plan, group chat with other people.

## Architecture

```
┌──────────────┐   REST + WebSocket   ┌────────────────────┐
│  Next.js 15  │ ───────────────────▶ │  FastAPI backend   │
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
  services/    chat, integrations, approvals, automations, memory
  workers/     scheduler + background jobs
frontend/      Next.js app (chat, discover, automations, memory, feed, settings)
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

- **Offline (default):** install [Ollama](https://ollama.com), `ollama pull gemma3:4b`, keep `LLM_PROVIDER=ollama`.
- **Cloud:** set `LLM_PROVIDER` to `groq`, `gemini`, `openai` or `anthropic` and add the matching `*_API_KEY`.

### 4. Background worker (optional)

The API runs automations and background jobs itself. For more traffic, start one or more workers;
the API notices them and hands the work over (both need the same `REDIS_URL` and `DATABASE_URL`):

```bash
cd backend
celery -A app.workers.tasks worker --loglevel=info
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
cd backend && pytest          # add DATABASE_URL=postgresql+psycopg://... to test on Postgres
cd frontend && npm run build  # also checks types
```

GitHub Actions runs the tests on SQLite and Postgres, checks that the migrations match the code, checks
frontend packages for known vulnerabilities, and builds the frontend.

## Changing the database

Edit `app/models.py`, then:

```bash
cd backend
alembic revision --autogenerate -m "what changed"   # read the file it makes before committing it
alembic upgrade head
```

## Deployment

1. **Backend (Render):** New, Blueprint, choose this repo. Fill in the secrets from `.env.example`.
   `alembic upgrade head` runs on every deploy.
2. **Frontend (Vercel):** import the repo and set **Root Directory** to `frontend`. Add `NEXT_PUBLIC_API_URL`
   (the backend URL) and, for Google login, `NEXT_PUBLIC_GOOGLE_CLIENT_ID`.
3. Put the Vercel URL into `FRONTEND_URL` and `CORS_ORIGINS` on Render.

Render's free plan sleeps after 15 minutes without visitors. Automations do not run while it sleeps; an overdue
one runs once when the server wakes. Use a paid instance if schedules matter.

**Gmail:** create a Google OAuth client with the redirect URL `<BACKEND_URL>/api/integrations/gmail/callback`.
Google must verify the app before people outside your test-user list can connect.

## License

[MIT](LICENSE) © 2026 Abrar Baloch
