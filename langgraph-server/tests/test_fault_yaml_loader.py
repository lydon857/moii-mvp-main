"""fault_yaml_loader 单测 — 文件查找 + 校验 + 安全过滤"""

from __future__ import annotations

from pathlib import Path

import pytest

from engine import fault_yaml_loader
from engine.fault_yaml_loader import (
    FaultYAMLInvalid,
    FaultYAMLNotFound,
    load_fault_yaml,
)


@pytest.fixture(autouse=True)
def _clear_cache():
    fault_yaml_loader.reset_cache()
    yield
    fault_yaml_loader.reset_cache()


@pytest.fixture
def fake_fault_dir(tmp_path: Path, monkeypatch):
    """临时 fault 目录，避免污染真实 skills/fault/"""
    monkeypatch.setattr(fault_yaml_loader, "_fault_dir", lambda: tmp_path)
    return tmp_path


def _write_yaml(dirpath: Path, fault_id: str, content: str):
    (dirpath / f"{fault_id}.yaml").write_text(content, encoding="utf-8")


def test_load_valid_yaml(fake_fault_dir: Path):
    _write_yaml(fake_fault_dir, "fault-01", """
id: fault-01
title: 电脑不开机
steps:
  - id: step-1
    instruction: 试试电源键
    timeout_sec: 30
escalate:
  summary: 已转人工
""")
    data = load_fault_yaml("fault-01")
    assert data["id"] == "fault-01"
    assert len(data["steps"]) == 1
    assert data["steps"][0]["id"] == "step-1"


def test_missing_yaml_raises_not_found(fake_fault_dir: Path):
    with pytest.raises(FaultYAMLNotFound):
        load_fault_yaml("does-not-exist")


def test_id_mismatch_raises_invalid(fake_fault_dir: Path):
    _write_yaml(fake_fault_dir, "fault-01", """
id: fault-99
steps:
  - id: step-1
""")
    with pytest.raises(FaultYAMLInvalid, match="id="):
        load_fault_yaml("fault-01")


def test_empty_steps_raises_invalid(fake_fault_dir: Path):
    _write_yaml(fake_fault_dir, "fault-01", """
id: fault-01
steps: []
""")
    with pytest.raises(FaultYAMLInvalid, match="steps"):
        load_fault_yaml("fault-01")


def test_step_missing_id_raises_invalid(fake_fault_dir: Path):
    _write_yaml(fake_fault_dir, "fault-01", """
id: fault-01
steps:
  - instruction: 缺 id 的步骤
""")
    with pytest.raises(FaultYAMLInvalid, match="缺 id"):
        load_fault_yaml("fault-01")


def test_path_traversal_blocked():
    """fault_id 含路径分隔符 / 点 / 空 → NotFound（防止读任意文件）"""
    for bad in ("../etc/passwd", "fault/../x", "fault.01", "", "foo/bar"):
        with pytest.raises(FaultYAMLNotFound):
            load_fault_yaml(bad)


def test_cache_reused(fake_fault_dir: Path):
    _write_yaml(fake_fault_dir, "fault-01", """
id: fault-01
steps:
  - id: step-1
""")
    a = load_fault_yaml("fault-01")
    # 删文件后再调还能拿到（lru_cache 命中）
    (fake_fault_dir / "fault-01.yaml").unlink()
    b = load_fault_yaml("fault-01")
    assert a is b
    # reset 后则重新读 → NotFound
    fault_yaml_loader.reset_cache()
    with pytest.raises(FaultYAMLNotFound):
        load_fault_yaml("fault-01")
