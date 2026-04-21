#!/usr/bin/env python3
"""
8PClaw v8 LangGraph 混合架构 API 自动化测试
测试范围：
  1. 健康检查 + 图结构
  2. 5 个意图分类（单轮）
  3. 多步规划（v7 做不到的跨域编排）
  4. 多轮对话（追问 + 上下文保持）
  5. 流式响应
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

BASE_URL = os.environ.get("LANGGRAPH_API_BASE", "http://localhost:8100")


# ═══════════════════════════════════════════════════════════
# 工具函数
# ═══════════════════════════════════════════════════════════

def send(query, conversation_id="", inputs=None, timeout=120):
    """发送消息到 LangGraph Server（Dify 兼容格式）"""
    payload = json.dumps({
        "inputs": inputs or {},
        "query": query,
        "response_mode": "blocking",
        "conversation_id": conversation_id,
        "user": "test-v8-user",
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


def send_stream(query, conversation_id="", inputs=None, timeout=120):
    """发送流式请求，收集所有 SSE 事件"""
    payload = json.dumps({
        "inputs": inputs or {},
        "query": query,
        "response_mode": "streaming",
        "conversation_id": conversation_id,
        "user": "test-v8-user",
    }).encode("utf-8")

    req = urllib.request.Request(
        f"{BASE_URL}/v1/chat-messages",
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    events = []
    full_answer = ""
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            buffer = ""
            for line in resp:
                line = line.decode("utf-8")
                buffer += line
                if line.strip() == "":
                    # 解析 SSE 事件
                    event_type = ""
                    data_str = ""
                    for part in buffer.strip().split("\n"):
                        if part.startswith("event:"):
                            event_type = part[6:].strip()
                        elif part.startswith("data:"):
                            data_str = part[5:].strip()
                    if event_type and data_str:
                        try:
                            data = json.loads(data_str)
                            events.append({"event": event_type, "data": data})
                            if event_type == "message" and "answer" in data:
                                full_answer += data["answer"]
                        except json.JSONDecodeError:
                            pass
                    buffer = ""
    except Exception as e:
        return {"error": str(e), "events": events, "answer": full_answer}

    return {"events": events, "answer": full_answer}


def check(answer, keywords):
    """检查回答中是否包含任一关键词"""
    if not answer:
        return False
    if keywords is None:
        return bool(answer.strip())
    a = answer.lower().replace("块", "元")
    return any(kw.lower() in a for kw in keywords)


def health_check():
    """检查服务是否可用"""
    try:
        req = urllib.request.Request(f"{BASE_URL}/health")
        with urllib.request.urlopen(req, timeout=5) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            return data.get("status") == "ok"
    except Exception:
        return False


# ═══════════════════════════════════════════════════════════
# 测试用例
# ═══════════════════════════════════════════════════════════

def run_health_tests():
    """Phase 0: 健康检查"""
    tests = []

    # 健康接口
    ok = health_check()
    tests.append(("健康检查", "/health", ok, "返回 status=ok"))

    # 图结构
    try:
        req = urllib.request.Request(f"{BASE_URL}/v1/graph")
        with urllib.request.urlopen(req, timeout=5) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            nodes = data.get("nodes", [])
            has_all = all(n in nodes for n in ["intake", "router", "dispatcher", "aggregator"])
            tests.append(("图结构", "/v1/graph", has_all, f"nodes={nodes}"))
    except Exception as e:
        tests.append(("图结构", "/v1/graph", False, str(e)))

    return tests


def run_single_tests():
    """Phase 1: 单轮测试 — 覆盖所有意图"""
    tests = [
        # === 计费 ===
        ("计费", "CARD001查一下余额",
         ["余额", "元", "块", "剩"],
         "带卡号查余额"),

        ("计费", "CARD001的消费记录",
         ["消费", "上机", "元"],
         "带卡号查消费记录"),

        ("计费", "有什么套餐",
         ["套餐", "小时", "通宵", "元", "价"],
         "查套餐价格"),

        # === 故障 ===
        ("故障", "PC003电脑蓝屏了",
         ["报", "工单", "网管", "修"],
         "报障 — 蓝屏"),

        ("故障", "PC003电脑好卡",
         ["卡", "关", "程序", "重启", "试试"],
         "小故障 — 建议自查"),

        # === 餐饮 ===
        ("餐饮", "有什么吃的",
         ["菜单", "吃", "喝", "泡面", "可乐", "元"],
         "查菜单"),

        ("餐饮", "来杯可乐",
         ["可乐", "元", "下单", "好"],
         "点单 — 可乐"),

        # === 游戏推荐 ===
        ("游戏", "和朋友开黑玩什么好",
         ["游戏", "推荐", "开黑", "英雄", "CS", "联盟"],
         "开黑推荐"),

        ("游戏", "推荐个单机大作",
         ["游戏", "单机", "推荐"],
         "单机推荐"),

        # === FAQ ===
        ("FAQ", "WiFi密码是多少",
         ["WiFi", "密码", "前台", "wifi"],
         "WiFi 密码"),

        ("FAQ", "通宵多少钱",
         ["通宵", "元", "块", "价"],
         "通宵价格"),

        ("FAQ", "营业到几点",
         ["24", "营业", "小时", "全天"],
         "营业时间"),

        # === 闲聊 ===
        ("闲聊", "你好",
         None,  # 只要有回复就行
         "打招呼"),
    ]

    results = []
    for intent, query, keywords, desc in tests:
        resp = send(query)
        if "error" in resp:
            results.append((intent, desc, False, resp["error"]))
            continue
        answer = resp.get("answer", "")
        ok = check(answer, keywords)
        short = answer[:80].replace("\n", " ")
        results.append((intent, desc, ok, short))

    return results


def run_planning_tests():
    """Phase 2: 多步规划测试（v7 做不到的跨域编排）"""
    tests = [
        # 余额 + 套餐（同域多步）
        ("多步-计费", "CARD001查余额，顺便看看有什么通宵套餐",
         ["余额", "元", "通宵"],
         "余额+套餐同时查"),

        # 游戏推荐 + 餐饮（跨域）
        ("多步-跨域", "推荐个适合4人开黑的游戏，再来4杯可乐",
         ["游戏", "可乐"],
         "游戏推荐+点餐"),

        # 故障 + 计费（跨域）
        ("多步-跨域", "PC003电脑卡了，顺便查一下CARD001余额",
         ["卡", "余额"],
         "故障+余额"),
    ]

    results = []
    for intent, query, keywords, desc in tests:
        resp = send(query)
        if "error" in resp:
            results.append((intent, desc, False, resp["error"]))
            continue
        answer = resp.get("answer", "")
        ok = check(answer, keywords)
        short = answer[:100].replace("\n", " ")
        results.append((intent, desc, ok, short))

    return results


def run_streaming_test():
    """Phase 3: 流式响应测试"""
    results = []

    resp = send_stream("你好呀")
    if "error" in resp and not resp.get("answer"):
        results.append(("流式", "SSE基本流", False, resp["error"]))
        return results

    events = resp.get("events", [])
    answer = resp.get("answer", "")
    event_types = [e["event"] for e in events]

    # 检查：有 message 事件且有回复内容
    has_message = "message" in event_types
    has_end = "message_end" in event_types
    has_answer = bool(answer.strip())

    results.append(("流式", "有message事件", has_message, f"events: {event_types[:5]}"))
    results.append(("流式", "有message_end事件", has_end, f"events: {event_types[-3:]}"))
    results.append(("流式", "拼接后有回复", has_answer, answer[:60].replace("\n", " ")))

    return results


def run_context_tests():
    """Phase 4: 多轮上下文测试"""
    results = []

    # 第1轮：查余额（提供卡号）
    r1 = send("CARD001查余额")
    if "error" in r1:
        results.append(("多轮", "第1轮-查余额", False, r1["error"]))
        return results

    conv_id = r1.get("conversation_id", "")
    a1 = r1.get("answer", "")
    ok1 = check(a1, ["余额", "元", "块"])
    results.append(("多轮", "第1轮-查余额", ok1, a1[:60].replace("\n", " ")))

    # 第2轮：追问（不重复卡号，测试上下文保持）
    r2 = send("消费记录呢", conversation_id=conv_id)
    if "error" in r2:
        results.append(("多轮", "第2轮-追问消费", False, r2["error"]))
        return results

    a2 = r2.get("answer", "")
    # 追问应该能理解是在问消费记录
    ok2 = check(a2, ["消费", "元", "记录", "上机", "卡号"])
    results.append(("多轮", "第2轮-追问消费", ok2, a2[:60].replace("\n", " ")))

    return results


# ═══════════════════════════════════════════════════════════
# 执行入口
# ═══════════════════════════════════════════════════════════

def main():
    print("=" * 70)
    print("  8PClaw v8 LangGraph 混合架构 — API 自动化测试")
    print(f"  目标: {BASE_URL}")
    print("=" * 70)

    # 等待服务就绪
    print("\n⏳ 等待服务启动...")
    for i in range(30):
        if health_check():
            print("✅ 服务就绪")
            break
        time.sleep(2)
    else:
        print("❌ 服务未就绪，退出")
        sys.exit(1)

    all_results = []
    total_pass = 0
    total_fail = 0

    # Phase 0: 健康检查
    print("\n" + "─" * 70)
    print("Phase 0: 健康检查")
    print("─" * 70)
    for name, path, ok, detail in run_health_tests():
        status = "✅" if ok else "❌"
        print(f"  {status} [{name}] {path} — {detail}")
        all_results.append(ok)
        if ok:
            total_pass += 1
        else:
            total_fail += 1

    # Phase 1: 单轮测试
    print("\n" + "─" * 70)
    print("Phase 1: 单轮意图测试（13 个用例）")
    print("─" * 70)
    for intent, desc, ok, detail in run_single_tests():
        status = "✅" if ok else "❌"
        print(f"  {status} [{intent}] {desc}")
        print(f"       → {detail}")
        all_results.append(ok)
        if ok:
            total_pass += 1
        else:
            total_fail += 1

    # Phase 2: 多步规划
    print("\n" + "─" * 70)
    print("Phase 2: 多步规划测试（3 个用例）")
    print("─" * 70)
    for intent, desc, ok, detail in run_planning_tests():
        status = "✅" if ok else "❌"
        print(f"  {status} [{intent}] {desc}")
        print(f"       → {detail}")
        all_results.append(ok)
        if ok:
            total_pass += 1
        else:
            total_fail += 1

    # Phase 3: 流式
    print("\n" + "─" * 70)
    print("Phase 3: 流式响应测试")
    print("─" * 70)
    for intent, desc, ok, detail in run_streaming_test():
        status = "✅" if ok else "❌"
        print(f"  {status} [{intent}] {desc} — {detail}")
        all_results.append(ok)
        if ok:
            total_pass += 1
        else:
            total_fail += 1

    # Phase 4: 多轮
    print("\n" + "─" * 70)
    print("Phase 4: 多轮上下文测试")
    print("─" * 70)
    for intent, desc, ok, detail in run_context_tests():
        status = "✅" if ok else "❌"
        print(f"  {status} [{intent}] {desc}")
        print(f"       → {detail}")
        all_results.append(ok)
        if ok:
            total_pass += 1
        else:
            total_fail += 1

    # 汇总
    print("\n" + "=" * 70)
    print(f"  总计: {total_pass + total_fail} 个用例  |  ✅ {total_pass} 通过  |  ❌ {total_fail} 失败")
    rate = total_pass / (total_pass + total_fail) * 100 if (total_pass + total_fail) else 0
    print(f"  通过率: {rate:.0f}%")
    print("=" * 70)

    sys.exit(0 if total_fail == 0 else 1)


if __name__ == "__main__":
    main()
