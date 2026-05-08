"""C2 (#91): fault_router.match_fault 关键词匹配测试"""

from __future__ import annotations

from pathlib import Path

import pytest

from engine import fault_router


@pytest.fixture(autouse=True)
def _reset_cache():
    fault_router.reset_cache()
    yield
    fault_router.reset_cache()


def _write_yaml(dir_: Path, fault_id: str, triggers: list[str]) -> None:
    body = "id: " + fault_id + "\n"
    body += "title: t\n"
    body += "triggers:\n"
    for t in triggers:
        body += f"  - {t}\n"
    body += "steps:\n  - id: step-1\n    instruction: x\n"
    (dir_ / f"{fault_id}.yaml").write_text(body, encoding="utf-8")


def test_match_real_yamls_no_network(monkeypatch, tmp_path):
    monkeypatch.setattr(fault_router, "fault_dir", lambda: tmp_path)
    _write_yaml(tmp_path, "fault-03", ["上不了网", "断网", "网"])
    fault_router.reset_cache()
    assert fault_router.match_fault("我这里上不了网了") == "fault-03"
    assert fault_router.match_fault("好像断网了") == "fault-03"


def test_longest_keyword_wins(monkeypatch, tmp_path):
    """'上不了网' 应当先于 '网' 命中（排序保护）"""
    monkeypatch.setattr(fault_router, "fault_dir", lambda: tmp_path)
    _write_yaml(tmp_path, "fault-99", ["网"])
    _write_yaml(tmp_path, "fault-03", ["上不了网"])
    fault_router.reset_cache()
    assert fault_router.match_fault("上不了网") == "fault-03"


def test_returns_none_when_no_match(monkeypatch, tmp_path):
    monkeypatch.setattr(fault_router, "fault_dir", lambda: tmp_path)
    _write_yaml(tmp_path, "fault-01", ["不开机"])
    fault_router.reset_cache()
    assert fault_router.match_fault("今天天气真好") is None


def test_empty_query_returns_none(monkeypatch, tmp_path):
    monkeypatch.setattr(fault_router, "fault_dir", lambda: tmp_path)
    _write_yaml(tmp_path, "fault-01", ["不开机"])
    fault_router.reset_cache()
    assert fault_router.match_fault("") is None
    assert fault_router.match_fault(None) is None  # type: ignore[arg-type]


def test_missing_dir_returns_none(monkeypatch, tmp_path):
    monkeypatch.setattr(fault_router, "fault_dir", lambda: tmp_path / "nope")
    fault_router.reset_cache()
    assert fault_router.match_fault("不开机") is None


def test_skips_invalid_yaml(monkeypatch, tmp_path):
    monkeypatch.setattr(fault_router, "fault_dir", lambda: tmp_path)
    (tmp_path / "broken.yaml").write_text("id: [unclosed", encoding="utf-8")
    _write_yaml(tmp_path, "fault-02", ["显示器"])
    fault_router.reset_cache()
    assert fault_router.match_fault("显示器没图像") == "fault-02"


def test_real_yamls_load_from_repo():
    """端到端：让 router 读真实 yamls/ 目录里 4 个 fault YAML 都能匹配。"""
    fault_router.reset_cache()
    assert fault_router.match_fault("电脑不开机") == "fault-01"
    assert fault_router.match_fault("显示器黑屏") == "fault-02"
    assert fault_router.match_fault("上不了网") == "fault-03"
    assert fault_router.match_fault("蓝屏了") == "fault-04"
