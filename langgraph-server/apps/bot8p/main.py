"""
8P 店长 Agent -- FastAPI 入口（stub）
"""

import logging
import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from apps.bot8p.config import PERSONA_NAME, SERVER_PORT

_logger = logging.getLogger(__name__)

app = FastAPI(title=f"{PERSONA_NAME} - 8P 店长 Agent", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
async def health():
    from core.version import get_version
    return {"status": "ok", "app": "bot8p", "persona": PERSONA_NAME, "version": get_version()}


@app.on_event("startup")
async def startup():
    _logger.info(f"{PERSONA_NAME} 8P Agent 启动, port={SERVER_PORT}")


if __name__ == "__main__":
    import uvicorn
    HOST = os.getenv("SERVER_HOST", "0.0.0.0")
    uvicorn.run("apps.bot8p.main:app", host=HOST, port=SERVER_PORT, reload=True)
