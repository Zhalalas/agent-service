import pytest

from agent_service.gateway import FallbackLLM
from tests.fakes import BrokenLLM, FakeLLM, reply


async def test_gateway_falls_back_to_second_provider():
    backup = FakeLLM([reply("hello from backup")])
    llm = FallbackLLM([("primary", BrokenLLM(), "big-model"), ("backup", backup, "small-model")])

    resp = await llm.chat.completions.create(model="ignored", messages=[{"role": "user", "content": "hi"}])

    assert resp.choices[0].message.content == "hello from backup"
    assert backup.requests[0]["model"] == "small-model"


async def test_gateway_raises_last_error_when_all_fail():
    llm = FallbackLLM([("a", BrokenLLM(), "m1"), ("b", BrokenLLM(RuntimeError("b down")), "m2")])
    with pytest.raises(RuntimeError, match="b down"):
        await llm.chat.completions.create(messages=[])
