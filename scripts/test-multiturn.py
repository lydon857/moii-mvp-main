#!/usr/bin/env python3
"""8claw v4 — 多轮对话上下文探索测试

探索课题 3.2: 验证 Dify Chatflow 在同一 conversation_id 下是否保持上下文。
"""

import json
import time
import sys
import os
import urllib.request
import urllib.error

# 绕过代理
for k in ("http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY", "all_proxy", "ALL_PROXY"):
    os.environ.pop(k, None)

API_KEY = os.environ.get("DIFY_API_KEY")
if not API_KEY:
    print("❌ 环境变量 DIFY_API_KEY 未设置，请先执行: export DIFY_API_KEY=your-key")
    sys.exit(1)
BASE_URL = os.environ.get("DIFY_API_BASE", "http://localhost/v1")
USER_ID = f"multiturn-test-{int(time.time())}"


def send_message(query: str, conversation_id: str = "", timeout: int = 120) -> dict:
    """发送消息，支持传入 conversation_id 实现多轮对话"""
    payload = json.dumps({
        "inputs": {},
        "query": query,
        "response_mode": "blocking",
        "conversation_id": conversation_id,
        "user": USER_ID,
    }).encode("utf-8")

    req = urllib.request.Request(
        f"{BASE_URL}/chat-messages",
        data=payload,
        headers={
            "Authorization": f"Bearer {API_KEY}",
            "Content-Type": "application/json",
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")[:300]
        return {"error": f"HTTP {e.code}: {body}"}
    except urllib.error.URLError as e:
        return {"error": f"连接失败: {e.reason}"}
    except TimeoutError:
        return {"error": f"请求超时 ({timeout}s)"}


def check_keywords(answer: str, keywords: list[str]) -> bool:
    if not keywords:
        return bool(answer and answer.strip())
    return any(kw.lower() in answer.lower() for kw in keywords)


# ============================================================
# 多轮对话测试用例
# ============================================================
MULTI_TURN_TESTS = [
    {
        "name": "场景1: 计费多轮 — 同意图上下文保持",
        "description": "先查余额(带卡号)，再查消费记录(不带卡号)，验证 card_id 是否保持",
        "turns": [
            {
                "query": "卡号CARD001，查一下余额",
                "expect_keywords": ["余额", "CARD001", "元"],
                "description": "第1轮: 带卡号查余额",
            },
            {
                "query": "消费记录呢？",
                "expect_keywords": ["消费", "记录"],
                "description": "第2轮: 不带卡号查消费 → 看是否记住 CARD001",
            },
            {
                "query": "有什么套餐？",
                "expect_keywords": ["套餐", "元"],
                "description": "第3轮: 不带卡号查套餐 → 看是否记住 CARD001",
            },
        ],
    },
    {
        "name": "场景2: 运维多轮 — 同意图上下文保持",
        "description": "先报障(带机器号)，再请求重启(不带机器号)",
        "turns": [
            {
                "query": "PC003蓝屏了",
                "expect_keywords": ["工单", "报障", "PC003", "TK"],
                "description": "第1轮: 报障带机器号",
            },
            {
                "query": "帮我重启一下这台电脑",
                "expect_keywords": ["重启", "PC003"],
                "description": "第2轮: 重启不带机器号 → 看是否记住 PC003",
            },
        ],
    },
    {
        "name": "场景3: 跨意图切换 — 上下文是否丢失",
        "description": "从计费切换到运维再切回计费，看参数是否保留",
        "turns": [
            {
                "query": "卡号CARD002，查余额",
                "expect_keywords": ["余额", "CARD002"],
                "description": "第1轮: 计费 — 带卡号",
            },
            {
                "query": "PC005电脑死机了",
                "expect_keywords": ["工单", "报障", "PC005"],
                "description": "第2轮: 切换到运维",
            },
            {
                "query": "我卡里还剩多少钱？",
                "expect_keywords": ["余额", "元"],
                "description": "第3轮: 切回计费 → 看是否还记得 CARD002",
            },
        ],
    },
    {
        "name": "场景4: 闲聊后回归 — 上下文持久性",
        "description": "中间插入闲聊/FAQ，再回到之前的话题",
        "turns": [
            {
                "query": "卡号CARD001查余额",
                "expect_keywords": ["余额", "CARD001"],
                "description": "第1轮: 计费查询",
            },
            {
                "query": "WiFi密码是多少？",
                "expect_keywords": ["8claw2024", "wifi", "密码"],
                "description": "第2轮: FAQ 闲聊",
            },
            {
                "query": "推荐个FPS游戏",
                "expect_keywords": None,
                "description": "第3轮: 游戏推荐",
            },
            {
                "query": "刚才说我卡里多少钱来着？",
                "expect_keywords": ["余额", "元"],
                "description": "第4轮: 回到计费 → 看是否还记得",
            },
        ],
    },
    {
        "name": "场景5: 长对话延迟测试 — 8轮连续",
        "description": "连续8轮对话，测试延迟是否明显增加",
        "turns": [
            {"query": "卡号CARD001查余额", "expect_keywords": ["余额"], "description": "轮1"},
            {"query": "消费记录呢", "expect_keywords": ["消费"], "description": "轮2"},
            {"query": "有什么套餐", "expect_keywords": ["套餐"], "description": "轮3"},
            {"query": "WiFi密码多少", "expect_keywords": ["密码"], "description": "轮4"},
            {"query": "推荐个游戏", "expect_keywords": None, "description": "轮5"},
            {"query": "有什么好吃的", "expect_keywords": ["商品", "元", "泡面", "可乐"], "description": "轮6"},
            {"query": "PC001卡了", "expect_keywords": ["报障", "工单", "PC001"], "description": "轮7"},
            {"query": "我卡里还剩多少钱", "expect_keywords": ["余额"], "description": "轮8: 回忆卡号"},
        ],
    },
]


def run_multi_turn_test(test_case: dict) -> dict:
    """运行一个多轮对话测试场景，返回结果"""
    print(f"\n{'=' * 60}")
    print(f"  {test_case['name']}")
    print(f"  {test_case['description']}")
    print(f"{'=' * 60}")

    conversation_id = ""  # 第一轮为空，后续传入返回的 id
    results = []
    latencies = []

    for i, turn in enumerate(test_case["turns"], 1):
        print(f"\n  [{i}/{len(test_case['turns'])}] {turn['description']}")
        print(f"  用户: {turn['query']}")

        start = time.time()
        data = send_message(turn["query"], conversation_id=conversation_id)
        elapsed = time.time() - start
        latencies.append(elapsed)

        if "error" in data:
            print(f"  ❌ ERROR: {data['error']}")
            results.append({"turn": i, "status": "ERROR", "error": data["error"], "latency": elapsed})
            continue

        # 获取 conversation_id 用于下一轮
        conversation_id = data.get("conversation_id", "")
        answer = data.get("answer", "")
        display = answer.replace("\n", " ")[:150]

        keywords = turn.get("expect_keywords")
        passed = check_keywords(answer, keywords)

        if passed:
            print(f"  ✅ PASS ({elapsed:.1f}s)")
            print(f"  助手: {display}")
        else:
            kw_str = ", ".join(keywords) if keywords else "(任意)"
            print(f"  ❌ FAIL ({elapsed:.1f}s) — 未匹配: [{kw_str}]")
            print(f"  助手: {display}")

        results.append({
            "turn": i,
            "status": "PASS" if passed else "FAIL",
            "query": turn["query"],
            "answer": answer[:300],
            "latency": elapsed,
            "conversation_id": conversation_id,
        })

    return {
        "name": test_case["name"],
        "results": results,
        "latencies": latencies,
        "all_passed": all(r["status"] == "PASS" for r in results),
    }


def run_all():
    print("=" * 60)
    print("  8claw v4 — 多轮对话上下文探索测试")
    print("=" * 60)

    # 预检
    print("\n[预检] 检查 Dify API 连通性...")
    try:
        req = urllib.request.Request(
            f"{BASE_URL}/parameters",
            headers={"Authorization": f"Bearer {API_KEY}"},
        )
        with urllib.request.urlopen(req, timeout=10) as r:
            print(f"[预检] ✅ API 连通正常 (HTTP {r.status})")
    except Exception as e:
        print(f"[预检] ❌ API 不可达: {e}")
        sys.exit(1)

    all_results = []
    for test_case in MULTI_TURN_TESTS:
        result = run_multi_turn_test(test_case)
        all_results.append(result)

    # ============ 汇总 ============
    print("\n\n" + "=" * 60)
    print("  探索结果汇总")
    print("=" * 60)

    total_turns = 0
    total_passed = 0

    for r in all_results:
        scenario_turns = len(r["results"])
        scenario_passed = sum(1 for t in r["results"] if t["status"] == "PASS")
        total_turns += scenario_turns
        total_passed += scenario_passed
        status_icon = "✅" if r["all_passed"] else "❌"
        avg_lat = sum(r["latencies"]) / len(r["latencies"]) if r["latencies"] else 0
        print(f"\n  {status_icon} {r['name']}")
        print(f"     通过: {scenario_passed}/{scenario_turns}  平均延迟: {avg_lat:.1f}s")

        # 显示延迟趋势（长对话场景关注）
        if len(r["latencies"]) >= 4:
            lat_str = " → ".join(f"{l:.1f}s" for l in r["latencies"])
            print(f"     延迟趋势: {lat_str}")

    print(f"\n{'=' * 60}")
    print(f"  总计: {total_passed}/{total_turns} 轮通过")
    print(f"  通过率: {total_passed/total_turns*100:.1f}%" if total_turns else "")
    print(f"{'=' * 60}")

    # 关键发现
    print("\n--- 关键发现 ---")
    print("  请根据以上结果回答：")
    print("  1. 同意图多轮: 不提供卡号时，Agent 是否自动使用上一轮的卡号？")
    print("  2. 跨意图切换: 切换意图后再切回来，参数是否还保留？")
    print("  3. 延迟趋势: 随着对话轮数增加，响应时间是否显著增长？")
    print("  4. conversation_id: Dify 是否正确返回并复用？")

    return all_results


if __name__ == "__main__":
    run_all()
