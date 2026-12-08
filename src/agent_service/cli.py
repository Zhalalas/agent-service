import asyncio
import os

from dotenv import load_dotenv
from openai import AsyncOpenAI

from agent_service.agent import SYSTEM_PROMPT, run_agent_events
from agent_service.kb import PROJECT_ROOT, build_knowledge_base
from agent_service.repo import SEED_ORDERS, InMemoryRepo
from agent_service.tools import ToolContext

load_dotenv(PROJECT_ROOT / ".env")


async def main() -> None:
    llm = AsyncOpenAI(api_key=os.environ["LLM_API_KEY"], base_url=os.environ.get("LLM_BASE_URL") or None,
                      max_retries=4, timeout=60.0)
    kb = build_knowledge_base()
    ctx = ToolContext(repo=InMemoryRepo(SEED_ORDERS), search=kb.search if kb else None)
    history = [{"role": "system", "content": SYSTEM_PROMPT}]
    while (text := input("you> ").strip()) not in {"", "quit"}:   # blocking input is fine for a 1-user CLI
        history.append({"role": "user", "content": text})
        async for ev in run_agent_events(llm, os.environ["LLM_MODEL"], history, ctx):
            if ev.type == "tool_call":
                print(f"   [tool] {ev.data['name']}({ev.data['args']})")
            elif ev.type == "answer":
                print("bot>", ev.data["text"])


if __name__ == "__main__":
    asyncio.run(main())
