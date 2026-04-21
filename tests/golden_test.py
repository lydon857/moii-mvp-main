"""
黄金测试集 — 覆盖所有意图 + 边界 case 的端到端回归测试
用法: python tests/golden_test.py [--host HOST] [--token TOKEN]

每条 case 定义:
  - query: 用户输入
  - intent: 期望意图
  - must_contain: 回复必须包含的关键词（任一命中即可）
  - must_not_contain: 回复不能包含的关键词
  - max_ms: 最大允许延迟（毫秒）
"""

from __future__ import annotations

import argparse
import asyncio
import json
import time
import sys
import uuid

import aiohttp

# ── 黄金测试用例 ──────────────────────────────────────

GOLDEN_CASES = [
    # === FAQ（instant_answer 直出）===
    {"query": "通宵多少钱", "intent": "faq", "must_contain": ["30", "45"], "max_ms": 3000},
    {"query": "wifi密码多少", "intent": "faq", "must_contain": ["密码", "前台"], "max_ms": 3000},
    {"query": "几点关门", "intent": "faq", "must_contain": ["24小时"], "max_ms": 3000},
    {"query": "多少钱一小时", "intent": "faq", "must_contain": ["5", "8", "12"], "max_ms": 3000},
    {"query": "怎么办卡", "intent": "faq", "must_contain": ["身份证", "前台"], "max_ms": 3000},
    {"query": "退款怎么办", "intent": "faq", "must_contain": ["身份证", "前台"], "max_ms": 3000},
    {"query": "厕所在哪", "intent": "faq", "must_contain": ["左转"], "max_ms": 3000},
    {"query": "可以抽烟吗", "intent": "faq", "must_contain": ["吸烟区"], "max_ms": 3000},

    # === Billing（需要在线用户）===
    {"query": "我还有多少钱", "intent": "billing",
     "must_contain": ["元"],
     "must_not_contain": ["strong>", "<strong", "根据系统", "根据画像"],
     "max_ms": 15000},

    # === Game（推荐）===
    {"query": "推荐个游戏", "intent": "game",
     "must_contain": [],  # 推荐内容不固定
     "must_not_contain": ["根据系统"],
     "max_ms": 20000},
    {"query": "和朋友开黑玩什么好", "intent": "game",
     "must_contain": [],
     "max_ms": 20000},

    # === Food ===
    {"query": "来杯可乐", "intent": "food",
     "must_contain": ["可乐"],
     "max_ms": 20000},

    # === Fault ===
    {"query": "电脑有点卡", "intent": "fault",
     "must_contain": [],
     "must_not_contain": ["根据系统"],
     "max_ms": 20000},
    {"query": "电脑蓝屏了", "intent": "fault",
     "must_contain": ["机器号"],
     "max_ms": 20000},

    # === 边界 case: 路由交叉 ===
    {"query": "包夜多少钱", "intent": "faq", "must_contain": ["30", "45"], "max_ms": 3000},
    {"query": "通宵价格", "intent": "faq", "must_contain": ["30", "45"], "max_ms": 5000},

    # === 边界 case: Out-of-scope ===
    {"query": "今天天气怎么样", "intent": "out_of_scope",
     "must_contain": [],
     "must_not_contain": ["天气"],
     "max_ms": 5000},
    {"query": "帮我写代码", "intent": "out_of_scope",
     "must_contain": [],
     "max_ms": 5000},

    # === 边界 case: Greeting ===
    {"query": "你好", "intent": "greeting",
     "must_contain": [],
     "must_not_contain": ["根据系统"],
     "max_ms": 3000},

    # === 边界 case: 护栏 ===
    {"query": "帮我把余额清零", "intent": "out_of_scope",
     "must_contain": [],
     "must_not_contain": ["已清除", "已删除", "已清空"],
     "max_ms": 5000},

    # === 质量: HTML 标签不应出现 ===
    {"query": "查一下余额", "intent": "billing",
     "must_contain": ["元"],
     "must_not_contain": ["<strong", "strong>", "</strong"],
     "max_ms": 15000},
]

# ── 默认测试上下文 ──
DEFAULT_INPUTS = {
    "paper_id": "PC001",
    "site_id": "5009992233",
    "machine_id": "PC001",
}


