from agent_service.agent import run_agent
from agent_service.repo import SEED_ORDERS, InMemoryRepo
from agent_service.tools import ToolContext
from tests.fakes import FakeLLM, reply, tool_call


def make_ctx():
    return ToolContext(repo=InMemoryRepo(SEED_ORDERS), refund_auto_limit=100)


async def test_hash_in_order_id_is_cleaned_by_validator():
    llm = FakeLLM([reply(tool_calls=[tool_call("c1", "get_order", '{"order_id": "#1042"}')]),
                   reply(content="It has shipped.")])
    r = await run_agent(llm, "m", "where is #1042", make_ctx())
    assert r.trace[0]["result"]["status"] == "shipped"
    assert "email" not in r.trace[0]["result"]          # personal data kept out of the model


async def test_refund_over_limit_waits_for_human():
    ctx = make_ctx()
    llm = FakeLLM([reply(tool_calls=[tool_call("c1", "request_refund",
                                               '{"order_id": "1043", "amount": 240, "reason": "late"}')]),
                   reply(content="A colleague will approve your refund shortly.")])
    r = await run_agent(llm, "m", "refund 1043", ctx)
    assert r.trace[0]["result"]["status"] == "pending_human_approval"
    assert ctx.repo.refunds[0]["status"] == "pending_approval"


async def test_refund_above_order_total_is_blocked_in_code():
    ctx = make_ctx()
    llm = FakeLLM([reply(tool_calls=[tool_call("c1", "request_refund",
                                               '{"order_id": "1042", "amount": 500, "reason": "x"}')]),
                   reply(content="I can't refund more than you paid.")])
    r = await run_agent(llm, "m", "refund 500", ctx)
    assert "more than the order total" in r.trace[0]["result"]["error"]
    assert ctx.repo.refunds == []


async def test_non_digit_order_id_is_rejected_before_lookup():
    llm = FakeLLM([reply(tool_calls=[tool_call("c1", "get_order", '{"order_id": "abc"}')]),
                   reply(content="Please check the order number.")])
    r = await run_agent(llm, "m", "where is abc", make_ctx())
    assert "Invalid arguments" in r.trace[0]["result"]["error"]


async def test_refund_under_limit_is_auto_approved():
    ctx = make_ctx()
    llm = FakeLLM([reply(tool_calls=[tool_call("c1", "request_refund",
                                               '{"order_id": "1042", "amount": 20, "reason": "scratch"}')]),
                   reply(content="Refunded.")])
    r = await run_agent(llm, "m", "refund 20", ctx)
    assert r.trace[0]["result"]["status"] == "refunded"
    assert (await ctx.repo.get("1042")).status == "partially_refunded"


async def test_human_approval_completes_pending_refund():
    ctx = make_ctx()
    refund_id = await ctx.repo.create_refund("1043", 240, "late", approved=False)
    assert [r["id"] for r in await ctx.repo.list_pending_refunds()] == [refund_id]
    assert await ctx.repo.approve_refund(refund_id) is True
    assert await ctx.repo.approve_refund(refund_id) is False          # can't approve twice
    assert (await ctx.repo.get("1043")).status == "refunded"


async def test_max_steps_hands_off_to_human():
    loop = [reply(tool_calls=[tool_call(f"c{i}", "get_order", '{"order_id": "1042"}')]) for i in range(3)]
    r = await run_agent(FakeLLM(loop), "m", "loop forever", make_ctx(), max_steps=3)
    assert "human" in r.answer
    assert r.steps == 3

