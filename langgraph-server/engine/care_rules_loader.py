"""[Q2 / MOII-321] CareRule YAML DSL loader。

YAML schema (knowledge-base/care_rules/<site_id>.yaml):

    rules:
      - name: balance_low_push
        trigger_type: state
        trigger_config:
          field: user_memory.balance
          op: lt
          value: 10
        priority: 7
        cooldown_sec: 3600
        message: "余额不足 10 元，要不要充值？"
        intent_override: billing

      - name: lunch_push
        trigger_type: time_window
        trigger_config:
          start_hour: 11
          end_hour: 13
        priority: 4
        cooldown_sec: 7200
        message: "饭点到了，要不要点份盒饭？"

设计：
- caller (lifespan) 决定从哪读 YAML（多店 site_id 各自一份）
- 解析失败 raise ValueError（lifespan 期 fail-fast，prod 启动期发现配置错）
- 不在 runtime 重新加载（YAML 改了要重启容器）— 简化并发安全
"""

from __future__ import annotations

import logging
from typing import Any

import yaml

from engine.care_rules import CareRule, TRIGGER_TYPES

logger = logging.getLogger(__name__)


def parse_rules_yaml(yaml_text: str) -> list[CareRule]:
    """解析 YAML 文本 → CareRule list。

    Raises:
        ValueError: YAML 格式错误 / rules 字段缺失 / 单条 rule schema 错
    """
    try:
        data = yaml.safe_load(yaml_text)
    except yaml.YAMLError as exc:
        raise ValueError(f"care_rules YAML 解析失败: {exc!r}") from exc

    if not isinstance(data, dict) or "rules" not in data:
        raise ValueError("care_rules YAML 顶层必须含 'rules' 列表")
    raw_rules = data["rules"]
    if not isinstance(raw_rules, list):
        raise ValueError("care_rules YAML 'rules' 字段必须是 list")

    parsed: list[CareRule] = []
    seen_names: set[str] = set()
    for idx, raw in enumerate(raw_rules):
        if not isinstance(raw, dict):
            raise ValueError(f"care_rules YAML rules[{idx}] 必须是 mapping")
        rule = _parse_single_rule(raw, idx)
        if rule.name in seen_names:
            raise ValueError(f"care_rules YAML rules[{idx}] name={rule.name!r} 重复")
        seen_names.add(rule.name)
        parsed.append(rule)

    logger.info("care_rules 加载 %d 条规则", len(parsed))
    return parsed


def _parse_single_rule(raw: dict[str, Any], idx: int) -> CareRule:
    """解析单条 rule，校验必填字段 + trigger_config 边界（陈洪印 review #152 P2#3）"""
    required = {"name", "trigger_type", "trigger_config"}
    missing = required - set(raw)
    if missing:
        raise ValueError(
            f"care_rules YAML rules[{idx}] 缺字段 {sorted(missing)}"
        )

    trigger_type = raw["trigger_type"]
    if trigger_type not in TRIGGER_TYPES:
        raise ValueError(
            f"care_rules YAML rules[{idx}] trigger_type={trigger_type!r} 非法，"
            f"必须是 {sorted(TRIGGER_TYPES)}"
        )

    trigger_config = raw["trigger_config"]
    if not isinstance(trigger_config, dict):
        raise ValueError(
            f"care_rules YAML rules[{idx}] trigger_config 必须是 mapping"
        )

    # [陈洪印 review #152 P2#3] 各 trigger_type 配置边界校验 — 配错时早 fail，
    # 否则会变成静默不触发（rule 写错但加载成功，运行期永远 match 不到）
    _validate_trigger_config(trigger_type, trigger_config, idx)

    # CareRule.__post_init__ 会做 priority / cooldown_sec 范围校验，
    # 这里只负责 dict → dataclass 字段映射，让 dataclass 自己 raise。
    return CareRule(
        name=raw["name"],
        trigger_type=trigger_type,
        trigger_config=trigger_config,
        priority=raw.get("priority", 5),
        cooldown_sec=raw.get("cooldown_sec", 3600),
        message=raw.get("message", ""),
        intent_override=raw.get("intent_override"),
    )


def _validate_trigger_config(trigger_type: str, config: dict[str, Any], idx: int) -> None:
    """各 trigger_type 的 trigger_config 边界校验。fail-fast 避免静默不触发。"""
    prefix = f"care_rules YAML rules[{idx}] (trigger_type={trigger_type})"

    if trigger_type == "time_window":
        for fld in ("start_hour", "end_hour"):
            if fld not in config:
                raise ValueError(f"{prefix} trigger_config 缺 {fld}")
            v = config[fld]
            if not isinstance(v, int) or not 0 <= v <= 24:
                raise ValueError(
                    f"{prefix} trigger_config.{fld}={v!r} 越界，必须是 [0, 24] 的整数"
                )

    elif trigger_type == "state":
        for fld in ("field", "op", "value"):
            if fld not in config:
                raise ValueError(f"{prefix} trigger_config 缺 {fld}")
        if not isinstance(config["field"], str) or not config["field"]:
            raise ValueError(f"{prefix} trigger_config.field 必须是非空字符串")
        valid_ops = {"eq", "neq", "lt", "lte", "gt", "gte", "in", "not_in"}
        if config["op"] not in valid_ops:
            raise ValueError(
                f"{prefix} trigger_config.op={config['op']!r} 非法，必须是 {sorted(valid_ops)}"
            )

    elif trigger_type == "behavior":
        if "query_pattern" not in config:
            raise ValueError(f"{prefix} trigger_config 缺 query_pattern")
        if not isinstance(config["query_pattern"], str) or not config["query_pattern"]:
            raise ValueError(
                f"{prefix} trigger_config.query_pattern 必须是非空字符串"
            )
        if "match_count_min" in config:
            mc = config["match_count_min"]
            if not isinstance(mc, int) or mc < 1:
                raise ValueError(
                    f"{prefix} trigger_config.match_count_min={mc!r} 必须是 >=1 的整数"
                )

    elif trigger_type == "accumulator":
        for fld in ("field", "threshold", "window_sec"):
            if fld not in config:
                raise ValueError(f"{prefix} trigger_config 缺 {fld}")
        if not isinstance(config["field"], str) or not config["field"]:
            raise ValueError(f"{prefix} trigger_config.field 必须是非空字符串")
        if not isinstance(config["threshold"], int) or config["threshold"] < 1:
            raise ValueError(
                f"{prefix} trigger_config.threshold={config['threshold']!r} 必须是 >=1 的整数"
            )
        if not isinstance(config["window_sec"], (int, float)) or config["window_sec"] <= 0:
            raise ValueError(
                f"{prefix} trigger_config.window_sec={config['window_sec']!r} 必须是 >0 的数字"
            )
