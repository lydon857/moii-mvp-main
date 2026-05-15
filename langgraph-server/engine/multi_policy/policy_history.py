"""policy_history 写入 memory_facts — 隐式反馈学习用（#425）。

每次 dispatcher 选 policy_id 后调一次 record_policy_choice，
追加到 memory_facts.style.policy_history（array，最多保留 N 条）。

后续 #426 反向训练 + #427 联调可读这里学习偏好。
"""

from __future__ import annotations

import hashlib
import json
import logging
from datetime import datetime, timezone

from core.db_pool import get_pool
from memory.memory_keys import MemoryKey

logger = logging.getLogger(__name__)

# 单 user policy_history 最长保留条数（防数组无限增长）
_MAX_HISTORY = 50


async def record_policy_choice(
    paper_id: str,
    policy_id: str,
    question_hash: str,
) -> bool:
    """追加一条 policy 选择到 memory_facts.style.policy_history。

    返回 True 表示成功；任何异常都吞掉返回 False（不阻断主流程）。
    """
    if not paper_id or not policy_id:
        return False
    try:
        return await _do_record(paper_id, policy_id, question_hash)
    except Exception as e:
        logger.warning("record_policy_choice failed: %s", e)
        return False


def _advisory_lock_key(paper_id: str) -> int:
    """把 paper_id 映射为 PG advisory lock 用的 int4 正值（< 2^31）。

    review #111 P1（5/15 feiyu）：原 `hash(paper_id)` 用 Python 内置 hash，受
    PYTHONHASHSEED 影响每个进程随机，多 worker / 多副本部署同 paper_id 会算到
    不同 lock → 串行化失效，#425 last-write-wins 修复名存实亡。
    改 md5 前 4 字节解析成 int 再去掉符号位，保证跨进程稳定。
    """
    h = hashlib.md5(paper_id.encode("utf-8")).digest()
    return int.from_bytes(h[:4], "big") & 0x7FFFFFFF


async def _do_record(paper_id: str, policy_id: str, question_hash: str) -> bool:
    key = MemoryKey.POLICY_HISTORY.value
    new_entry = {
        "policy_id": policy_id,
        "qhash": question_hash,
        "ts": datetime.now(timezone.utc).isoformat(),
    }

    pool = await get_pool()
    async with pool.acquire() as conn:
        # advisory lock + transaction 串行化同 paper_id 的读-改-写，防 last-write-wins
        # 锁随事务结束自动释放（pg_advisory_xact_lock）
        async with conn.transaction():
            await conn.execute("SELECT pg_advisory_xact_lock($1)", _advisory_lock_key(paper_id))

            old = await conn.fetchrow(
                "SELECT value FROM memory_facts WHERE paper_id=$1 AND category=$2 AND key=$3",
                paper_id, "style", key,
            )
            history: list[dict] = []
            if old and old["value"]:
                try:
                    parsed = json.loads(old["value"])
                    if isinstance(parsed, list):
                        history = [x for x in parsed if isinstance(x, dict)]
                except (json.JSONDecodeError, TypeError):
                    history = []

            history.append(new_entry)
            # 保留最近 N 条
            if len(history) > _MAX_HISTORY:
                history = history[-_MAX_HISTORY:]

            value = json.dumps(history, ensure_ascii=False)
            await conn.execute(
                """
                INSERT INTO memory_facts
                    (paper_id, category, key, value, value_type, confidence, source, source_count, scope)
                VALUES ($1, $2, $3, $4, 'array', 1.0, 'inferred', 1, 'syncable')
                ON CONFLICT (paper_id, category, key) DO UPDATE
                SET value = $4,
                    source_count = memory_facts.source_count + 1,
                    updated_at = NOW()
                """,
                paper_id, "style", key, value,
            )
    return True


