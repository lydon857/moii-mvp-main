"""Fault YAML 加载器 — 给 guidance_fsm 喂 YAML 字典

按 fault_id 加载 `apps/moii/skills/fault/<fault_id>.yaml`，缓存解析结果。
C2 (#91) 负责实际写入 YAML 文件；本模块只做加载 + 校验。

YAML 结构（A1/A2 协议）：
    id: fault-01
    title: 电脑不开机
    steps:
      - id: step-1
        instruction: "..."
        voice_instruction: "..."
        timeout_sec: 30
        on_timeout: auto_advance | prompt_again
        buttons:
          - {id, label, result}
    escalate:
      summary: "..."
      voice_summary: "..."
      suggested_action: "..."
"""

from __future__ import annotations

import logging
import re
from functools import lru_cache
from pathlib import Path

import yaml

logger = logging.getLogger(__name__)

# 防 path traversal：fault_id 仅允许字母数字 + 短横线 + 下划线
_FAULT_ID_RE = re.compile(r"^[A-Za-z0-9_\-]+$")


def _fault_dir() -> Path:
    """skills/fault 绝对路径（相对本文件位置）"""
    return Path(__file__).resolve().parent.parent / "apps" / "moii" / "skills" / "fault"


class FaultYAMLNotFound(Exception):
    """fault_id 找不到对应 YAML 文件"""


class FaultYAMLInvalid(Exception):
    """YAML 解析成功但缺必填字段（id/steps）"""


def load_fault_yaml(fault_id: str) -> dict:
    """加载并校验 fault YAML；抛 FaultYAMLNotFound / FaultYAMLInvalid。

    路径：`apps/moii/skills/fault/<fault_id>.yaml`
    带 LRU 缓存（按 fault_id），避免每次 ack 都读盘。
    """
    if not fault_id or not _FAULT_ID_RE.match(fault_id):
        raise FaultYAMLNotFound(f"非法 fault_id: {fault_id!r}")
    return _load_cached(fault_id)


@lru_cache(maxsize=64)
def _load_cached(fault_id: str) -> dict:
    path = _fault_dir() / f"{fault_id}.yaml"
    if not path.exists():
        raise FaultYAMLNotFound(f"fault YAML 不存在: {path}")
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}
    except yaml.YAMLError as e:
        raise FaultYAMLInvalid(f"YAML 解析失败 {path}: {e}") from e

    if data.get("id") != fault_id:
        raise FaultYAMLInvalid(
            f"YAML id={data.get('id')!r} 与文件名 {fault_id!r} 不一致"
        )
    steps = data.get("steps")
    if not isinstance(steps, list) or not steps:
        raise FaultYAMLInvalid(f"YAML {fault_id} 缺 steps 或为空")
    for i, step in enumerate(steps, 1):
        if not isinstance(step, dict) or not step.get("id"):
            raise FaultYAMLInvalid(f"YAML {fault_id} steps[{i}] 缺 id")
    return data


def reset_cache() -> None:
    """测试 / 热重载用。生产不要随便调（运营改 YAML 后 K8s pod 重启即生效）。"""
    _load_cached.cache_clear()
