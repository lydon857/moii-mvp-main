"""engine 必须 app-agnostic：禁止 engine 模块静态 import 任何 apps.*。

背景：engine 是 moii / bot8p 共享层。若 engine 模块静态 `from apps.moii import ...`，
会让 bot8p（经 engine 传递依赖）违反 import-linter 的 `bot8p ↛ moii` 契约。app 专属
实现（react runner / suggestion 渲染器）须由 app 在导入期/启动期注入，engine 只持默认值。

本测试是 import-linter CLI 契约在 pytest 端的聚焦镜像（参考 B14 的做法），专盯历史上
出过问题的两个模块；全量传递依赖仍由 `lint-imports` 兜底。
"""
import ast
from pathlib import Path

import pytest

_ENGINE = Path(__file__).resolve().parents[2] / "engine"
# 历史违规点：skill_loader（react runner 回退到 moii）、post_process（render_suggestions）
_GUARDED = ["post_process.py", "skill_loader.py"]


def _static_app_imports(py_path: Path) -> list[str]:
    tree = ast.parse(py_path.read_text(encoding="utf-8"))
    hits = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and (node.module or "").startswith("apps."):
            hits.append(f"from {node.module} import ... (line {node.lineno})")
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.startswith("apps."):
                    hits.append(f"import {alias.name} (line {node.lineno})")
    return hits


@pytest.mark.parametrize("fname", _GUARDED)
def test_engine_module_has_no_static_app_import(fname):
    path = _ENGINE / fname
    hits = _static_app_imports(path)
    assert not hits, f"engine/{fname} 静态依赖了 app（违反 engine app-agnostic）：{hits}"


def test_suggestion_renderer_defaults_to_noop_and_is_injectable():
    import engine.post_process as pp
    original = pp._suggestion_renderer
    try:
        # 默认 no-op：未注册的 app（如 bot8p）拿到空 suggestion 列表
        assert pp._suggestion_renderer(["anything"]) == []
        # app 可注入自己的渲染器
        pp.register_suggestion_renderer(lambda approved: [{"text": "x", "n": len(approved)}])
        assert pp._suggestion_renderer([1, 2]) == [{"text": "x", "n": 2}]
    finally:
        pp.register_suggestion_renderer(original)
