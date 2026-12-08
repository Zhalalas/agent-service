"""Fake LLM client for tests: same shape as openai.AsyncOpenAI, replays canned responses."""

import json
from types import SimpleNamespace as NS


def tool_call(call_id: str, name: str, arguments: str | dict) -> NS:
    if isinstance(arguments, dict):
        arguments = json.dumps(arguments)
    return NS(id=call_id, type="function", function=NS(name=name, arguments=arguments))


def reply(content: str | None = None, tool_calls: list | None = None, tokens: int = 10) -> NS:
    message = NS(role="assistant", content=content, tool_calls=tool_calls or None)
    return NS(choices=[NS(message=message)], usage=NS(total_tokens=tokens))


class FakeLLM:
    def __init__(self, responses: list):
        self.responses = list(responses)
        self.requests: list[dict] = []
        self.chat = NS(completions=NS(create=self._create))

    async def _create(self, **kwargs):
        self.requests.append(kwargs)
        return self.responses.pop(0)


class BrokenLLM:
    """A provider that is always down."""

    def __init__(self, error: Exception | None = None):
        self.error = error or TimeoutError("provider down")
        self.chat = NS(completions=NS(create=self._create))

    async def _create(self, **kwargs):
        raise self.error
