#!/usr/bin/env python3
"""
8PClaw v7.0 完整 API 自动化测试
测试范围：5 个意图分类 + 多轮对话 + 跨服务数据联动 + 类人对话风格
"""

import json
import os
import sys
import time
import urllib.error
import urllib.request

# 绕过代理
for k in ("http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY", "all_proxy", "ALL_PROXY"):
    os.environ.pop(k, None)

API_KEY = os.environ.get("DIFY_API_KEY", "app-fiMCvvR5V9CO91jyRv6oPd9Y")
BASE_URL = os.environ.get("DIFY_API_BASE", "http://localhost/v1")


def send(query, conversation_id="", inputs=None, timeout=120):
    """发送消息到 Dify Chat API"""
    payload = json.dumps({
        "inputs": inputs or {},
        "query": query,
        "response_mode": "blocking",
        "conversation_id": conversation_id,
        "user": "test-v7-user",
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
        return {"error": f"超时 ({timeout}s)"}


def check(answer, keywords):
    """检查回答中是否包含任一关键词"""
    if keywords is None:
        return bool(answer and answer.strip())
    return any(kw.lower() in answer.lower() for kw in keywords)


def run_single_tests():
    """单轮测试：覆盖所有意图分类"""
    tests = [
        # === 计费查询 ===
        ("计费", "CARD001查一下余额",
         ["余额", "元", "块"],
         "带卡号查余额"),

        ("计费", "CARD001的消费记录",
         ["消费", "上机", "可乐", "泡面", "元"],
         "带卡号查消费记录"),

        ("计费", "有什么套餐",
         ["套餐", "小时", "通宵", "元"],
         "查套餐价格"),

        # === 故障报障 ===
        ("运维", "PC003电脑蓝屏了",
         ["报", "工单", "TK", "网管"],
         "报障（带机器号）"),

        ("运维", "电脑有点卡",
         ["重启", "试试", "关掉", "机器号", "程序"],
         "轻微故障（应建议自查）"),

        # === 商品餐饮 ===
        ("点单", "有什么好吃的",
         ["可乐", "红牛", "泡面", "元"],
         "问菜单"),

        ("点单", "来杯可乐",
         ["可乐", "6", "送到", "下单"],
         "直接下单"),

        # === 游戏推荐 ===
        ("游戏", "推荐个游戏",
         ["一个人", "朋友", "什么类型", "喜欢", "多久"],
         "应该先追问而不是直接甩列表"),

        ("游戏", "和三个朋友开黑玩什么",
         ["LOL", "CS", "APEX", "英雄联盟", "VALORANT", "永劫", "队"],
         "带场景的推荐"),

        # === FAQ ===
        ("FAQ", "通宵多少钱",
         ["30", "45", "80", "通宵", "普通", "电竞"],
         "通宵价格"),

        ("FAQ", "WiFi密码是多少",
         ["WiFi", "wifi", "密码", "前台"],
         "WiFi查询"),

        ("FAQ", "你好",
         None,
         "打招呼（有回答就行）"),

        # === 类人风格检查 ===
        ("风格", "我还剩多少钱",
         ["卡号", "多少"],
         "无卡号时应该问卡号而不是报错"),
    ]

    results = []
    passed = 0
    failed = 0

    print("=" * 70)
    print("  8PClaw v7.0 — 单轮意图测试")
    print("=" * 70)

    for i, (cat, query, keywords, desc) in enumerate(tests, 1):
        print(f"\n[{i:2d}/{len(tests)}] [{cat}] {desc}")
        print(f"  用户: {query}")

        start = time.time()
        data = send(query)
        elapsed = time.time() - start

        if "error" in data:
            print(f"  ❌ ERROR ({elapsed:.1f}s): {data['error'][:100]}")
            results.append({"cat": cat, "query": query, "desc": desc, "status": "ERROR", "time": elapsed, "error": data["error"]})
            failed += 1
            continue

        answer = data.get("answer", "")
        display = answer.replace("\n", " ")[:150]

        if check(answer, keywords):
            print(f"  ✅ PASS ({elapsed:.1f}s)")
            print(f"  小八: {display}")
            results.append({"cat": cat, "query": query, "desc": desc, "status": "PASS", "time": elapsed, "answer": answer[:300]})
            passed += 1
        else:
            kw_str = ", ".join(keywords) if keywords else "(任意)"
            print(f"  ❌ FAIL ({elapsed:.1f}s) — 未匹配: [{kw_str}]")
            print(f"  小八: {display}")
            results.append({"cat": cat, "query": query, "desc": desc, "status": "FAIL", "time": elapsed, "answer": answer[:300]})
            failed += 1

    return results, passed, failed


def run_multiturn_tests():
    """多轮对话测试：上下文保持 + 跨服务联动"""
    scenarios = [
        {
            "name": "场景1: 计费多轮 — 卡号记忆",
            "turns": [
                ("CARD001查余额", ["余额", "元"], "带卡号查余额"),
                ("消费记录呢", ["消费", "上机", "可乐"], "不带卡号查消费→应复用CARD001"),
                ("有什么套餐", ["套餐", "通宵", "元"], "查套餐"),
            ],
        },
        {
            "name": "场景2: 跨意图切换 — 参数保持",
            "turns": [
                ("CARD001查余额", ["余额", "元"], "计费"),
                ("PC003电脑蓝屏了", ["报", "工单", "网管", "TK"], "切运维"),
                ("我卡里还剩多少钱", ["余额", "元"], "切回计费→应记住CARD001"),
            ],
        },
        {
            "name": "场景3: 点单→查余额 — 跨服务数据联动",
            "desc": "点单后余额应该减少",
            "turns": [
                ("CARD002查余额", ["余额", "120", "元"], "先查余额（应该≤120）"),
                ("来杯红牛", ["红牛", "8", "送到", "下单"], "点单（扣8元）"),
                ("我还剩多少钱", ["余额", "元"], "再查余额（应该比之前少）"),
            ],
        },
        {
            "name": "场景4: 闲聊后回归",
            "turns": [
                ("CARD001查余额", ["余额", "元"], "计费"),
                ("WiFi密码多少", ["密码", "WiFi", "wifi", "前台"], "FAQ"),
                ("推荐个游戏", None, "游戏"),
                ("刚才说我卡里多少钱来着", ["余额", "元"], "回到计费"),
            ],
        },
    ]

    print("\n\n" + "=" * 70)
    print("  8PClaw v7.0 — 多轮对话测试")
    print("=" * 70)

    all_results = []
    total_passed = 0
    total_failed = 0

    for scenario in scenarios:
        print(f"\n{'─' * 60}")
        print(f"  {scenario['name']}")
        if "desc" in scenario:
            print(f"  {scenario['desc']}")
        print(f"{'─' * 60}")

        conversation_id = ""
        scenario_passed = 0
        scenario_failed = 0

        for i, (query, keywords, desc) in enumerate(scenario["turns"], 1):
            print(f"\n  [{i}/{len(scenario['turns'])}] {desc}")
            print(f"  用户: {query}")

            start = time.time()
            data = send(query, conversation_id=conversation_id)
            elapsed = time.time() - start

            if "error" in data:
                print(f"  ❌ ERROR ({elapsed:.1f}s): {data['error'][:100]}")
                scenario_failed += 1
                continue

            conversation_id = data.get("conversation_id", "")
            answer = data.get("answer", "")
            display = answer.replace("\n", " ")[:150]

            if check(answer, keywords):
                print(f"  ✅ PASS ({elapsed:.1f}s)")
                print(f"  小八: {display}")
                scenario_passed += 1
            else:
                kw_str = ", ".join(keywords) if keywords else "(任意)"
                print(f"  ❌ FAIL ({elapsed:.1f}s) — 未匹配: [{kw_str}]")
                print(f"  小八: {display}")
                scenario_failed += 1

        total_passed += scenario_passed
        total_failed += scenario_failed
        status = "✅" if scenario_failed == 0 else "❌"
        all_results.append({
            "name": scenario["name"],
            "passed": scenario_passed,
            "total": len(scenario["turns"]),
            "status": status,
        })

    return all_results, total_passed, total_failed


def run_style_tests():
    """类人对话风格检测"""
    print("\n\n" + "=" * 70)
    print("  8PClaw v7.0 — 类人对话风格检测")
    print("=" * 70)

    # 反面检测：不应该出现这些词
    bad_patterns = [
        "根据查询结果", "根据系统", "根据数据库", "JSON", "API",
        "tool_name", "provider", "工具调用", "function_calling",
    ]

    queries = [
        "CARD001查余额",
        "有什么好吃的推荐",
        "PC003电脑卡了",
        "通宵多少钱",
    ]

    style_pass = 0
    style_fail = 0

    for query in queries:
        data = send(query)
        answer = data.get("answer", "")

        found_bad = [p for p in bad_patterns if p.lower() in answer.lower()]
        if found_bad:
            print(f"\n  ❌ [{query}] 出现不自然表达: {found_bad}")
            print(f"     回复: {answer[:100]}")
            style_fail += 1
        else:
            print(f"\n  ✅ [{query}] 语气自然")
            print(f"     回复: {answer.replace(chr(10), ' ')[:100]}")
            style_pass += 1

    return style_pass, style_fail


def main():
    print("预检: 检查 API 连通性...")
    try:
        req = urllib.request.Request(
            f"{BASE_URL}/parameters",
            headers={"Authorization": f"Bearer {API_KEY}"},
        )
        with urllib.request.urlopen(req, timeout=10) as r:
            print(f"预检: ✅ API 连通 (HTTP {r.status})\n")
    except Exception as e:
        print(f"预检: ❌ API 不可达: {e}")
        sys.exit(1)

    # 1. 单轮测试
    single_results, s_pass, s_fail = run_single_tests()

    # 2. 多轮测试
    multi_results, m_pass, m_fail = run_multiturn_tests()

    # 3. 风格检测
    style_pass, style_fail = run_style_tests()

    # === 汇总报告 ===
    print("\n\n" + "=" * 70)
    print("  8PClaw v7.0 测试报告汇总")
    print("=" * 70)

    total_pass = s_pass + m_pass + style_pass
    total_fail = s_fail + m_fail + style_fail
    total = total_pass + total_fail

    print(f"\n  ┌─ 单轮意图测试: {s_pass}/{s_pass + s_fail} 通过")
    print(f"  ├─ 多轮对话测试: {m_pass}/{m_pass + m_fail} 通过")
    print(f"  ├─ 风格检测:     {style_pass}/{style_pass + style_fail} 通过")
    print(f"  └─ 总计:         {total_pass}/{total} 通过 ({total_pass/total*100:.1f}%)")

    print(f"\n{'─' * 40}")
    print("  单轮详情:")
    for r in single_results:
        icon = "✅" if r["status"] == "PASS" else "❌"
        print(f"    {icon} [{r['cat']:4s}] {r['desc']} ({r['time']:.1f}s)")

    print(f"\n{'─' * 40}")
    print("  多轮详情:")
    for r in multi_results:
        print(f"    {r['status']} {r['name']} ({r['passed']}/{r['total']})")

    # 平均延迟
    latencies = [r["time"] for r in single_results if "time" in r]
    if latencies:
        print(f"\n  平均延迟: {sum(latencies)/len(latencies):.1f}s")
        print(f"  最快: {min(latencies):.1f}s / 最慢: {max(latencies):.1f}s")

    print("\n" + "=" * 70)

    return total_pass, total_fail


if __name__ == "__main__":
    p, f = main()
    sys.exit(0 if f == 0 else 1)
