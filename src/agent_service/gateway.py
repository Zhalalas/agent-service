import logging
from types import SimpleNamespace as NS

log = logging.getLogger("llm.gateway")


class FallbackLLM:
    """Same interface as an OpenAI client (llm.chat.completions.create), so the agent loop
    doesn't change. Tries each (name, client, model) in order until one succeeds."""

    def __init__(self, providers: list[tuple[str, object, str]], timeout: float = 60):
        self.providers = providers
        self.timeout = timeout
        self.chat = NS(completions=NS(create=self._create))

    async def _create(self, *, model: str | None = None, **kwargs):
        last_error: Exception | None = None
        for name, client, provider_model in self.providers:
            try:
                return await client.chat.completions.create(
                    model=provider_model, timeout=self.timeout, **kwargs)
            except Exception as e:  # noqa: BLE001 - rate limit, outage, timeout...
                last_error = e
                log.warning("provider %s failed: %r; trying the next one", name, e)
        if last_error is None:
            raise RuntimeError("FallbackLLM has no providers configured")
        raise last_error
