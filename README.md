<div align="center">

# 🛍️ agent-service

**An AI customer-support agent that looks up orders, issues refunds safely, and answers policy questions with citations — streamed live to the browser.**

![Python](https://img.shields.io/badge/python-3.15-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-streaming%20SSE-009688?logo=fastapi&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-asyncpg-4169E1?logo=postgresql&logoColor=white)
![LLM](https://img.shields.io/badge/LLM-any%20OpenAI--compatible%20API-412991)
![Tests](https://img.shields.io/badge/tests-13%20passing-brightgreen)
![Code style](https://img.shields.io/badge/lint-ruff-D7FF64?logo=ruff&logoColor=black)

</div>

---

## ✨ What it does

Ask it *"Where is my order #1042, and what's your return policy?"* and the agent:

1. 🔎 calls `get_order` **and** `search_help_center` in parallel,
2. 📦 reads the real order from Postgres,
3. 📚 retrieves the relevant help-center article with hybrid search,
4. 💬 replies in the customer's language, citing its source:

> Your order #1042 has shipped and is expected on December 2, 2026. You can request a return within 30 calendar days of delivery for unused items in their original packaging **[doc-13]**.

## 🚀 Features

| | |
|---|---|
| 🤖 **Tool-calling agent loop** | Plans, calls tools (in parallel), reads results, answers. Step and token budgets hand off to a human instead of looping forever. |
| 💸 **Guard-railed refunds** | Small refunds auto-approve; larger ones wait for an admin. Over-refunds and duplicate pending refunds are blocked **in code and in the database**. |
| 📚 **Hybrid RAG** | BM25 keyword search + embedding search, fused with Reciprocal Rank Fusion. Embeddings are cached on disk, so restarts are free. |
| 🔁 **Provider fallback** | Primary LLM down or rate-limited? The gateway transparently retries on a fallback model. |
| ⚡ **Live streaming** | `/chat` streams Server-Sent Events (`tool_call`, `tool_result`, `answer`, `error`) so the UI shows what the agent is doing. |
| 🛡️ **Safe by default** | Tool output is treated as data, not instructions; customer emails are kept out of the model's context; failed turns roll back cleanly. |
| 🧪 **Tested without an API key** | A fake LLM replays scripted responses, so the whole suite runs offline in under a second. |

## 🏗️ Architecture

```mermaid
flowchart LR
    U[🧑 Customer<br/>chat page] -- POST /chat --> API[FastAPI<br/>SSE stream]
    A[🧑‍💼 Admin] -- X-Admin-Key --> API
    API --> AG[Agent loop]
    AG <--> GW[LLM gateway<br/>primary → fallback]
    GW <--> LLM[(Gemini / any<br/>OpenAI-compatible LLM)]
    AG --> T{Tools}
    T --> O[get_order<br/>find_orders_by_email]
    T --> R[request_refund]
    T --> S[search_help_center]
    T --> E[escalate_to_human]
    O & R --> DB[(PostgreSQL<br/>or in-memory)]
    S --> KB[Hybrid index<br/>BM25 + embeddings]
```

## ⚡ Quickstart

**Requirements:** [uv](https://docs.astral.sh/uv/), Python 3.15, and an API key for an OpenAI-compatible LLM (e.g. Gemini). Postgres is optional.

```bash
git clone https://github.com/<your-username>/agent-service.git
cd agent-service
uv sync
cp .env.example .env        # then fill in your keys
uv run python -m agent_service
```

Open **http://127.0.0.1:8000** and start chatting. 🎉

<details>
<summary><b>⚙️ Configuration (<code>.env</code>)</b></summary>

| Variable | Required | Description |
|---|:---:|---|
| `LLM_API_KEY` | ✅ | API key for your LLM provider |
| `LLM_MODEL` | ✅ | Chat model, e.g. `gemini-3.5-flash-lite` |
| `LLM_BASE_URL` | | OpenAI-compatible endpoint, e.g. `https://generativelanguage.googleapis.com/v1beta/openai/` |
| `EMBED_MODEL` | | Embedding model for help-center search, e.g. `gemini-embedding-001` (search is disabled if unset) |
| `ADMIN_API_KEY` | | Secret for the `/admin/*` endpoints |
| `DATABASE_URL` | | Postgres URL; without it, demo orders are kept in memory |
| `FALLBACK_MODEL` / `FALLBACK_API_KEY` / `FALLBACK_BASE_URL` | | Optional backup LLM |
| `PORT` / `HOST` / `LOG_LEVEL` | | Server settings (default `8000` / `127.0.0.1` / `INFO`) |

</details>

<details>
<summary><b>🐘 Using PostgreSQL</b></summary>

```bash
docker run -d --name agent-postgres -p 5432:5432 \
  -e POSTGRES_USER=agent -e POSTGRES_PASSWORD=change-me -e POSTGRES_DB=agent_service \
  postgres:17

psql postgresql://agent:change-me@localhost:5432/agent_service -f sql/001_schema.sql
```

Then set `DATABASE_URL=postgresql://agent:change-me@localhost:5432/agent_service` in `.env`.
Databases created with an older schema: also run `sql/002_refund_statuses.sql` (safe to re-run).

</details>

<details>
<summary><b>🪟 Windows note</b></summary>

If Windows Application Control blocks `uv run agent-service` or `uv run pytest`
(*"An Application Control policy has blocked this file"*), use the `python -m` forms shown here instead —
they behave identically.

</details>

## 🧰 Usage

| Command | What it does |
|---|---|
| `uv run python -m agent_service` | Web API + chat page |
| `uv run python -m agent_service.cli` | Chat in the terminal, with tool calls shown |
| `uv run python -m pytest` | Run the test suite (offline) |
| `uv run python test_gemini.py` | Check your LLM connection |

## 🔌 API

### `POST /chat`

```json
{ "session_id": "abc-123", "message": "Can I get a refund for order 1042?" }
```

Streams Server-Sent Events:

```text
event: tool_call
data: {"id": "call_1", "name": "get_order", "args": "{\"order_id\":\"1042\"}"}

event: tool_result
data: {"id": "call_1", "name": "get_order", "result": {"order_id": "1042", "status": "shipped", ...}}

event: answer
data: {"text": "...", "steps": 2, "tokens": 2292}
```

### Admin (header `X-Admin-Key`)

| Method | Endpoint | Description |
|---|---|---|
| `POST` | `/admin/refunds` | Create a refund that waits for approval |
| `GET` | `/admin/refunds/pending` | List refunds awaiting approval |
| `POST` | `/admin/refunds/{id}/approve` | Approve and complete a refund |
| `GET` | `/health` | Liveness check |

## 🗂️ Project structure

```text
agent-service/
├── src/agent_service/
│   ├── agent.py        # agent loop, system prompt, budgets
│   ├── tools.py        # tool registry + order/refund/search/escalation tools
│   ├── gateway.py      # LLM provider fallback
│   ├── rag.py          # chunking, BM25 + vector search, RRF fusion
│   ├── kb.py           # help-center knowledge base + embedding cache
│   ├── repo.py         # in-memory and Postgres order/refund storage
│   ├── api.py          # FastAPI app: /chat (SSE) and /admin
│   ├── cli.py          # terminal chat
│   └── data/help_center/   # 15 Markdown help articles
├── static/index.html   # minimal chat UI
├── sql/                # schema + migrations
└── tests/              # offline tests with a fake LLM
```

## 🛣️ Roadmap

- [ ] Persist human escalations (ticket queue)
- [ ] Store chat sessions in Postgres/Redis to scale horizontally
- [ ] Offline eval set for answer quality and citation accuracy
- [ ] Nicer chat UI

---

<div align="center">
Built with FastAPI, asyncpg, rank-bm25 and the OpenAI Python SDK.
</div>
