import json

import httpx
import pytest

from agent_service.agent import SYSTEM_PROMPT
from agent_service.api import app
from agent_service.repo import SEED_ORDERS, InMemoryRepo
from agent_service.tools import ToolContext
from tests.fakes import BrokenLLM, FakeLLM, reply, tool_call


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("ADMIN_API_KEY", "test-admin-key")
    app.state.model = "m"
    app.state.ctx = ToolContext(repo=InMemoryRepo(SEED_ORDERS))
    app.state.sessions = {}
    app.state.locks = {}
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


def events(body: str) -> list[tuple[str, dict]]:
    out = []
    for block in body.strip().split("\n\n"):
        lines = dict(line.split(": ", 1) for line in block.splitlines())
        out.append((lines["event"], json.loads(lines["data"])))
    return out


async def test_chat_streams_tool_calls_and_answer(client):
    app.state.llm = FakeLLM([reply(tool_calls=[tool_call("c1", "get_order", '{"order_id": "1042"}')]),
                             reply(content="Your order has shipped.")])
    async with client:
        r = await client.post("/chat", json={"session_id": "s1", "message": "where is 1042?"})
    assert [t for t, _ in events(r.text)] == ["tool_call", "tool_result", "answer"]
    assert events(r.text)[-1][1]["text"] == "Your order has shipped."


async def test_chat_failure_sends_error_and_rolls_back_session(client):
    app.state.llm = BrokenLLM()
    async with client:
        r = await client.post("/chat", json={"session_id": "s1", "message": "hi"})
    assert events(r.text) == [("error", {"text": "Sorry, something went wrong on our side. Please try again."})]
    assert app.state.sessions["s1"] == [{"role": "system", "content": SYSTEM_PROMPT}]


async def test_admin_requires_key(client):
    async with client:
        assert (await client.get("/admin/refunds/pending")).status_code == 401
        assert (await client.get("/admin/refunds/pending", headers={"x-admin-key": "wrong"})).status_code == 401


async def test_admin_refund_flow(client):
    h = {"x-admin-key": "test-admin-key"}
    async with client:
        created = (await client.post("/admin/refunds", headers=h,
                                     json={"order_id": "1043", "amount": 240, "reason": "late"})).json()
        assert (await client.get("/admin/refunds/pending", headers=h)).json()[0]["id"] == created["refund_id"]
        approve = await client.post(f"/admin/refunds/{created['refund_id']}/approve", headers=h)
        assert approve.json()["status"] == "done"
        bad = await client.post("/admin/refunds", headers=h, json={"order_id": "9999", "amount": 5, "reason": "x"})
        assert bad.status_code == 400
