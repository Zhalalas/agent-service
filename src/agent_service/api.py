import asyncio
import json
import logging
import os
import secrets
from contextlib import asynccontextmanager

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from agent_service.agent import SYSTEM_PROMPT, run_agent_events
from agent_service.gateway import FallbackLLM
from agent_service.kb import PROJECT_ROOT, build_knowledge_base
from agent_service.repo import SEED_ORDERS, InMemoryRepo, PostgresRepo
from agent_service.tools import ToolContext

load_dotenv(PROJECT_ROOT / ".env")
log = logging.getLogger("api")


@asynccontextmanager
async def lifespan(app: FastAPI):
    from openai import AsyncOpenAI

    env = os.environ
    providers = [("primary", AsyncOpenAI(api_key=env["LLM_API_KEY"], base_url=env.get("LLM_BASE_URL") or None),
                  env["LLM_MODEL"])]
    if env.get("FALLBACK_MODEL"):
        providers.append(("fallback", AsyncOpenAI(api_key=env.get("FALLBACK_API_KEY", env["LLM_API_KEY"]),
                                                  base_url=env.get("FALLBACK_BASE_URL") or None),
                          env["FALLBACK_MODEL"]))
    app.state.llm = FallbackLLM(providers)
    app.state.model = env["LLM_MODEL"]

    kb = build_knowledge_base()

    pool = None
    if url := env.get("DATABASE_URL"):
        import asyncpg
        pool = await asyncpg.create_pool(url)
        repo = PostgresRepo(pool)
    else:
        repo = InMemoryRepo(SEED_ORDERS)
    app.state.ctx = ToolContext(repo=repo, search=kb.search if kb else None)
    app.state.sessions = {}            # session_id -> messages (use Redis or Postgres when you scale out)
    app.state.locks = {}               # session_id -> asyncio.Lock, one turn at a time per session
    yield
    if pool is not None:
        await pool.close()


app = FastAPI(title="agent-service", lifespan=lifespan)


async def verify_admin(x_admin_key: str | None = Header(default=None)):
    expected = os.getenv("ADMIN_API_KEY")
    if not expected or not x_admin_key or not secrets.compare_digest(x_admin_key, expected):
        raise HTTPException(status_code=401, detail="Unauthorized")


class ChatIn(BaseModel):
    session_id: str = Field(min_length=1, max_length=64)
    message: str = Field(min_length=1, max_length=4000)


@app.get("/health")
async def health() -> dict:
    return {"ok": True}


def sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, default=str)}\n\n"


@app.post("/chat")
async def chat(body: ChatIn, request: Request):
    st = request.app.state
    history = st.sessions.setdefault(body.session_id, [{"role": "system", "content": SYSTEM_PROMPT}])
    lock = st.locks.setdefault(body.session_id, asyncio.Lock())

    async def stream():
        async with lock:
            checkpoint = len(history)
            history.append({"role": "user", "content": body.message})
            try:
                async for ev in run_agent_events(st.llm, st.model, history, st.ctx):
                    yield sse(ev.type, ev.data)
            except Exception:
                # Roll back this turn so a half-finished tool exchange doesn't corrupt the session.
                del history[checkpoint:]
                log.exception("chat turn failed for session %s", body.session_id)
                yield sse("error", {"text": "Sorry, something went wrong on our side. Please try again."})

    return StreamingResponse(stream(), media_type="text/event-stream")


class RefundIn(BaseModel):
    order_id: str
    amount: float = Field(gt=0)
    reason: str = Field(min_length=1, max_length=500)


@app.post("/admin/refunds", dependencies=[Depends(verify_admin)])
async def create_refund(body: RefundIn, request: Request):
    repo = request.app.state.ctx.repo
    try:
        refund_id = await repo.create_refund(body.order_id, body.amount, body.reason, approved=False)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return {"refund_id": refund_id, "status": "pending_approval"}


@app.get("/admin/refunds/pending", dependencies=[Depends(verify_admin)])
async def pending_refunds(request: Request):
    return await request.app.state.ctx.repo.list_pending_refunds()


@app.post("/admin/refunds/{refund_id}/approve", dependencies=[Depends(verify_admin)])
async def approve_refund(refund_id: str, request: Request):
    approved = await request.app.state.ctx.repo.approve_refund(refund_id)
    if not approved:
        raise HTTPException(status_code=404, detail="Refund not found or already processed")
    return {"refund_id": refund_id, "status": "done"}


app.mount("/", StaticFiles(directory=PROJECT_ROOT / "static", html=True), name="static")