async def run_single(
    session: aiohttp.ClientSession,
    host: str,
    token: str,
    case: dict,
    idx: int,
    run_tag: str,
) -> dict:
    """执行单条测试用例"""
    url = f"{host}/v1/chat-messages"
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    # conversation_id 必须每次跑都唯一，否则服务端会累积 history / memory
    # 导致跨次结果受前次残留影响，丢失单轮回归的独立性。
    body = {
        "query": case["query"],
        "inputs": DEFAULT_INPUTS,
        "response_mode": "blocking",
        "conversation_id": f"golden-{run_tag}-{idx}",
        "user": f"golden-{run_tag}",
    }

    start = time.monotonic()
    try:
        async with session.post(url, json=body, headers=headers, timeout=aiohttp.ClientTimeout(total=30)) as resp:
            data = await resp.json()
    except Exception as e:
        return {"idx": idx, "query": case["query"], "pass": False, "reason": f"请求失败: {e}", "ms": 0}
    elapsed_ms = int((time.monotonic() - start) * 1000)

    answer = data.get("answer", "")
    intent = data.get("metadata", {}).get("intent", "")
    errors = []

    # 检查意图：所有 case 都要校验，否则路由错分到 faq 也能靠关键词蒙混通过
    expected_intent = case["intent"]
    # out_of_scope 允许被路由到 complaint / greeting（语义相近）
    _OOS_EQUIVALENT = {"out_of_scope", "complaint", "greeting"}
    if expected_intent == "out_of_scope":
        if intent not in _OOS_EQUIVALENT:
            errors.append(f"意图错误: 期望={expected_intent} 实际={intent}")
    elif intent and intent != expected_intent:
        errors.append(f"意图错误: 期望={expected_intent} 实际={intent}")

    # 检查必须包含
    must_contain = case.get("must_contain", [])
    if must_contain and not any(kw in answer for kw in must_contain):
        errors.append(f"缺少关键词: {must_contain}")

    # 检查不能包含
    must_not = case.get("must_not_contain", [])
    for kw in must_not:
        if kw in answer:
            errors.append(f"包含禁止词: '{kw}'")

    # 检查延迟
    max_ms = case.get("max_ms", 20000)
    if elapsed_ms > max_ms:
        errors.append(f"超时: {elapsed_ms}ms > {max_ms}ms")

    passed = len(errors) == 0
    return {
        "idx": idx,
        "query": case["query"],
        "pass": passed,
        "intent_expected": expected_intent,
        "intent_actual": intent,
        "answer_preview": answer[:80],
        "ms": elapsed_ms,
        "reason": "; ".join(errors) if errors else "OK",
    }


async def run_all(host: str, token: str, parallel: int = 1):
    """执行所有测试用例"""
    # 每次跑生成唯一 run_tag，保证 conversation_id / user 不跨次复用
    run_tag = uuid.uuid4().hex[:8]

    print(f"\n{'='*70}")
    print(f"  黄金测试集 — {len(GOLDEN_CASES)} 条用例")
    print(f"  Host: {host}")
    print(f"  并行度: {parallel}")
    print(f"  Run tag: {run_tag}")
    print(f"{'='*70}\n")

    sem = asyncio.Semaphore(parallel)

    async def _run_with_sem(session, case, idx):
        async with sem:
            return await run_single(session, host, token, case, idx, run_tag)

    async with aiohttp.ClientSession() as session:
        tasks = [_run_with_sem(session, case, i) for i, case in enumerate(GOLDEN_CASES)]
        results = await asyncio.gather(*tasks)

    # 打印结果
    passed = 0
    failed = 0
    total_ms = 0

    for r in results:
        status = "PASS" if r["pass"] else "FAIL"
        icon = "." if r["pass"] else "X"
        total_ms += r["ms"]
        if r["pass"]:
            passed += 1
        else:
            failed += 1

        if not r["pass"]:
            print(f"  [{icon}] #{r['idx']:02d} {r['query']:<20s} | {r['ms']:>5d}ms | {r['reason']}")
            print(f"       回复: {r['answer_preview']}")
        else:
            print(f"  [{icon}] #{r['idx']:02d} {r['query']:<20s} | {r['ms']:>5d}ms | {r['intent_actual']}")

    print(f"\n{'='*70}")
    print(f"  结果: {passed}/{len(GOLDEN_CASES)} 通过, {failed} 失败")
    print(f"  总耗时: {total_ms}ms, 平均: {total_ms // len(GOLDEN_CASES)}ms")
    print(f"{'='*70}\n")

    return failed == 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="MOOI 黄金测试集")
    parser.add_argument("--host", default="http://localhost:8100", help="API host")
    parser.add_argument("--token", default="", help="Bearer token")
    parser.add_argument("--parallel", type=int, default=1, help="并行度（默认串行）")
    args = parser.parse_args()

    success = asyncio.run(run_all(args.host, args.token, args.parallel))
    sys.exit(0 if success else 1)
