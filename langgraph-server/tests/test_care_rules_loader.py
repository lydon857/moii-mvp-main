"""[Q2 / MOII-321] care_rules YAML loader 单测。

覆盖：
- parse_rules_yaml: 正常解析 / 顶层缺 rules / rules 非 list / 单条 rule schema 错
- 重名 rule 拒绝
- trigger_type 校验 (loader 层 + CareRule.__post_init__ 双重)
- 默认值（priority / cooldown_sec / message / intent_override 缺省）
- 示例 example.yaml 实际加载验证

运行：
    cd langgraph-server
    python -m pytest tests/test_care_rules_loader.py -v
"""

from __future__ import annotations

from pathlib import Path

import pytest

from engine.care_rules_loader import parse_rules_yaml


def test_parse_minimal_valid_yaml():
    yaml_text = """
rules:
  - name: r1
    trigger_type: state
    trigger_config:
      field: x
      op: eq
      value: 1
"""
    rules = parse_rules_yaml(yaml_text)
    assert len(rules) == 1
    r = rules[0]
    assert r.name == "r1"
    assert r.trigger_type == "state"
    assert r.priority == 5  # 默认值
    assert r.cooldown_sec == 3600
    assert r.message == ""
    assert r.intent_override is None


def test_parse_full_rule_with_optional_fields():
    yaml_text = """
rules:
  - name: lunch
    trigger_type: time_window
    trigger_config:
      start_hour: 11
      end_hour: 13
    priority: 4
    cooldown_sec: 7200
    message: "饭点到了"
    intent_override: food
"""
    rules = parse_rules_yaml(yaml_text)
    r = rules[0]
    assert r.priority == 4
    assert r.cooldown_sec == 7200
    assert r.message == "饭点到了"
    assert r.intent_override == "food"


def test_parse_multiple_rules():
    yaml_text = """
rules:
  - name: a
    trigger_type: state
    trigger_config: {field: x, op: eq, value: 1}
  - name: b
    trigger_type: time_window
    trigger_config: {start_hour: 11, end_hour: 13}
"""
    rules = parse_rules_yaml(yaml_text)
    assert [r.name for r in rules] == ["a", "b"]


def test_invalid_yaml_raises_value_error():
    with pytest.raises(ValueError, match="YAML 解析失败"):
        parse_rules_yaml("not:\n  : - valid yaml: [[")


def test_missing_rules_key_raises():
    with pytest.raises(ValueError, match="rules"):
        parse_rules_yaml("other_key: 1")


def test_rules_not_a_list_raises():
    with pytest.raises(ValueError, match="必须是 list"):
        parse_rules_yaml("rules: foo")


def test_rule_missing_required_fields_raises():
    yaml_text = """
rules:
  - name: r1
    trigger_type: state
"""  # 缺 trigger_config
    with pytest.raises(ValueError, match="缺字段"):
        parse_rules_yaml(yaml_text)


def test_rule_invalid_trigger_type_raises():
    yaml_text = """
rules:
  - name: r1
    trigger_type: weird
    trigger_config: {}
"""
    with pytest.raises(ValueError, match="trigger_type"):
        parse_rules_yaml(yaml_text)


def test_duplicate_rule_name_raises():
    yaml_text = """
rules:
  - name: dup
    trigger_type: state
    trigger_config: {field: x, op: eq, value: 1}
  - name: dup
    trigger_type: state
    trigger_config: {field: y, op: eq, value: 2}
"""
    with pytest.raises(ValueError, match="重复"):
        parse_rules_yaml(yaml_text)


def test_rule_priority_out_of_range_raises():
    """loader 不校验 priority，但传给 CareRule.__post_init__ 时该校验"""
    yaml_text = """
rules:
  - name: r1
    trigger_type: state
    trigger_config: {field: x, op: eq, value: 1}
    priority: 99
"""
    with pytest.raises(ValueError, match="priority"):
        parse_rules_yaml(yaml_text)


def test_trigger_config_not_mapping_raises():
    yaml_text = """
rules:
  - name: r1
    trigger_type: state
    trigger_config: "not-a-dict"
"""
    with pytest.raises(ValueError, match="trigger_config 必须是 mapping"):
        parse_rules_yaml(yaml_text)


# ── [陈洪印 review #152 P2#3] trigger_config 边界校验 ──


def test_time_window_missing_start_hour_raises():
    yaml_text = """
rules:
  - name: r
    trigger_type: time_window
    trigger_config: {end_hour: 13}
"""
    with pytest.raises(ValueError, match="缺 start_hour"):
        parse_rules_yaml(yaml_text)


