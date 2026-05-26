"""[Q5/MOII-324] apps.moii.main._load_care_rules() lifespan 注册单测。

验证：
- 路径解析正确（parents[3] / knowledge-base/...）— codex review v0.2 P1 教训
- yaml 加载成功 → device_adjust_sound 等规则注册到 action_flow registry
- yaml 缺失 → 静默跳过（不阻塞 startup）
"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest


def test_load_care_rules_path_resolves_to_repo_root_knowledge_base():
    """关键 P1 测试：apps/moii/main.py 走 parents[3] 才是 repo root。

    错配 parents[2] 会拿到 langgraph-server/ 下面，knowledge-base 不在那里 → 静默 skip。
    """
    # 通过 import 拿 main.py 真实绝对路径（避免 cwd 相对路径错位）
    import apps.moii.main as _main_mod

    main_py = Path(_main_mod.__file__).resolve()
    # parents[3] should be repo root (含 knowledge-base/)
    repo_root = main_py.parents[3]
    expected_yaml = repo_root / "knowledge-base" / "care_rules" / "example.yaml"
    assert expected_yaml.exists(), (
        f"YAML 路径错位：{expected_yaml} 不存在。lifespan _load_care_rules 会静默跳过 "
        f"care rule 注册，MOII-324 活路径会断。修法：parents[3] 不是 [2]/[4]"
    )


def test_load_care_rules_registers_device_adjust_sound():
    """lifespan _load_care_rules 实际跑 → action_flow registry 含 device_adjust_sound。"""
    # 先清空 registry（防其他测试残留）
    from engine.action_flow import clear_registry, list_actions

    clear_registry()
    assert list_actions() == []

    # 触发 lifespan _load_care_rules
    from apps.moii.main import _load_care_rules

    _load_care_rules()

    # 验证 example.yaml 5 条规则都注册了
    actions = list_actions()
    assert "device_adjust_sound" in actions, (
        f"device_adjust_sound rule 未注册到 action_flow，实际 actions={actions}"
    )
    # 其他 4 条也应该都在（lunch_push / balance_low_push / game_topic_push /
    # long_session_rest_push）
    assert "lunch_push" in actions
    assert "balance_low_push" in actions
    assert "game_topic_push" in actions
    assert "long_session_rest_push" in actions

    # cleanup
    clear_registry()


def test_load_care_rules_silent_on_missing_yaml():
    """YAML 不存在时不阻塞 startup（异常吞掉 + warn log）。"""
    from engine.action_flow import clear_registry, list_actions

    clear_registry()

    # mock yaml_path.exists() = False
    with patch("pathlib.Path.exists", return_value=False):
        from apps.moii.main import _load_care_rules

        # 不应抛异常
        _load_care_rules()

    # registry 应该是空（没注册任何 rule）
    assert list_actions() == []
