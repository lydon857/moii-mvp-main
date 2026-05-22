"""[MOII-365 B] 反向训练 audit log + observability。

跟踪谁（paper_id）/ 何时 / 通过哪条路径（regex_trigger / llm_inferred / sticky_clarify）
/ 写入哪些 fact (category:key) — 用于：
1. 训练数据回流（review #117 训练样本审计）
2. 调试 mis-trigger / 漏写（生产排障）
3. 反向训练 ROI 度量（命中率 / 用户主动比例）

结构化日志格式（logger.info 输出，可被 logfmt parser / DB sink 消费）：
    [REVERSE_TRAINING_AUDIT] paper_id=u1 path=regex_trigger source=explicit_user
        facts_count=2 categories=food,habit fact_keys=taste_pref,smoking
        ts=1716297600.0 site_id=s1

内存级计数器（_AUDIT_COUNTERS）供测试 / Prometheus exporter 读，标签维度：
- path: regex_trigger / llm_inferred / sticky_clarify / triggered_no_fact
- success: written_all / written_partial / written_none
"""

from __future__ import annotations

import hashlib
import logging
import threading
import time
from collections import defaultdict
from typing import Any

logger = logging.getLogger(__name__)


def _mask_paper_id(paper_id: str) -> str:
    """[陈洪印 review #157 P2#3] paper_id 脱敏 — sha1 前 8 字符。
    便于训练数据回流时跨日志聚合（hash 稳定）但不暴露原 8 圈卡号。
    空字符串 → '-' 占位。"""
    if not paper_id:
        return "-"
    return hashlib.sha1(paper_id.encode("utf-8")).hexdigest()[:8]

# audit path 枚举
AUDIT_PATH = (
    "regex_trigger",       # parse_reverse_training 命中
    "llm_inferred",        # classify_implicit_preference 命中
    "sticky_clarify",      # 上轮 awaiting_memory_fact + 本轮回答（MOII-365 A）
    "triggered_no_fact",   # parse 命中但 fact 空 → awaiting clarify（MOII-365 P2#1）
)

# 写入结果枚举
AUDIT_RESULT = (
    "written_all",        # 全部 N 条都 save 成功
    "written_partial",    # 部分 save 失败（PR #128 P1 fix 后不返 ack）
    "written_none",       # 全部 save 失败 / triggered_no_fact 没尝试写
)

# 内存级计数器（per-process），dict[(path, result)] → count
# 测试用 + Prometheus exporter 可读
_AUDIT_COUNTERS: dict[tuple[str, str], int] = defaultdict(int)
_COUNTER_LOCK = threading.Lock()


def emit_audit(
    *,
    paper_id: str,
    path: str,
    facts: list[dict[str, Any]],
    written: int,
    site_id: str = "",
) -> None:
    """记录一条反向训练 audit log + 计数器累加。

    Args:
        paper_id: 用户 8 圈卡号
        path: AUDIT_PATH 中一个值
        facts: 提取到的 fact list（含 category/key/value/source）
        written: 实际成功写入数量
        site_id: 门店 ID（多店隔离观测）
    """
    if path not in AUDIT_PATH:
        logger.warning("reverse_training_audit: 未知 path=%r，跳过 audit", path)
        return

    # 计数器结果分类
    if path == "triggered_no_fact" or written == 0:
        result = "written_none"
    elif written == len(facts):
        result = "written_all"
    else:
        result = "written_partial"

    with _COUNTER_LOCK:
        _AUDIT_COUNTERS[(path, result)] += 1

    # 提取 categories / keys / sources 用于日志
    categories = sorted({f.get("category", "") for f in facts if f.get("category")})
    fact_keys = sorted({f.get("key", "") for f in facts if f.get("key")})
    sources = sorted({f.get("source", "") for f in facts if f.get("source")})

    # logfmt 风格结构化输出
    # paper_id 脱敏（陈洪印 review #157 P2#3）— 日志只打 paper_hash 不暴露原始 ID
    logger.info(
        "[REVERSE_TRAINING_AUDIT] paper_hash=%s path=%s result=%s "
        "facts_count=%d written=%d categories=%s fact_keys=%s sources=%s "
        "ts=%.1f site_id=%s",
        _mask_paper_id(paper_id), path, result,
        len(facts), written,
        ",".join(categories) or "-",
        ",".join(fact_keys) or "-",
        ",".join(sources) or "-",
        time.time(), site_id or "-",
    )


def get_counter(path: str, result: str) -> int:
    """[测试用 / metrics export] 读某 (path, result) 维度的累计计数"""
    with _COUNTER_LOCK:
        return _AUDIT_COUNTERS.get((path, result), 0)


def snapshot_counters() -> dict[tuple[str, str], int]:
    """[测试用 / metrics export] 返当前计数器快照（dict copy）"""
    with _COUNTER_LOCK:
        return dict(_AUDIT_COUNTERS)


def reset_counters() -> None:
    """[测试 fixture] 清空所有计数器"""
    with _COUNTER_LOCK:
        _AUDIT_COUNTERS.clear()
