"""D9：config_modify 二次确认 token
- HMAC 绑定 operator_id + store_id + tool_name + payload hash + nonce + exp
- 60s 超时 lazy check at consume
- B13：消费侧 DB 原子 CAS（UPDATE ... WHERE consumed_at IS NULL RETURNING）
  + 同 (operator_id, store_id, tool_name) 单 pending 防并发重放
"""
from __future__ import annotations
import base64, hashlib, hmac, json, os, secrets, time
from typing import Any, Optional

_SECRET = os.environ.get("BOT8P_CONFIRM_SECRET", "").encode()
TTL_S = 60


def _require_secret() -> bytes:
    """fail-closed：空 BOT8P_CONFIRM_SECRET 时拒绝签发/校验，不退化成可伪造的空 key
    HMAC。否则攻击者按空 secret 自造 token 即可绕过二次确认（启用写工具后即 P1）。"""
    if not _SECRET:
        raise RuntimeError(
            "BOT8P_CONFIRM_SECRET 未配置：二次确认 token 拒绝签发/校验（fail-closed）"
        )
    return _SECRET

def _canonicalize(params: dict[str, Any]) -> str:
    return json.dumps(params, sort_keys=True, ensure_ascii=False, separators=(",", ":"))

def issue_confirm_token(*, operator_id: str, store_id: str, tool_name: str, params: dict[str, Any]) -> tuple[str, int]:
    nonce = secrets.token_hex(8)
    exp = int(time.time()) + TTL_S
    payload_hash = hashlib.sha256(_canonicalize(params).encode()).hexdigest()
    msg = f"{operator_id}|{store_id}|{tool_name}|{payload_hash}|{nonce}|{exp}".encode()
    sig = hmac.new(_require_secret(), msg, hashlib.sha256).digest()
    token = base64.urlsafe_b64encode(msg + b"." + sig).decode().rstrip("=")
    return token, exp

def verify_confirm_token(token: str, *, operator_id: str) -> Optional[dict[str, Any]]:
    """无状态 HMAC + exp 校验（不含重放防护，重放由 consume 侧 CAS 兜底）"""
    _require_secret()  # fail-closed：空 secret 直接 raise，不退化成可伪造校验
    try:
        raw = base64.urlsafe_b64decode(token + "=" * (-len(token) % 4))
        # sig 是定长 32B HMAC-SHA256，按定长切分。不能 rsplit(b".")——msg 的 tool_name
        # 含 "."，且 sig 随机字节也可能含 0x2e("."），rsplit 会切错（约 12% 概率）。
        msg, sep, sig = raw[:-33], raw[-33:-32], raw[-32:]
        if sep != b".":
            return None
    except Exception:
        return None
    expected = hmac.new(_require_secret(), msg, hashlib.sha256).digest()
    if not hmac.compare_digest(sig, expected):
        return None
    parts = msg.decode().split("|")
    if len(parts) != 6:
        return None
    op_id, store_id, tool_name, payload_hash, nonce, exp_s = parts
    if op_id != operator_id:
        return None
    if int(exp_s) < int(time.time()):
        return None
    return {"operator_id": op_id, "store_id": store_id, "tool_name": tool_name,
            "payload_hash": payload_hash, "nonce": nonce, "exp": int(exp_s)}

async def consume_confirm_token(token: str, *, operator_id: str) -> Optional[dict[str, Any]]:
    """B13：原子消费——先 HMAC 校验，再 DB CAS。
    bot8p_confirm_tokens(nonce TEXT PRIMARY KEY, operator_id, store_id, tool_name,
                          consumed_at TIMESTAMPTZ NULL)
    单 pending：同 (operator_id, store_id, tool_name) partial UNIQUE WHERE consumed_at IS NULL。
    返回 None 表示无效 / 已被消费（重放）。
    """
    info = verify_confirm_token(token, operator_id=operator_id)
    if info is None:
        return None
    from core.db_pool import get_pool
    pool = await get_pool()                       # B8 同款 await
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "UPDATE bot8p_confirm_tokens SET consumed_at = now() "
            "WHERE nonce = $1 AND operator_id = $2 AND consumed_at IS NULL "
            "RETURNING nonce",
            info["nonce"], operator_id,
        )
    return info if row is not None else None
