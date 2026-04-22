"""Issue #50 — 未解决问题采集逻辑单测

- should_capture 纯函数的触发矩阵（不依赖 langgraph/langchain）
- dispatcher._capture_unresolved 的集成点放 E2E 手测覆盖，
  纯函数层面保证触发规则正确即可。

运行：
    cd langgraph-server
    python -m pytest tests/test_dispatcher_capture.py -v
"""

from __future__ import annotations

import pytest

from memory.unresolved_store import should_capture


@pytest.mark.parametrize("intent,result,expected", [
    # out_of_scope 永远命中
    ("out_of_scope", {"answer": "这个超出我的能力范围"}, "out_of_scope"),
    ("out_of_scope", None,                                "out_of_scope"),
    # 空 answer
    ("faq", {"answer": ""},          "empty_answer"),
    ("faq", {"answer": "   "},       "empty_answer"),
    ("faq", {},                      "empty_answer"),
    ("faq", None,                    "empty_answer"),
    # tool 全失败（success 嵌在 result.success，与 agents/base.py 实际结构一致）
    ("food", {
        "answer": "出了点问题",
        "tool_calls": [
            {"tool": "food.list",  "args": {}, "result": {"success": False}},
            {"tool": "food.stock", "args": {}, "result": {"success": False}},
        ],
    }, "tools_all_failed"),
    # 关键词兜底（无 tool_calls 或 tool 成功但关键词命中）
    ("faq",     {"answer": "这个我不知道"},       "dont_know_phrase"),
    ("faq",     {"answer": "抱歉，没找到相关信息"}, "dont_know_phrase"),
    ("billing", {"answer": "超出了我的能力范围"},  "dont_know_phrase"),
    # 正常回答：不落
    ("food", {
        "answer": "可乐5元一瓶",
        "tool_calls": [{"tool": "food.list", "args": {}, "result": {"success": True}}],
    }, None),
    ("billing", {"answer": "充100送20"}, None),
    ("greeting", {"answer": "你好"}, None),
    # tool 部分成功 + answer 正常：不落
    ("food", {
        "answer": "雪碧5元",
        "tool_calls": [
            {"tool": "food.list",  "args": {}, "result": {"success": True}},
            {"tool": "food.stock", "args": {}, "result": {"success": False}},
        ],
    }, None),
    # tool_calls 空列表 + 答案正常：不落（tool_calls 判空被跳过）
    ("faq", {"answer": "营业到凌晨2点", "tool_calls": []}, None),
])
def test_should_capture_matrix(intent, result, expected):
    assert should_capture(intent, result) == expected
