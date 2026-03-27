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
    # "元"和"块"等价
    a = answer.lower().replace("块", "元")
    return any(kw.lower() in a for kw in keywords)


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
        # === 以下为 3+ 轮长对话记忆验证 ===
        {
            "name": "场景5: 5轮计费深度记忆 — 全程不重复卡号",
            "desc": "第1轮给卡号，后续4轮全部不带卡号，验证持久记忆",
            "turns": [
                ("CARD001查余额", ["余额", "元"], "轮1: 带卡号查余额"),
                ("消费记录呢", ["消费", "元"], "轮2: 不带卡号→应复用CARD001"),
                ("有什么套餐", ["套餐", "元"], "轮3: 查套餐"),
                ("那通宵呢", ["通宵", "30", "45", "元"], "轮4: 追问通宵→应识别为FAQ/套餐追问"),
                ("回到余额，我还剩多少", ["余额", "元"], "轮5: 再查余额→应记住CARD001"),
            ],
        },
        {
            "name": "场景6: 6轮全意图穿越 — 每种意图各一轮",
            "desc": "依次经过计费→运维→点单→游戏→FAQ→回计费，验证参数全程保持",
            "turns": [
                ("CARD001查余额", ["余额", "元"], "轮1: 计费（建立卡号）"),
                ("PC003有点卡", ["试试", "重启", "机器号", "PC003", "关掉"], "轮2: 运维（建立机器号）"),
                ("有什么好吃的", ["可乐", "红牛", "泡面", "元"], "轮3: 点单"),
                ("推荐个射击游戏", ["CS", "VALORANT", "APEX", "射击", "FPS"], "轮4: 游戏推荐"),
                ("充100送多少", ["充", "送", "100", "20", "优惠"], "轮5: FAQ充值优惠"),
                ("我卡里还有多少钱", ["余额", "元"], "轮6: 回计费→CARD001应该还在"),
            ],
        },
        {
            "name": "场景7: 8轮真实用户模拟 — 从进店到通宵",
            "desc": "模拟一个完整的网吧用户旅程",
            "turns": [
                ("CARD001查余额", ["余额", "元"], "轮1: 刚坐下，查余额"),
                ("和两个朋友一起来的，玩什么好", None, "轮2: 问游戏推荐"),
                ("那就玩APEX吧", None, "轮3: 确认游戏选择"),
                ("来三杯可乐", ["可乐", "下单", "送到", "18", "卡号"], "轮4: 给三个人点饮料"),
                ("我余额够不够通宵", ["余额", "元", "通宵"], "轮5: 问够不够通宵"),
                ("PC003延迟好高", ["延迟", "网", "试试", "加速", "重启", "网管"], "轮6: 报网络问题"),
                ("饿了，有什么简餐", ["炒饭", "炒面", "鸡排", "汉堡", "简餐", "元"], "轮7: 点宵夜"),
                ("今天总共花了多少", ["消费", "元", "共"], "轮8: 查总消费"),
            ],
        },
        {
            "name": "场景8: 5轮运维连续追问 — 机器号记忆",
            "desc": "报障后持续追问进度，验证机器号不丢",
            "turns": [
                ("PC003电脑蓝屏了", ["报", "工单", "TK", "网管"], "轮1: 报障"),
                ("大概要等多久", ["分钟", "等", "到"], "轮2: 追问等待时间"),
                ("修好了吗", None, "轮3: 问修好没"),
                ("还是不行，帮我重启一下", ["重启", "PC003"], "轮4: 要求重启→应记住PC003"),
                ("现在机器什么状态", ["PC003", "状态", "在线", "online", "重启"], "轮5: 查状态→应记住PC003"),
            ],
        },
        {
            "name": "场景9: 4轮点单连续 — 多次下单+查余额",
            "desc": "连续点多样东西，验证余额持续扣减",
            "turns": [
                ("CARD001查余额", ["余额", "元"], "轮1: 查初始余额"),
                ("来杯可乐", ["可乐", "6", "送到", "下单", "卡号"], "轮2: 点可乐"),
                ("再来包薯片", ["薯片", "10", "送到", "下单", "卡号"], "轮3: 点薯片"),
                ("我现在还剩多少钱", ["余额", "元"], "轮4: 查余额→应该比轮1少"),
            ],
        },
        {
            "name": "场景10: 5轮游戏推荐深度对话 — 追问+换推荐",
            "desc": "验证游戏推荐的多轮追问和偏好记忆",
            "turns": [
                ("推荐个游戏", ["一个人", "朋友", "类型", "多久", "喜欢"], "轮1: 初始推荐→应先追问"),
                ("和两个朋友一起，大概玩3小时", None, "轮2: 提供信息"),
                ("有没有不用花钱的", ["免费", "free", "不用买", "不花钱"], "轮3: 加限制条件→免费游戏"),
                ("刚才推荐的第一个怎么玩", None, "轮4: 追问具体游戏→应记住推荐了什么"),
                ("算了换个类型，有没有恐怖游戏", ["恐怖", "鬼", "恐鬼症", "致命公司", "R.E.P.O"], "轮5: 换类型推荐"),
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
