import json
from pathlib import Path
from typing import Any

from ._mode import client_mode

_FIXTURE = Path(__file__).parent / "mock_fixtures" / "store_token_exchange.json"


async def exchange_store_tokens(
    service_token: str, store_ids: list[str], scope: list[str]
) -> dict[str, Any]:
    """U9 POST /api/auth/store_token_exchange —— service_token 批量换 per-store token。"""
    if client_mode("U9") == "mock":
        data = json.loads(_FIXTURE.read_text(encoding="utf-8"))
        tokens = [{"site_id": s, "access_token": f"mock-tok-{s}",
                   "expires_at": data["default_expires_at"], "scope": scope}
                  for s in store_ids]
        return {"tokens": tokens, "failures": []}
    raise NotImplementedError("U9 real mode: follow-up PR (BOT8P_U9_MODE=real)")
