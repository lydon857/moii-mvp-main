"""M1-T1 鉴权零件（v1.1 D7 + B8）——中间件本体留在 main.py 的 auth_and_rate_limit 内"""
from __future__ import annotations
import bcrypt, contextvars
from dataclasses import dataclass
from typing import Any, Optional

_CURRENT_OPERATOR: contextvars.ContextVar[Optional["OperatorScope"]] = \
    contextvars.ContextVar("operator", default=None)
# 存储 operator token 的 bcrypt cost；dummy hash 必须用同一 cost，否则"operator 存在"
# 路径（真实 hash）与"不存在"路径（dummy hash）耗时不同，重新引入枚举 timing oracle。
# 单一来源：rotate_operator_token.py 生成真实 hash 时也引用本常量。
BCRYPT_ROUNDS = 12
# D7(6)：dummy hash，所有 401 路径都跑一次 bcrypt，防 operator_id 枚举 timing oracle
_DUMMY_BCRYPT = bcrypt.hashpw(b"dummy", bcrypt.gensalt(rounds=BCRYPT_ROUNDS))

@dataclass(frozen=True)
class OperatorScope:
    operator_id: str
    store_ids: tuple[str, ...]
    role: str

async def fetch_operator(operator_id: str) -> Any:
    from core.db_pool import get_pool
    pool = await get_pool()                        # B8：get_pool 是 async，必须 await
    async with pool.acquire() as conn:
        return await conn.fetchrow(
            "SELECT operator_id, store_ids, role, token_bcrypt "
            "FROM bot8p_operators WHERE operator_id = $1",
            operator_id,
        )

async def resolve_operator(token: bytes, operator_id: str) -> Optional[OperatorScope]:
    """纯鉴权：成功返回 scope，失败返回 None。dummy hash 拉平所有 401 路径 timing。
    不碰 request/response，便于单测。"""
    if not token or not operator_id:
        bcrypt.checkpw(b"x", _DUMMY_BCRYPT)        # 全缺路径也跑一次 bcrypt
        return None
    operator = await fetch_operator(operator_id)
    target = operator["token_bcrypt"].encode() if operator else _DUMMY_BCRYPT
    if not bcrypt.checkpw(token, target) or operator is None:
        return None
    return OperatorScope(operator["operator_id"], tuple(operator["store_ids"]), operator["role"])

def set_operator(scope: OperatorScope) -> contextvars.Token[Optional["OperatorScope"]]:
    return _CURRENT_OPERATOR.set(scope)            # 返回 ctx token 供 reset

def reset_operator(ctx_token: contextvars.Token[Optional["OperatorScope"]]) -> None:
    _CURRENT_OPERATOR.reset(ctx_token)

def current_operator() -> OperatorScope:
    scope = _CURRENT_OPERATOR.get()
    assert scope is not None, "auth must run before this"
    return scope
