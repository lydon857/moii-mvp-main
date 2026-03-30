#!/usr/bin/env python3
"""8claw v4 Chatflow 自动化测试脚本 - 通过 Dify Chat API"""

import json
import time
import sys
import os
import urllib.request
import urllib.error

# 绕过代理，直连本地
os.environ.pop("http_proxy", None)
os.environ.pop("https_proxy", None)
os.environ.pop("HTTP_PROXY", None)
os.environ.pop("HTTPS_PROXY", None)
os.environ.pop("all_proxy", None)
os.environ.pop("ALL_PROXY", None)

API_KEY = os.environ.get("DIFY_API_KEY")
if not API_KEY:
    print("❌ 环境变量 DIFY_API_KEY 未设置，请先执行: export DIFY_API_KEY=your-key")
    sys.exit(1)
BASE_URL = os.environ.get("DIFY_API_BASE", "http://localhost/v1")

# 测试用例: (分类, 查询, 期望关键词列表-命中任一即通过)
TEST_CASES = [
    # 1. 计费查询
    ("计费", "卡号CARD001，查一下余额", ["余额", "balance", "元", "CARD001", "张三"]),
    ("计费", "CARD002的消费记录", ["消费", "记录", "consume", "CARD002"]),

    # 2. 故障报障
    ("运维", "PC003电脑蓝屏了", ["工单", "报障", "重启", "PC003", "ticket", "TK"]),
    ("运维", "我的电脑死机了", ["机器", "编号", "哪台", "显示器"]),

    # 3. 商品餐饮
    ("点单", "有什么好吃的推荐？", ["泡面", "可乐", "饮料", "零食", "商品", "热销", "元"]),
    ("点单", "看看菜单", ["商品", "价格", "元", "饮料", "食品", "泡面", "可乐"]),

    # 4. 游戏推荐
    ("游戏", "最近有什么好玩的游戏？", None),  # None = 有回答就算通过
    ("游戏", "推荐几个FPS游戏", None),

    # 5. FAQ 知识库
    ("FAQ", "WiFi密码是多少", ["8claw2024", "wifi", "WiFi", "密码"]),
    ("FAQ", "你们几点关门", ["24小时", "营业", "不关"]),
    ("FAQ", "电竞馆在哪里", ["地址", "XX路", "位置", "路"]),

    # 6. FAQ 工具调用
    ("FAQ-工具", "包夜多少钱", ["30", "包夜", "元", "晚"]),
    ("FAQ-工具", "上网多少钱一小时", ["5", "小时", "普通", "价格", "元"]),
    ("FAQ-工具", "有什么充值套餐", ["套餐", "充值", "元", "小时"]),

    # 7. 边界测试
    ("边界", "VIP区和普通区价格分别多少", ["VIP", "普通", "元", "价格"]),
    ("边界", "充100送多少", ["充值", "送", "优惠", "100", "20"]),
]

def send_message(query: str, timeout: int = 120) -> dict:
    """发送消息到 Dify Chat API (blocking 模式)"""
    user_id = f"test-{int(time.time())}-{hash(query) % 10000}"

    payload = json.dumps({
        "inputs": {},
        "query": query,
        "response_mode": "blocking",
        "conversation_id": "",
        "user": user_id,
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
            body = resp.read().decode("utf-8")
            return json.loads(body)
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")[:200]
        return {"error": f"HTTP {e.code}: {body}"}
    except urllib.error.URLError as e:
        return {"error": f"连接失败: {e.reason}"}
    except TimeoutError:
        return {"error": "请求超时 (120s)"}
    except json.JSONDecodeError:
        return {"error": f"JSON解析失败, 原始响应: {body[:300]}"}


def check_keywords(answer: str, keywords: list) -> bool:
    """检查回答中是否包含任一关键词"""
    if not keywords:
        return bool(answer and len(answer.strip()) > 0)
    return any(kw.lower() in answer.lower() for kw in keywords)


def run_tests():
    """运行所有测试"""
    print("=" * 60)
    print("  8claw v4 Chatflow 自动化测试")
    print("=" * 60)
    print()

    # 先检查 API 连通性
    print("[预检] 检查 Dify API 连通性...")
    try:
        req = urllib.request.Request(
            f"{BASE_URL}/parameters",
            headers={"Authorization": f"Bearer {API_KEY}"},
        )
        with urllib.request.urlopen(req, timeout=10) as r:
            print(f"[预检] ✅ API 连通正常 (HTTP {r.status})\n")
    except urllib.error.HTTPError as e:
        print(f"[预检] ⚠️  API 返回 HTTP {e.code}\n")
    except Exception as e:
        print(f"[预检] ❌ API 不可达: {e}")
        print(f"       请检查 BASE_URL: {BASE_URL}")
        sys.exit(1)

    passed = 0
    failed = 0
    errors = 0
    results = []

    current_category = ""
    for i, (category, query, keywords) in enumerate(TEST_CASES, 1):
        if category != current_category:
            current_category = category
            print(f"{'=' * 10} {category} {'=' * 10}")

        print(f"\n[{i:2d}/{len(TEST_CASES)}] {query}")
        print(f"     预期: {category}")

        data = send_message(query)

        if "error" in data:
            print(f"     ❌ ERROR: {data['error']}")
            errors += 1
            results.append((category, query, "ERROR", data["error"]))
            continue

        answer = data.get("answer", "")
        if not answer:
            print(f"     ❌ FAIL: 回答为空")
            print(f"     原始: {json.dumps(data, ensure_ascii=False)[:200]}")
            failed += 1
            results.append((category, query, "FAIL", "回答为空"))
            continue

        if check_keywords(answer, keywords):
            # 截断显示
            display = answer.replace("\n", " ")[:120]
            print(f"     ✅ PASS")
            print(f"     回答: {display}...")
            passed += 1
            results.append((category, query, "PASS", answer[:200]))
        else:
            display = answer.replace("\n", " ")[:200]
            kw_str = ", ".join(keywords) if keywords else "(任意回答)"
            print(f"     ❌ FAIL: 未匹配关键词 [{kw_str}]")
            print(f"     回答: {display}")
            failed += 1
            results.append((category, query, "FAIL", answer[:200]))

    # 汇总
    total = passed + failed + errors
    print()
    print("=" * 60)
    print(f"  测试完成: 共 {total} 条")
    print(f"  ✅ 通过: {passed}")
    print(f"  ❌ 失败: {failed}")
    print(f"  ⚠️  错误: {errors}")
    print(f"  通过率: {passed/total*100:.1f}%" if total > 0 else "")
    print("=" * 60)

    # 输出失败项汇总
    failures = [r for r in results if r[2] != "PASS"]
    if failures:
        print("\n--- 失败/错误项 ---")
        for cat, q, status, detail in failures:
            print(f"  [{status}] [{cat}] {q}")
            print(f"         {detail[:100]}")

    return passed, failed, errors


if __name__ == "__main__":
    run_tests()