def test_time_window_out_of_range_hour_raises():
    yaml_text = """
rules:
  - name: r
    trigger_type: time_window
    trigger_config: {start_hour: 25, end_hour: 26}
"""
    with pytest.raises(ValueError, match="start_hour=25.*越界"):
        parse_rules_yaml(yaml_text)


def test_state_invalid_op_raises():
    yaml_text = """
rules:
  - name: r
    trigger_type: state
    trigger_config: {field: x, op: weird, value: 1}
"""
    with pytest.raises(ValueError, match="op=.*非法"):
        parse_rules_yaml(yaml_text)


def test_state_empty_field_raises():
    yaml_text = """
rules:
  - name: r
    trigger_type: state
    trigger_config: {field: '', op: eq, value: 1}
"""
    with pytest.raises(ValueError, match="field 必须是非空字符串"):
        parse_rules_yaml(yaml_text)


def test_behavior_missing_query_pattern_raises():
    yaml_text = """
rules:
  - name: r
    trigger_type: behavior
    trigger_config: {match_count_min: 2}
"""
    with pytest.raises(ValueError, match="缺 query_pattern"):
        parse_rules_yaml(yaml_text)


def test_behavior_invalid_match_count_raises():
    yaml_text = """
rules:
  - name: r
    trigger_type: behavior
    trigger_config: {query_pattern: x, match_count_min: 0}
"""
    with pytest.raises(ValueError, match="match_count_min=0.*>=1"):
        parse_rules_yaml(yaml_text)


def test_accumulator_negative_window_raises():
    yaml_text = """
rules:
  - name: r
    trigger_type: accumulator
    trigger_config: {field: events, threshold: 1, window_sec: -100}
"""
    with pytest.raises(ValueError, match="window_sec=-100.*>0"):
        parse_rules_yaml(yaml_text)


def test_accumulator_zero_threshold_raises():
    yaml_text = """
rules:
  - name: r
    trigger_type: accumulator
    trigger_config: {field: events, threshold: 0, window_sec: 100}
"""
    with pytest.raises(ValueError, match="threshold=0.*>=1"):
        parse_rules_yaml(yaml_text)


def test_load_example_yaml_real_file():
    """实际加载 knowledge-base/care_rules/example.yaml — 验证 4 类规则都能跑通"""
    # tests/ → langgraph-server/ → 项目根 → knowledge-base/
    example_path = Path(__file__).resolve().parents[2] / "knowledge-base" / "care_rules" / "example.yaml"
    if not example_path.exists():
        pytest.skip(f"example.yaml not found at {example_path}")
    yaml_text = example_path.read_text(encoding="utf-8")
    rules = parse_rules_yaml(yaml_text)
    # 4 类 trigger 都覆盖（behavior 类可能有多条，不限制 count）
    types = {r.trigger_type for r in rules}
    assert types == {"time_window", "state", "behavior", "accumulator"}
    # 所有 rule 都有 message
    for r in rules:
        assert r.message, f"rule {r.name} 缺 message"


def test_example_yaml_contains_device_adjust_rule():
    """Q5 / MOII-324: example.yaml 含 device_adjust_sound 规则。

    L4 动作 #1 设备调整 v1.0 alpha 实装 = CareRule behavior 触发 + 文字关怀。
    详见 docs/architecture/moii/L4_action_device_adjust_RFC_v0.1_2026-05-25.md
    """
    example_path = Path(__file__).resolve().parents[2] / "knowledge-base" / "care_rules" / "example.yaml"
    if not example_path.exists():
        pytest.skip(f"example.yaml not found at {example_path}")
    yaml_text = example_path.read_text(encoding="utf-8")
    rules = parse_rules_yaml(yaml_text)

    rule = next((r for r in rules if r.name == "device_adjust_sound"), None)
    assert rule is not None, "device_adjust_sound rule 缺失"
    # behavior trigger
    assert rule.trigger_type == "behavior"
    assert rule.trigger_config["query_pattern"] == "声音"
    assert rule.trigger_config["match_count_min"] == 2
    # 30 min cooldown 防骚扰
    assert rule.cooldown_sec == 1800
    # 优先级 6（比时段高，比余额低低）
    assert rule.priority == 6
    # 路由到 fault 让用户能继续追问
    assert rule.intent_override == "fault"
    # message 含设备 / 调音相关词
    assert "麦克风" in rule.message or "声音" in rule.message
