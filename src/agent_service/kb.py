import asyncio
import hashlib
import json
import logging
import os
from pathlib import Path

import numpy as np

from agent_service.rag import HybridIndex, chunk_text

log = logging.getLogger("kb")

PROJECT_ROOT = Path(__file__).resolve().parents[2]
HELP_CENTER_PATH = Path(__file__).resolve().parent / "data" / "help_center"
EMBED_CACHE_PATH = PROJECT_ROOT / "data" / ".embedding_cache.json"


def cached(embed, path: str | Path = EMBED_CACHE_PATH):
    """Wrap an embed function with a disk cache keyed by text hash: re-runs cost nothing."""
    file = Path(path)
    cache: dict[str, list[float]] = json.loads(file.read_text()) if file.exists() else {}

    def key(text: str) -> str:
        return hashlib.sha256(text.encode()).hexdigest()

    def embed_cached(texts: list[str]) -> np.ndarray:
        missing = [t for t in texts if key(t) not in cache]
        if missing:
            for t, v in zip(missing, embed(missing)):
                cache[key(t)] = [float(x) for x in v]
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(json.dumps(cache))
        return np.array([cache[key(t)] for t in texts])

    return embed_cached


class KnowledgeBase:
    """Help-center articles (one Markdown file each, title on the first line), hybrid-searchable."""

    def __init__(self, folder: str, embed):
        self.items: list[dict] = []
        for path in sorted(Path(folder).glob("*.md")):
            text = path.read_text(encoding="utf-8")
            title = text.splitlines()[0].lstrip("# ").strip()
            for chunk in chunk_text(text):
                self.items.append({"id": f"doc-{len(self.items) + 1}", "title": title, "text": chunk})
        self.index = HybridIndex([f"{it['title']}\n{it['text']}" for it in self.items], embed)

    async def search(self, query: str, k: int = 4) -> list[dict]:
        # embedding the query is a blocking network call: run it off the event loop
        hits = await asyncio.to_thread(self.index.search, query, k)
        return [{**self.items[i], "text": self.items[i]["text"][:800]} for i, _ in hits]


def build_knowledge_base(folder: Path = HELP_CENTER_PATH) -> KnowledgeBase | None:
    """Build the help-center index from env settings. Returns None (search disabled) if it can't."""
    env = os.environ
    if not env.get("EMBED_MODEL"):
        log.warning("EMBED_MODEL is not set: help-center search is disabled")
        return None

    from openai import OpenAI

    client = OpenAI(api_key=env.get("EMBED_API_KEY", env["LLM_API_KEY"]),
                    base_url=env.get("EMBED_BASE_URL", env.get("LLM_BASE_URL")) or None)
    embed = cached(lambda texts: np.array(
        [d.embedding for d in client.embeddings.create(model=env["EMBED_MODEL"], input=texts).data]))
    try:
        return KnowledgeBase(str(folder), embed)
    except Exception:
        log.exception("could not build the help-center index: search is disabled")
        return None
