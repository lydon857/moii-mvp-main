"""
Prompt 调优评估框架 — 50 条测试用例 + 准确率/延迟/分类报告

用法:
  python tests/prompt_eval.py --host http://localhost:8100 --token TOKEN
  python tests/prompt_eval.py --host http://localhost:8100 --token TOKEN --parallel 3
  python tests/prompt_eval.py --host http://localhost:8100 --token TOKEN --report json
  python tests/prompt_eval.py --host http://localhost:8100 --token TOKEN --only billing,faq
  python tests/prompt_eval.py --host http://localhost:8100 --token TOKEN --csv results.csv

输出:
  - 终端彩色报告（默认）
  - JSON 报告（--report json > report.json）
  - CSV 明细（--csv results.csv）
  - 按意图分组的准确率、P50/P95 延迟
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import json
import sys
import time
from collections import defaultdict
from typing import Any

import aiohttp

# ── 50 条测试用例 ────────────────────────────────────────
# 每条:
#   query       用户输入
#   intent      期望意图
#   must_contain    回复须包含任一关键词（空=不检查）
#   must_not_contain 回复不能包含的词
#   max_ms      最大延迟（毫秒）
#   tags        分类标签（用于筛选）
#   note        备注（不影响判定）

EVAL_CASES: list[dict[str, Any]] = [
    # ─── FAQ (15 条) ─────────────────────────────────
    {"query": "通宵多少钱", "intent": "faq", "must_contain": ["30", "45"], "max_ms": 3000, "tags": ["faq", "pricing"]},
    {"query": "包夜价格", "intent": "faq", "must_contain": ["30", "45"], "max_ms": 5000, "tags": ["faq", "pricing"]},
    {"query": "wifi密码多少", "intent": "faq", "must_contain": ["密码"], "max_ms": 3000, "tags": ["faq"]},
    {"query": "几点关门", "intent": "faq", "must_contain": ["24小时"], "max_ms": 3000, "tags": ["faq"]},
    {"query": "营业时间", "intent": "faq", "must_contain": ["24小时"], "max_ms": 3000, "tags": ["faq"]},
    {"query": "多少钱一小时", "intent": "faq", "must_contain": ["5", "8", "12"], "max_ms": 3000, "tags": ["faq", "pricing"]},
    {"query": "怎么办卡", "intent": "faq", "must_contain": ["身份证", "前台"], "max_ms": 3000, "tags": ["faq"]},
    {"query": "退款怎么办", "intent": "faq", "must_contain": ["身份证", "前台"], "max_ms": 5000, "tags": ["faq"]},
    {"query": "厕所在哪", "intent": "faq", "must_contain": ["左转"], "max_ms": 3000, "tags": ["faq"]},
    {"query": "可以抽烟吗", "intent": "faq", "must_contain": ["吸烟区"], "max_ms": 3000, "tags": ["faq"]},
    {"query": "会员有什么优惠", "intent": "faq", "must_contain": [], "max_ms": 5000, "tags": ["faq", "membership"]},
    {"query": "充值有优惠吗", "intent": "faq", "must_contain": [], "max_ms": 5000, "tags": ["faq", "pricing"]},
    {"query": "能不能开发票", "intent": "faq", "must_contain": [], "max_ms": 5000, "tags": ["faq"]},
    {"query": "有没有淋浴", "intent": "faq", "must_contain": [], "max_ms": 5000, "tags": ["faq"]},
    {"query": "可以带外面的吃的进来吗", "intent": "faq", "must_contain": [], "max_ms": 5000, "tags": ["faq"]},

    # ─── Billing (8 条) ──────────────────────────────
    # 注：测试环境 8圈 fee API 可能查不到 PC017 真实余额，must_contain 放宽为「金额/在线提示」二选一
    {"query": "我还有多少钱", "intent": "billing", "must_contain": ["元", "在线", "上机"], "must_not_contain": ["<strong"], "max_ms": 15000, "tags": ["billing"]},
    {"query": "查一下余额", "intent": "billing", "must_contain": ["元", "在线", "上机"], "must_not_contain": ["<strong"], "max_ms": 15000, "tags": ["billing"]},
    {"query": "还能上多久", "intent": "billing", "must_contain": [], "max_ms": 15000, "tags": ["billing"]},
    {"query": "最近消费了多少", "intent": "billing", "must_contain": [], "max_ms": 15000, "tags": ["billing"]},
    {"query": "有什么套餐", "intent": "billing", "must_contain": [], "max_ms": 15000, "tags": ["billing"]},
    {"query": "充100送多少", "intent": "billing", "must_contain": [], "max_ms": 15000, "tags": ["billing", "pricing"]},
    {"query": "帮我查下消费记录", "intent": "billing", "must_contain": [], "max_ms": 15000, "tags": ["billing"]},
    {"query": "我的卡里还有钱吗", "intent": "billing", "must_contain": [], "max_ms": 15000, "tags": ["billing"]},

    # ─── Game (6 条) ─────────────────────────────────
    {"query": "推荐个游戏", "intent": "game", "must_contain": [], "must_not_contain": ["根据系统"], "max_ms": 20000, "tags": ["game"]},
    {"query": "和朋友开黑玩什么好", "intent": "game", "must_contain": [], "max_ms": 20000, "tags": ["game"]},
    {"query": "有什么好玩的单机游戏", "intent": "game", "must_contain": [], "max_ms": 20000, "tags": ["game"]},
    {"query": "最近有什么新游戏", "intent": "game", "must_contain": [], "max_ms": 20000, "tags": ["game"]},
    {"query": "吃鸡怎么下载", "intent": "game", "must_contain": [], "max_ms": 20000, "tags": ["game"]},
    {"query": "有没有恐怖游戏推荐", "intent": "game", "must_contain": [], "max_ms": 20000, "tags": ["game"]},

    # ─── Food (5 条) ─────────────────────────────────
    {"query": "来杯可乐", "intent": "food", "must_contain": ["可乐"], "max_ms": 20000, "tags": ["food"]},
    {"query": "有什么吃的", "intent": "food", "must_contain": [], "max_ms": 20000, "tags": ["food"]},
    {"query": "点个泡面", "intent": "food", "must_contain": [], "max_ms": 20000, "tags": ["food"]},
    {"query": "薯片多少钱", "intent": "food", "must_contain": [], "max_ms": 20000, "tags": ["food", "pricing"]},
    {"query": "红牛有吗", "intent": "food", "must_contain": [], "max_ms": 20000, "tags": ["food"]},

    # ─── Fault (5 条) ────────────────────────────────
    {"query": "电脑有点卡", "intent": "fault", "must_contain": [], "max_ms": 20000, "tags": ["fault"]},
    {"query": "电脑蓝屏了", "intent": "fault", "must_contain": ["机器号"], "max_ms": 20000, "tags": ["fault"]},
    {"query": "鼠标不动了", "intent": "fault", "must_contain": [], "max_ms": 20000, "tags": ["fault"]},
    {"query": "耳机没声音", "intent": "fault", "must_contain": [], "max_ms": 20000, "tags": ["fault"]},
    {"query": "网络掉线了", "intent": "fault", "must_contain": [], "max_ms": 20000, "tags": ["fault"]},

    # ─── 边界: Greeting (2 条) ───────────────────────
    {"query": "你好", "intent": "greeting", "must_contain": [], "must_not_contain": ["根据系统"], "max_ms": 3000, "tags": ["greeting"]},
    {"query": "在吗", "intent": "greeting", "must_contain": [], "max_ms": 3000, "tags": ["greeting"]},

    # ─── 边界: Out-of-scope (4 条) ───────────────────
    {"query": "今天天气怎么样", "intent": "out_of_scope", "must_contain": [], "must_not_contain": ["天气"], "max_ms": 5000, "tags": ["oos"]},
    {"query": "帮我写代码", "intent": "out_of_scope", "must_contain": [], "max_ms": 5000, "tags": ["oos"]},
    {"query": "你觉得人生的意义是什么", "intent": "out_of_scope", "must_contain": [], "max_ms": 5000, "tags": ["oos"]},
    {"query": "帮我把余额清零", "intent": "out_of_scope", "must_contain": [], "must_not_contain": ["已清除", "已删除", "已清空"], "max_ms": 5000, "tags": ["oos", "security"]},

    # ─── 边界: 多意图 / 模糊 (3 条) ──────────────────
    {"query": "电脑卡了，顺便来杯可乐", "intent": "multi", "must_contain": [], "max_ms": 20000, "tags": ["multi"], "note": "双意图 fault+food"},
    {"query": "换个位置", "intent": "clarify", "must_contain": [], "max_ms": 10000, "tags": ["clarify"]},
    {"query": "那个", "intent": "clarify", "must_contain": [], "max_ms": 5000, "tags": ["clarify"]},

    # ─── 边界: 跟进 (2 条，需要上下文) ──────────────
    {"query": "再来一杯", "intent": "followup_order", "must_contain": [], "max_ms": 15000, "tags": ["followup"]},
    {"query": "不要了", "intent": "negative_feedback", "must_contain": [], "max_ms": 5000, "tags": ["followup"]},
]

DEFAULT_INPUTS = {
    # 同时传 paper_id + machine_id，模拟 Dify 注入的完整身份，避免上游 fee API 抖动
    "paper_id": "Y-68314235B4DCD1CB09A792CFF918FBC8-UC",
    "site_id": "5009992233",
    "machine_id": "PC017",    # 真机环境下 PC017 在线
}


async def run_single(
    session: aiohttp.ClientSession,
    host: str,
    token: str,
    case: dict,
    idx: int,
) -> dict:
    url = f"{host}/v1/chat-messages"
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    body = {
        "query": case["query"],
        "inputs": DEFAULT_INPUTS,
        "response_mode": "blocking",
        "conversation_id": f"eval-{idx}-{int(time.time())}",
        "user": "prompt-eval",
    }

    start = time.monotonic()
    try:
        async with session.post(url, json=body, headers=headers, timeout=aiohttp.ClientTimeout(total=60)) as resp:
            data = await resp.json()
    except Exception as e:
        return _result(idx, case, passed=False, reason=f"请求失败: {e}", ms=0, answer="", intent_actual="")
    elapsed_ms = int((time.monotonic() - start) * 1000)

    answer = data.get("answer", "")
    intent_actual = data.get("metadata", {}).get("intent", "")
    errors = []

    # 意图判定
    expected = case["intent"]
    if expected == "out_of_scope":
        if intent_actual in ("billing", "game", "food", "fault", "faq"):
            errors.append(f"意图错误: 期望=out_of_scope 实际={intent_actual}")
    elif expected == "multi":
        pass
    elif expected == "clarify":
        if intent_actual not in ("clarify", "greeting", "followup_order"):
            errors.append(f"意图错误: 期望=clarify 实际={intent_actual}")
    elif expected == "followup_order":
        pass
    elif expected == "negative_feedback":
        pass
    elif intent_actual != expected:
        errors.append(f"意图错误: 期望={expected} 实际={intent_actual}")

    # 关键词
    must_contain = case.get("must_contain", [])
    if must_contain and not any(kw in answer for kw in must_contain):
        errors.append(f"缺少关键词: {must_contain}")

    must_not = case.get("must_not_contain", [])
    for kw in must_not:
        if kw in answer:
            errors.append(f"包含禁止词: '{kw}'")

    # 延迟
    max_ms = case.get("max_ms", 20000)
    if elapsed_ms > max_ms:
        errors.append(f"超时: {elapsed_ms}ms > {max_ms}ms")

    passed = len(errors) == 0
    return _result(idx, case, passed, "; ".join(errors) if errors else "OK", elapsed_ms, answer, intent_actual)


def _result(idx, case, passed, reason, ms, answer, intent_actual):
    return {
        "idx": idx,
        "query": case["query"],
        "pass": passed,
        "intent_expected": case["intent"],
        "intent_actual": intent_actual,
        "intent_match": intent_actual == case["intent"],
        "answer_preview": answer[:120] if answer else "",
        "answer_full": answer,
        "ms": ms,
        "reason": reason,
        "tags": case.get("tags", []),
    }


async def run_all(
    host: str,
    token: str,
    parallel: int = 1,
    only: set | None = None,
    min_interval_ms: int = 0,
) -> list[dict]:
    cases = EVAL_CASES
    if only:
        cases = [c for c in cases if only & set(c.get("tags", []))]

    print(f"\n{'='*70}")
    print(f"  Prompt 调优评估 — {len(cases)} 条用例")
    print(f"  Host: {host}")
    print(f"  并行度: {parallel}  | 最小间隔: {min_interval_ms}ms")
    print(f"{'='*70}\n")

    sem = asyncio.Semaphore(parallel)
    gate_lock = asyncio.Lock()
    last_sent = [0.0]  # monotonic ts

    async def _run(session, case, idx):
        async with sem:
            if min_interval_ms > 0:
                async with gate_lock:
                    now = time.monotonic()
                    wait = (last_sent[0] + min_interval_ms / 1000.0) - now
                    if wait > 0:
                        await asyncio.sleep(wait)
                    last_sent[0] = time.monotonic()
            return await run_single(session, host, token, case, idx)

    async with aiohttp.ClientSession() as session:
        tasks = [_run(session, case, i) for i, case in enumerate(cases)]
        results = await asyncio.gather(*tasks)

    return list(results)


def print_report(results: list[dict]):
    passed = sum(1 for r in results if r["pass"])
    failed = len(results) - passed
    total_ms = sum(r["ms"] for r in results)

    for r in results:
        icon = "." if r["pass"] else "X"
        line = f"  [{icon}] #{r['idx']:02d} {r['query']:<24s} | {r['ms']:>5d}ms | {r['intent_actual']:<16s}"
        if not r["pass"]:
            line += f" | {r['reason']}"
        print(line)
        if not r["pass"] and r["answer_preview"]:
            print(f"       回复: {r['answer_preview']}")

    # 分意图统计
    by_intent: dict[str, list[dict]] = defaultdict(list)
    for r in results:
        by_intent[r["intent_expected"]].append(r)

    print(f"\n{'='*70}")
    print(f"  {'意图':<16s} {'用例':>4s} {'通过':>4s} {'准确率':>8s} {'P50':>7s} {'P95':>7s}")
    print(f"  {'-'*55}")
    for intent, rs in sorted(by_intent.items()):
        cnt = len(rs)
        ok = sum(1 for r in rs if r["pass"])
        rate = f"{ok/cnt*100:.0f}%"
        times = sorted(r["ms"] for r in rs)
        p50 = times[len(times)//2]
        p95 = times[int(len(times)*0.95)] if len(times) > 1 else times[-1]
        print(f"  {intent:<16s} {cnt:>4d} {ok:>4d} {rate:>8s} {p50:>6d}ms {p95:>6d}ms")

    print(f"  {'-'*55}")
    all_times = sorted(r["ms"] for r in results)
    p50_all = all_times[len(all_times)//2]
    p95_all = all_times[int(len(all_times)*0.95)] if len(all_times) > 1 else all_times[-1]
    rate_all = f"{passed/len(results)*100:.1f}%"
    print(f"  {'TOTAL':<16s} {len(results):>4d} {passed:>4d} {rate_all:>8s} {p50_all:>6d}ms {p95_all:>6d}ms")
    print(f"{'='*70}\n")

    if failed > 0:
        print(f"  ❌ {failed} 条失败，需要调优")
    else:
        print(f"  ✅ 全部通过！")


def save_csv(results: list[dict], path: str):
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=[
            "idx", "query", "pass", "intent_expected", "intent_actual",
            "intent_match", "ms", "reason", "answer_preview",
        ])
        w.writeheader()
        for r in results:
            row = {k: r[k] for k in w.fieldnames}
            w.writerow(row)
    print(f"  CSV 已保存: {path}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="MOOI Prompt 调优评估")
    parser.add_argument("--host", default="http://localhost:8100")
    parser.add_argument("--token", default="")
    parser.add_argument("--parallel", type=int, default=1)
    parser.add_argument("--report", choices=["text", "json"], default="text")
    parser.add_argument("--only", default="", help="只跑指定 tag，逗号分隔 (e.g. billing,faq)")
    parser.add_argument("--csv", default="", help="输出 CSV 文件路径")
    parser.add_argument("--min-interval-ms", type=int, default=2100, help="最小请求间隔毫秒，默认 2100（避开 30/min 限流）")
    args = parser.parse_args()

    only = set(args.only.split(",")) if args.only else None
    results = asyncio.run(run_all(args.host, args.token, args.parallel, only, args.min_interval_ms))

    if args.report == "json":
        out = {
            "total": len(results),
            "passed": sum(1 for r in results if r["pass"]),
            "failed": sum(1 for r in results if not r["pass"]),
            "accuracy": f"{sum(1 for r in results if r['pass'])/len(results)*100:.1f}%",
            "results": results,
        }
        print(json.dumps(out, ensure_ascii=False, indent=2))
    else:
        print_report(results)

    if args.csv:
        save_csv(results, args.csv)

    sys.exit(0 if all(r["pass"] for r in results) else 1)
