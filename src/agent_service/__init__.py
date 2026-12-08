def main() -> None:
    """`agent-service` command: run the web API (and the chat page at http://127.0.0.1:$PORT)."""
    import logging
    import os
    from pathlib import Path

    import uvicorn
    from dotenv import load_dotenv

    load_dotenv(Path(__file__).resolve().parents[2] / ".env")    # so HOST / PORT from .env apply
    logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"))
    uvicorn.run("agent_service.api:app", host=os.environ.get("HOST", "127.0.0.1"),
                port=int(os.environ.get("PORT", "8000")))
