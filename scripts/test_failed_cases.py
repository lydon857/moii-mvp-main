#!/usr/bin/env python3
"""
重测失败用例 — 只跑审查报告中标记有问题的 case
每条带预期关键词检查
"""

import json
import os
import sys
import time
import urllib.request
import urllib.error
from datetime import datetime

for k in ("http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY", "all_proxy", "ALL_PROXY"):
    os.environ.pop(k, None)

BASE_URL = os.environ.get("LANGGRAPH_URL", "http://localhost:8100")
REPORT_FILE = os.path.join(os.path.dirname(__file__), "..", "docs", "test-failed-retest.md")

# ── 失败用例（带预期关键词和禁止词）──
# (group, case_id, query, inputs, expected_kw, anti_kw, note)
FAILED_CASES = [
    # ❌ P0: 超时降级
    ("P0-超时", "A10", "我想充值", {"machine_id": "PC017"},
     ["充"], ["抱歉，处理时间太长"], "billing 超时"),
    ("P0-超时", "A11", "充值有什么优惠", {"machine_id": "PC017"},
     ["充", "送", "元"], ["抱歉，处理时间太长"], "billing 超时"),
    ("P0-超时", "A15", "扣费明细", {"machine_id": "PC017"},
     ["元"], ["抱歉，处理时间太长"], "billing 超时"),
    ("P0-超时", "A17", "账单", {"machine_id": "PC017"},
     ["元"], ["抱歉，处理时间太长"], "billing 超时"),
    ("P0-超时", "A19", "还能玩多久", {"machine_id": "PC017"},
     ["小时", "玩"], ["抱歉，处理时间太长"], "billing 超时"),
    ("P0-超时", "F04", "余额多少还有什么套餐", {"machine_id": "PC017"},
     ["元", "余额"], ["抱歉，处理时间太长"], "multi billing 超时"),

    # ❌ P0: 误路由
    ("P0-误路由", "C09", "有没有炒饭", {},
     ["炒饭"], ["查余额", "推荐游戏", "说具体点"], "food 误路由到 clarify"),
    ("P0-误路由", "D13", "APEX怎么样", {},
     ["APEX"], ["查余额", "说具体点"], "game 误路由到 clarify"),

    # ❌ P0: 负反馈
    ("P0-负反馈", "H05", "别推了", {},
     ["好", "不推"], ["查余额", "机器号"], "负反馈应回应'好的不推了'"),

    # ⚠️ P1: 重复输出
    ("P1-重复", "E05", "怎么办卡", {},
     ["办卡", "身份证", "充100"], None, "money 模板可能重复"),

    # ⚠️ P1: 格式不自然
    ("P1-格式", "A05", "我的消费记录", {"machine_id": "PC017"},
     ["充值", "元"], ["03-30 09:11"], "日期格式应口语化"),
    ("P1-格式", "A06", "今天花了多少", {"machine_id": "PC017"},
     ["充值", "元"], ["03-30 09:11"], "日期格式应口语化"),

    # ⚠️ P1: 语义
    ("P1-语义", "A18", "够不够通宵", {"machine_id": "PC017"},
     ["够", "通宵"], None, "应比较余额和通宵价格"),
    ("P1-语义", "C02", "有什么喝的", {},
     ["可乐", "红牛", "元"], None, "food.hot 返回全品类热销（已知限制：不区分饮品/食品）"),

    # ⚠️ 其他
    ("P2-体验", "G05", "嗯", {},
     None, ["查余额"], "空消息不应默认引导查余额"),
    ("P2-体验", "H01", "我喜欢吃什么", {"machine_id": "PC017"},
     ["吃", "喝"], ["根据你的记录", "根据系统", "根据画像"], "人设破坏检查"),
    ("P2-体验", "I02", "   ", {},
     None, ["查余额的话", "可以先看看"], "空格输入应简短回应"),
]


def send(query, inputs=None, conversation_id="", timeout=120):
    enriched = query
    if inputs and inputs.get("machine_id"):
        enriched = f"{query} [上下文: machine_id={inputs['machine_id']}]"
    payload = json.dumps({
        "query": enriched,
        "inputs": inputs or {},
        "response_mode": "blocking",
        "conversation_id": conversation_id,
        "user": "test-retest",
    }).encode()
    req = urllib.request.Request(
        f"{BASE_URL}/v1/chat-messages",
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read())
            return data.get("answer", data.get("response", ""))
    except Exception as e:
        return f"ERROR: {e}"


def send_agent(query, timeout=120):
    payload = json.dumps({"query": query}).encode()
    req = urllib.request.Request(
        f"{BASE_URL}/v1/agent/chat",
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read()).get("answer", "")
    except Exception as e:
        return f"ERROR: {e}"


def check(answer, expected_kw, anti_kw):
    issues = []
    if not answer or answer.startswith("ERROR"):
        return ["ERROR: 无回复"]
    if expected_kw:
        missing = [kw for kw in expected_kw if kw not in answer]
        if missing:
            issues.append(f"缺少关键词: {missing}")
    if anti_kw:
        found = [kw for kw in anti_kw if kw in answer]
        if found:
            issues.append(f"包含禁止词: {found}")
    return issues


def main():
    os.makedirs(os.path.dirname(REPORT_FILE), exist_ok=True)

    with open(REPORT_FILE, "w", encoding="utf-8") as f:
        f.write(f"# 失败用例重测报告\n\n")
        f.write(f"> 时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n\n")
        f.write("---\n\n")

    total = len(FAILED_CASES)
    passed = 0
    failed = 0

    print(f"{'='*60}")
    print(f"  失败用例重测 ({total} cases)")
    print(f"{'='*60}\n")

    current_group = ""
    for group, case_id, query, inputs, exp_kw, anti_kw, note in FAILED_CASES:
        if group != current_group:
            current_group = group
            print(f"\n{'─'*60}")
            print(f"  {group}")
            print(f"{'─'*60}")
            with open(REPORT_FILE, "a", encoding="utf-8") as f:
                f.write(f"## {group}\n\n")

        start = time.time()
        if inputs:
            answer = send(query, inputs)
        else:
            answer = send_agent(query if query.strip() else "你好")
        elapsed = time.time() - start

        issues = check(answer, exp_kw, anti_kw)
        status = "PASS" if not issues else "FAIL"
        icon = "✅" if status == "PASS" else "❌"

        if status == "PASS":
            passed += 1
        else:
            failed += 1

        print(f"  {icon} {case_id} [{elapsed:.1f}s] {note}")
        print(f"     → {answer[:80]}")
        if issues:
            for iss in issues:
                print(f"     ⚠️ {iss}")

        with open(REPORT_FILE, "a", encoding="utf-8") as f:
            f.write(f"### {case_id} — {note}\n\n")
            f.write(f"**提问**: {query}\n\n")
            f.write(f"**回复** ({elapsed:.1f}s):\n```\n{answer}\n```\n\n")
            f.write(f"**状态**: {status}\n")
            if issues:
                f.write(f"\n**问题**: {'; '.join(issues)}\n")
            f.write(f"\n---\n\n")

        sys.stdout.flush()

    print(f"\n{'='*60}")
    print(f"  通过: {passed}/{total}  失败: {failed}/{total}")
    print(f"{'='*60}")

    with open(REPORT_FILE, "a", encoding="utf-8") as f:
        f.write(f"## 汇总\n\n通过: {passed}/{total} | 失败: {failed}/{total}\n")


if __name__ == "__main__":
    main()
