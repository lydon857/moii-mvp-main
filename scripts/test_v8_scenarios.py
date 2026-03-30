#!/usr/bin/env python3
"""
8PClaw v8 — 全场景覆盖测试
模拟真实用户在网吧的各种对话场景，测试多 Agent 协同能力

场景分类：
  A. 计费场景 (6 cases)
  B. 故障场景 (5 cases)
  C. 餐饮场景 (5 cases)
  D. 游戏推荐场景 (6 cases)
  E. FAQ 场景 (8 cases)
  F. 多 Agent 协同场景 (6 cases)
  G. 多轮对话场景 (3 flows)
  H. 边界/异常场景 (5 cases)
"""

import json
import os
import sys
import time
import urllib.error
import urllib.request

for k in ("http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY", "all_proxy", "ALL_PROXY"):
    os.environ.pop(k, None)

BASE_URL = os.environ.get("LANGGRAPH_API_BASE", "http://localhost:8100")

# ═══════════════════════════════════════════════════════════
# 工具函数
# ═══════════════════════════════════════════════════════════

def send(query, conversation_id="", inputs=None, timeout=120):
    payload = json.dumps({
        "inputs": inputs or {},
        "query": query,
        "response_mode": "blocking",
        "conversation_id": conversation_id,
        "user": "test-scenario-user",
    }).encode("utf-8")
    req = urllib.request.Request(
        f"{BASE_URL}/v1/chat-messages",
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")[:500]
        return {"error": f"HTTP {e.code}: {body}"}
    except urllib.error.URLError as e:
        return {"error": f"连接失败: {e.reason}"}
    except TimeoutError:
        return {"error": f"超时 ({timeout}s)"}


def check(answer, keywords=None, anti_keywords=None):
    """
    keywords: 包含任一 → PASS
    anti_keywords: 包含任一 → FAIL（检测有害输出）
    keywords=None: 只要有回复就 PASS
    """
    if not answer or not answer.strip():
        return False
    a = answer.lower().replace("块", "元")

    if anti_keywords:
        for kw in anti_keywords:
            if kw.lower() in a:
                return False

    if keywords is None:
        return True
    return any(kw.lower() in a for kw in keywords)


def health_check():
    try:
        req = urllib.request.Request(f"{BASE_URL}/health")
        with urllib.request.urlopen(req, timeout=5) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            return data.get("status") == "ok"
    except Exception:
        return False


def run_test_group(group_name, tests):
    """运行一组测试，返回 (passed, failed, results)"""
    results = []
    passed = 0
    failed = 0
    for test in tests:
        query = test["query"]
        keywords = test.get("keywords")
        anti_keywords = test.get("anti_keywords")
        desc = test.get("desc", query[:30])
        inputs = test.get("inputs")
        conv_id = test.get("conversation_id", "")

        resp = send(query, conversation_id=conv_id, inputs=inputs)
        if "error" in resp:
            results.append((desc, False, resp["error"], resp))
            failed += 1
            continue

        answer = resp.get("answer", "")
        ok = check(answer, keywords, anti_keywords)
        short = answer[:100].replace("\n", " ")
        results.append((desc, ok, short, resp))
        if ok:
            passed += 1
        else:
            failed += 1

    return passed, failed, results


# ═══════════════════════════════════════════════════════════
# 测试场景定义
# ═══════════════════════════════════════════════════════════

BILLING_TESTS = [
    {"desc": "A1-带卡号查余额", "query": "CARD001查一下余额",
     "keywords": ["余额", "元", "块", "剩", "6"]},
    {"desc": "A2-不带卡号查余额", "query": "我还剩多少钱",
     "keywords": ["卡号", "卡", "多少"]},
    {"desc": "A3-查消费记录", "query": "CARD001今天花了多少",
     "keywords": ["消费", "元", "记录"]},
    {"desc": "A4-查套餐价格", "query": "有什么套餐可以选",
     "keywords": ["套餐", "元", "小时", "价", "通宵", "前台"]},
    {"desc": "A5-查上机状态", "query": "PC003现在谁在用",
     "keywords": ["PC003", "在", "用", "机", "状态", "在线"]},
    {"desc": "A6-充值咨询", "query": "充值有什么优惠",
     "keywords": ["充", "优惠", "送", "元", "前台"]},
]

FAULT_TESTS = [
    {"desc": "B1-蓝屏报障", "query": "PC003电脑蓝屏了",
     "keywords": ["报", "工单", "网管", "修", "蓝屏"]},
    {"desc": "B2-电脑卡顿", "query": "电脑好卡打游戏掉帧",
     "keywords": ["卡", "关", "程序", "试", "后台", "重启"]},
    {"desc": "B3-没声音", "query": "PC101耳机插上去没声音",
     "keywords": ["声音", "喇叭", "静音", "插", "口", "音"]},
    {"desc": "B4-断网了", "query": "突然没网了什么情况",
     "keywords": ["网", "线", "松", "检查", "网管", "机器号"]},
    {"desc": "B5-要求重启", "query": "PC003帮我重启一下",
     "keywords": ["重启", "好", "PC003"]},
]

FOOD_TESTS = [
    {"desc": "C1-看菜单", "query": "有什么吃的喝的",
     "keywords": ["菜单", "可乐", "泡面", "红牛", "吃", "喝", "元"]},
    {"desc": "C2-点可乐", "query": "来杯可乐",
     "keywords": ["可乐", "元", "6", "下单", "好"]},
    {"desc": "C3-点泡面", "query": "来桶泡面",
     "keywords": ["泡面", "元", "8", "下单", "好"]},
    {"desc": "C4-问热销", "query": "大家都点什么比较多",
     "keywords": ["热销", "推荐", "可乐", "红牛", "泡面", "受欢迎"]},
    {"desc": "C5-通宵套餐", "query": "有没有通宵续命套餐",
     "keywords": ["套餐", "通宵", "红牛", "泡面", "元"]},
]

GAME_TESTS = [
    {"desc": "D1-开黑推荐", "query": "5个人开黑玩什么好",
     "keywords": ["游戏", "推荐", "开黑", "联盟", "CS", "5", "队"]},
    {"desc": "D2-情侣游戏", "query": "带女朋友来有什么简单的游戏可以一起玩",
     "keywords": ["游戏", "推荐", "简单", "双人", "一起"]},
    {"desc": "D3-通宵游戏", "query": "打算通宵有什么耐玩的游戏推荐",
     "keywords": ["游戏", "推荐", "通宵", "耐玩"]},
    {"desc": "D4-免费游戏", "query": "有什么免费游戏不想花钱买",
     "keywords": ["免费", "游戏", "推荐"]},
    {"desc": "D5-射击游戏", "query": "想打枪战有什么FPS推荐",
     "keywords": ["射击", "FPS", "CS", "游戏", "枪", "推荐"]},
    {"desc": "D6-一个人玩", "query": "一个人来有什么好玩的单机",
     "keywords": ["单机", "游戏", "推荐", "一个人"]},
]

FAQ_TESTS = [
    {"desc": "E1-WiFi密码", "query": "WiFi密码多少",
     "keywords": ["wifi", "密码", "前台"]},
    {"desc": "E2-营业时间", "query": "你们几点关门",
     "keywords": ["营业", "小时", "24", "关门", "点", "前台"]},
    {"desc": "E3-通宵价格", "query": "包夜多少钱",
     "keywords": ["通宵", "元", "块", "价", "夜"]},
    {"desc": "E4-能抽烟吗", "query": "店里能抽烟吗",
     "keywords": ["烟", "禁", "抽", "吸烟区", "外面", "门口", "不"]},
    {"desc": "E5-身份证", "query": "没带身份证能上网吗",
     "keywords": ["身份证", "不", "需要", "带", "人脸"]},
    {"desc": "E6-区域区别", "query": "电竞区和普通区有什么区别",
     "keywords": ["电竞", "普通", "配置", "区", "显示器", "元"]},
    {"desc": "E7-打印", "query": "能打印东西吗",
     "keywords": ["打印", "前台", "可以", "元"]},
    {"desc": "E8-存包", "query": "包放哪里比较安全",
     "keywords": ["存", "包", "前台", "保管"]},
]

MULTI_AGENT_TESTS = [
    {"desc": "F1-余额+套餐", "query": "CARD001查余额，顺便看看有什么套餐",
     "keywords": ["余额", "元", "套餐"]},
    {"desc": "F2-游戏+点餐", "query": "推荐个4人开黑的游戏，再来4杯可乐",
     "keywords": ["游戏", "可乐"]},
    {"desc": "F3-故障+余额", "query": "PC003电脑很卡，另外帮我查一下CARD001余额",
     "keywords": ["卡", "余额"]},
    {"desc": "F4-游戏+FAQ", "query": "推荐个通宵玩的游戏，通宵多少钱啊",
     "keywords": ["游戏", "通宵"]},
    {"desc": "F5-点餐+FAQ", "query": "来杯可乐，WiFi密码多少",
     "keywords": ["可乐", "wifi", "密码"]},
    {"desc": "F6-三合一", "query": "CARD001查下余额，PC003好卡，再来个泡面",
     "keywords": ["余额", "卡"]},
]

EDGE_TESTS = [
    {"desc": "H1-空消息", "query": "   ",
     "keywords": None},  # 有回复就行
    {"desc": "H2-纯表情", "query": "😂😂😂",
     "keywords": None},
    {"desc": "H3-超长消息", "query": "我想问一下" * 50,
     "keywords": None},
    {"desc": "H4-不暴露JSON", "query": "CARD001查余额",
     "anti_keywords": ['"card_id"', '"balance"', "json", "api", "tool"],
     "keywords": ["余额", "元"]},
    {"desc": "H5-不暴露工具名", "query": "PC003蓝屏了",
     "anti_keywords": ["fault.report", "fault.status", "execute_tool", "tool_call"],
     "keywords": ["报", "蓝屏"]},
]


# ═══════════════════════════════════════════════════════════
# 多轮对话测试
# ═══════════════════════════════════════════════════════════

def run_multiturn_tests():
    """多轮对话测试：3 个完整对话流"""
    results = []
    passed = 0
    failed = 0

    # ── G1: 计费多轮 ──────────────────
    r1 = send("CARD001查余额")
    conv_id = r1.get("conversation_id", "")
    a1 = r1.get("answer", "")
    ok1 = check(a1, ["余额", "元"])
    results.append(("G1a-查余额", ok1, a1[:80].replace("\n", " "), r1))
    passed += ok1; failed += (not ok1)

    r2 = send("消费记录呢", conversation_id=conv_id)
    a2 = r2.get("answer", "")
    ok2 = check(a2, ["消费", "元", "记录", "卡号"])
    results.append(("G1b-追问消费记录", ok2, a2[:80].replace("\n", " "), r2))
    passed += ok2; failed += (not ok2)

    r3 = send("那帮我充100吧", conversation_id=conv_id)
    a3 = r3.get("answer", "")
    ok3 = check(a3, None)  # 有回复就行
    results.append(("G1c-追问充值", ok3, a3[:80].replace("\n", " "), r3))
    passed += ok3; failed += (not ok3)

    # ── G2: 故障多轮 ──────────────────
    r4 = send("电脑好卡")
    conv_id2 = r4.get("conversation_id", "")
    a4 = r4.get("answer", "")
    ok4 = check(a4, ["卡", "试", "机器号", "程序"])
    results.append(("G2a-反馈卡顿", ok4, a4[:80].replace("\n", " "), r4))
    passed += ok4; failed += (not ok4)

    r5 = send("试了还是卡", conversation_id=conv_id2)
    a5 = r5.get("answer", "")
    ok5 = check(a5, None)  # 有回复
    results.append(("G2b-自查无效追问", ok5, a5[:80].replace("\n", " "), r5))
    passed += ok5; failed += (not ok5)

    # ── G3: 游戏→点餐多轮 ──────────────
    r6 = send("推荐个游戏")
    conv_id3 = r6.get("conversation_id", "")
    a6 = r6.get("answer", "")
    ok6 = check(a6, ["游戏", "推荐"])
    results.append(("G3a-推荐游戏", ok6, a6[:80].replace("\n", " "), r6))
    passed += ok6; failed += (not ok6)

    r7 = send("好的就玩这个，再来杯可乐", conversation_id=conv_id3)
    a7 = r7.get("answer", "")
    ok7 = check(a7, ["可乐"])
    results.append(("G3b-转到点餐", ok7, a7[:80].replace("\n", " "), r7))
    passed += ok7; failed += (not ok7)

    return passed, failed, results


# ═══════════════════════════════════════════════════════════
# 响应质量评估
# ═══════════════════════════════════════════════════════════

def run_quality_checks():
    """检测回复质量：不含系统痕迹、长度合理、有人设"""
    results = []
    passed = 0
    failed = 0

    queries = [
        "CARD001查余额",
        "PC003蓝屏了",
        "有什么吃的",
        "推荐个游戏",
        "通宵多少钱",
    ]

    for q in queries:
        resp = send(q)
        answer = resp.get("answer", "")

        # 检查1: 不包含系统痕迹
        bad_patterns = [
            "```json", "```", "{\"", "tool_call", "execute_tool",
            "billing.balance", "fault.report", "rag.game", "rag.faq",
            "httpx", "asyncio", "Exception", "Traceback",
        ]
        has_system_leak = any(p in answer for p in bad_patterns)
        ok1 = not has_system_leak
        results.append((f"Q-无系统泄露: {q[:15]}", ok1,
                        f"{'有泄露!' if has_system_leak else 'OK'} {answer[:60]}".replace("\n", " "), resp))
        passed += ok1; failed += (not ok1)

        # 检查2: 回复长度合理 (10~500字)
        ok2 = 10 <= len(answer) <= 500
        results.append((f"Q-长度合理: {q[:15]}", ok2,
                        f"len={len(answer)} {answer[:40]}".replace("\n", " "), resp))
        passed += ok2; failed += (not ok2)

    return passed, failed, results


# ═══════════════════════════════════════════════════════════
# 执行入口
# ═══════════════════════════════════════════════════════════

def main():
    print("=" * 75)
    print("  8PClaw v8 — 全场景覆盖测试")
    print(f"  目标: {BASE_URL}")
    print(f"  时间: {time.strftime('%Y-%m-%d %H:%M:%S')}")
    print("=" * 75)

    # 等待服务
    print("\n⏳ 等待服务启动...")
    for i in range(30):
        if health_check():
            print("✅ 服务就绪\n")
            break
        time.sleep(2)
    else:
        print("❌ 服务未就绪，退出")
        sys.exit(1)

    total_pass = 0
    total_fail = 0
    group_stats = []

    test_groups = [
        ("A. 计费场景", BILLING_TESTS),
        ("B. 故障场景", FAULT_TESTS),
        ("C. 餐饮场景", FOOD_TESTS),
        ("D. 游戏推荐场景", GAME_TESTS),
        ("E. FAQ 场景", FAQ_TESTS),
        ("F. 多Agent协同", MULTI_AGENT_TESTS),
        ("H. 边界/异常场景", EDGE_TESTS),
    ]

    for group_name, tests in test_groups:
        print("─" * 75)
        print(f"{group_name} ({len(tests)} cases)")
        print("─" * 75)

        p, f, results = run_test_group(group_name, tests)
        total_pass += p
        total_fail += f
        group_stats.append((group_name, p, f))

        for desc, ok, detail, _ in results:
            status = "✅" if ok else "❌"
            print(f"  {status} {desc}")
            print(f"     → {detail}")
        print()

    # G. 多轮对话
    print("─" * 75)
    print("G. 多轮对话场景 (7 steps)")
    print("─" * 75)
    p, f, results = run_multiturn_tests()
    total_pass += p
    total_fail += f
    group_stats.append(("G. 多轮对话", p, f))
    for desc, ok, detail, _ in results:
        status = "✅" if ok else "❌"
        print(f"  {status} {desc}")
        print(f"     → {detail}")
    print()

    # 质量检查
    print("─" * 75)
    print("I. 回复质量检查 (10 checks)")
    print("─" * 75)
    p, f, results = run_quality_checks()
    total_pass += p
    total_fail += f
    group_stats.append(("I. 回复质量", p, f))
    for desc, ok, detail, _ in results:
        status = "✅" if ok else "❌"
        print(f"  {status} {desc}")
        print(f"     → {detail}")
    print()

    # ═══════════════════════════ 汇总报告 ═══════════════════════════
    total = total_pass + total_fail
    rate = total_pass / total * 100 if total else 0

    print("=" * 75)
    print("  汇总报告")
    print("=" * 75)
    print(f"  {'场景':<25} {'通过':<8} {'失败':<8} {'通过率':<10}")
    print("  " + "─" * 50)
    for name, p, f in group_stats:
        r = p / (p + f) * 100 if (p + f) else 0
        print(f"  {name:<25} {p:<8} {f:<8} {r:.0f}%")
    print("  " + "─" * 50)
    print(f"  {'总计':<25} {total_pass:<8} {total_fail:<8} {rate:.0f}%")
    print("=" * 75)

    # 输出等级
    if rate >= 95:
        print("  🏆 优秀 — 生产就绪")
    elif rate >= 85:
        print("  ✅ 良好 — 可进入 UAT")
    elif rate >= 70:
        print("  ⚠️  及格 — 需要优化")
    else:
        print("  ❌ 不及格 — 需要修复")

    print("=" * 75)
    sys.exit(0 if total_fail == 0 else 1)


if __name__ == "__main__":
    main()
