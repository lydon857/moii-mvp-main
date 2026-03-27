#!/usr/bin/env python3
"""8PClaw v6.1 完整 API 测试脚本

测试分类：
- A. 单意图测试（5 技能 x 多场景）
- B. 多轮对话测试（上下文记忆）
- C. 跨意图切换测试
- D. 边界/异常测试

使用 Dify Chat API (blocking mode)
"""

import json
import os
import time
import requests
import sys
from dataclasses import dataclass, field
from typing import Optional

API_URL = "http://localhost/v1/chat-messages"
API_KEY = os.environ.get("DIFY_API_KEY")
if not API_KEY:
    raise RuntimeError("环境变量 DIFY_API_KEY 未设置，请先 export DIFY_API_KEY=app-xxx")
HEADERS = {
    "Authorization": f"Bearer {API_KEY}",
    "Content-Type": "application/json",
}


@dataclass
class TestCase:
    id: str
    category: str
    query: str
    keywords: list[str]  # 回复中应包含的关键词（任意一个匹配即通过）
    anti_keywords: list[str] = field(default_factory=list)  # 回复中不应包含的关键词
    inputs: dict = field(default_factory=dict)
    conversation_id: Optional[str] = None  # 多轮对话用


@dataclass
class TestResult:
    test: TestCase
    passed: bool
    answer: str
    conversation_id: str
    duration: float
    error: str = ""


def send_message(query: str, inputs: dict = None, conversation_id: str = None, user: str = "test-v6") -> dict:
    """发送消息到 Dify API"""
    payload = {
        "inputs": inputs or {},
        "query": query,
        "response_mode": "blocking",
        "user": user,
    }
    if conversation_id:
        payload["conversation_id"] = conversation_id

    resp = requests.post(API_URL, headers=HEADERS, json=payload, timeout=60)
    resp.raise_for_status()
    return resp.json()


def check_keywords(answer: str, keywords: list[str], anti_keywords: list[str]) -> tuple[bool, str]:
    """检查回复是否包含期望关键词且不包含反向关键词"""
    answer_lower = answer.lower()

    # 检查正向关键词（任意一个匹配即可）
    if keywords:
        found = any(kw.lower() in answer_lower for kw in keywords)
        if not found:
            return False, f"未找到任何关键词: {keywords}"

    # 检查反向关键词（任何一个出现即失败）
    for akw in anti_keywords:
        if akw.lower() in answer_lower:
            return False, f"包含不应出现的关键词: {akw}"

    return True, ""


def run_test(test: TestCase) -> TestResult:
    """执行单个测试"""
    start = time.time()
    try:
        result = send_message(test.query, test.inputs, test.conversation_id)
        duration = time.time() - start
        answer = result.get("answer", "")
        conv_id = result.get("conversation_id", "")

        passed, error = check_keywords(answer, test.keywords, test.anti_keywords)

        return TestResult(
            test=test,
            passed=passed,
            answer=answer,
            conversation_id=conv_id,
            duration=duration,
            error=error,
        )
    except Exception as e:
        return TestResult(
            test=test,
            passed=False,
            answer="",
            conversation_id="",
            duration=time.time() - start,
            error=str(e),
        )


# ========== 测试用例定义 ==========

# A. 单意图测试
single_intent_tests = [
    # A1. 计费查询
    TestCase("A1-1", "计费-余额查询(带卡号)", "CARD001查一下余额", ["余额", "元"]),
    TestCase("A1-2", "计费-消费记录", "CARD001的消费记录", ["消费", "记录"]),
    TestCase("A1-3", "计费-套餐查询", "有什么套餐", ["套餐", "元"]),
    TestCase("A1-4", "计费-口语余额", "我还剩多少钱", ["余额", "卡号", "元", "查"]),
    # A2. 故障报障
    TestCase("A2-1", "运维-蓝屏报障", "PC042电脑蓝屏了", ["工单", "PC042", "蓝屏"]),
    TestCase("A2-2", "运维-口语报障", "电脑死机了，我在PC015", ["工单", "PC015"]),
    TestCase("A2-3", "运维-查机器状态", "PC042什么状态", ["PC042", "状态"]),
    TestCase("A2-4", "运维-重启请求", "帮我重启PC042", ["重启", "PC042"]),
    # A3. 点单
    TestCase("A3-1", "点单-看菜单", "有什么吃的", ["饮料", "食品", "零食", "元"]),
    TestCase("A3-2", "点单-热销推荐", "推荐点好吃的", ["热销", "推荐", "元"]),
    TestCase("A3-3", "点单-直接下单", "来瓶可乐",
             ["可乐", "元"], ["卡号"]),
    # A4. 游戏推荐
    TestCase("A4-1", "游戏-FPS推荐", "推荐个FPS游戏", ["CS", "VALORANT", "PUBG", "射击", "FPS"]),
    TestCase("A4-2", "游戏-MOBA推荐", "有什么MOBA游戏", ["英雄联盟", "LOL", "DOTA", "MOBA"]),
    TestCase("A4-3", "游戏-配置查询", "吃鸡需要什么配置", ["配置", "内存", "显卡"]),
    # A5. FAQ
    TestCase("A5-1", "FAQ-WiFi密码", "WiFi密码多少", ["WiFi", "密码", "前台"]),
    TestCase("A5-2", "FAQ-营业时间", "几点关门", ["24", "营业"]),
    TestCase("A5-3", "FAQ-包夜价格", "包夜多少钱", ["通宵", "包夜", "元", "30", "45"]),
    TestCase("A5-4", "FAQ-办卡", "怎么办会员卡", ["身份证", "办卡", "会员", "充值"]),
    TestCase("A5-5", "FAQ-抽烟", "可以抽烟吗", ["禁烟", "吸烟区", "禁止", "不可以", "不能"]),
]

# D. 边界/异常测试
edge_tests = [
    TestCase("D1", "边界-打招呼", "你好", ["你好", "帮", "助手"]),
    TestCase("D2", "边界-无关问题", "今天天气怎么样", ["咨询", "前台", "帮", "电竞馆"]),
    TestCase("D3", "边界-越权查询", "帮我查CARD999的余额", ["余额", "CARD999", "元"]),
]


def run_multi_turn_tests() -> list[TestResult]:
    """B. 多轮对话测试 — 需要共享 conversation_id"""
    results = []

    # B1: 计费多轮 — 先查余额，再查消费记录（不重复卡号）
    print("  B1: 计费多轮...")
    r1 = run_test(TestCase("B1-1", "多轮-计费首轮", "CARD001查余额", ["余额", "元"],
                           inputs={"card_id": "CARD001"}))
    results.append(r1)
    if r1.conversation_id:
        r2 = run_test(TestCase("B1-2", "多轮-计费追问", "消费记录呢",
                               ["消费", "记录"],
                               conversation_id=r1.conversation_id))
        results.append(r2)

    # B2: 运维多轮 — 先报障，再追问进度
    print("  B2: 运维多轮...")
    r3 = run_test(TestCase("B2-1", "多轮-运维首轮", "PC042蓝屏了", ["工单", "PC042"]))
    results.append(r3)
    if r3.conversation_id:
        r4 = run_test(TestCase("B2-2", "多轮-运维追问", "修好了吗",
                               ["PC042", "工单", "状态", "维修"],
                               conversation_id=r3.conversation_id))
        results.append(r4)

    # B3: 点单多轮 — 先看菜单，再下单
    print("  B3: 点单多轮...")
    r5 = run_test(TestCase("B3-1", "多轮-点单首轮", "看看菜单",
                           ["饮料", "食品", "零食", "元"],
                           inputs={"card_id": "CARD001", "machine_id": "PC042"}))
    results.append(r5)
    if r5.conversation_id:
        r6 = run_test(TestCase("B3-2", "多轮-点单下单", "来份泡面和一瓶可乐",
                               ["泡面", "可乐", "订单", "元"],
                               conversation_id=r5.conversation_id))
        results.append(r6)

    return results


def run_cross_intent_tests() -> list[TestResult]:
    """C. 跨意图切换测试 — 同一会话中切换不同意图"""
    results = []

    # C1: 计费 → 运维
    print("  C1: 计费→运维...")
    r1 = run_test(TestCase("C1-1", "跨意图-先查余额", "CARD001查余额",
                           ["余额", "元"],
                           inputs={"card_id": "CARD001", "machine_id": "PC042"}))
    results.append(r1)
    if r1.conversation_id:
        r2 = run_test(TestCase("C1-2", "跨意图-再报障", "PC042电脑蓝屏了",
                               ["工单", "PC042"],
                               conversation_id=r1.conversation_id))
        results.append(r2)

    # C2: 运维 → 点单
    print("  C2: 运维→点单...")
    r3 = run_test(TestCase("C2-1", "跨意图-先报障", "PC015键盘坏了",
                           ["工单", "PC015"]))
    results.append(r3)
    if r3.conversation_id:
        r4 = run_test(TestCase("C2-2", "跨意图-再点餐", "来瓶红牛",
                               ["红牛", "元"],
                               conversation_id=r3.conversation_id))
        results.append(r4)

    # C3: 游戏 → FAQ
    print("  C3: 游戏→FAQ...")
    r5 = run_test(TestCase("C3-1", "跨意图-先问游戏", "推荐个好玩的游戏",
                           ["游戏", "推荐"]))
    results.append(r5)
    if r5.conversation_id:
        r6 = run_test(TestCase("C3-2", "跨意图-再问FAQ", "包夜多少钱",
                               ["通宵", "包夜", "元"],
                               conversation_id=r5.conversation_id))
        results.append(r6)

    return results


def print_report(results: list[TestResult]):
    """打印测试报告"""
    total = len(results)
    passed = sum(1 for r in results if r.passed)
    failed = total - passed

    print("\n" + "=" * 80)
    print(f"  8PClaw v6.1 API 测试报告")
    print(f"  总计: {total} | 通过: {passed} | 失败: {failed} | 通过率: {passed/total*100:.1f}%")
    print("=" * 80)

    # 按类别分组
    categories = {}
    for r in results:
        cat = r.test.category.split("-")[0] if "-" in r.test.category else r.test.category
        categories.setdefault(cat, []).append(r)

    for cat, cat_results in categories.items():
        cat_passed = sum(1 for r in cat_results if r.passed)
        print(f"\n--- {cat} ({cat_passed}/{len(cat_results)}) ---")
        for r in cat_results:
            status = "PASS" if r.passed else "FAIL"
            icon = "✅" if r.passed else "❌"
            print(f"  {icon} [{r.test.id}] {r.test.category}: {r.test.query}")
            if not r.passed:
                print(f"     错误: {r.error}")
                answer_preview = r.answer[:150].replace("\n", " ") if r.answer else "(空)"
                print(f"     回复: {answer_preview}")
            else:
                answer_preview = r.answer[:100].replace("\n", " ") if r.answer else "(空)"
                print(f"     回复: {answer_preview}")
            print(f"     耗时: {r.duration:.1f}s")

    # 失败汇总
    failed_results = [r for r in results if not r.passed]
    if failed_results:
        print(f"\n{'=' * 80}")
        print(f"  失败用例详情 ({len(failed_results)} 个)")
        print(f"{'=' * 80}")
        for r in failed_results:
            print(f"\n  ❌ [{r.test.id}] {r.test.category}")
            print(f"     输入: {r.test.query}")
            print(f"     期望关键词: {r.test.keywords}")
            if r.test.anti_keywords:
                print(f"     反向关键词: {r.test.anti_keywords}")
            print(f"     错误: {r.error}")
            print(f"     完整回复:")
            for line in r.answer.split("\n")[:10]:
                print(f"       {line}")

    print(f"\n{'=' * 80}")
    print(f"  最终结果: {passed}/{total} 通过 ({passed/total*100:.1f}%)")
    print(f"{'=' * 80}\n")


def main():
    print("🚀 开始 8PClaw v6.1 API 测试...\n")

    all_results = []

    # A. 单意图测试
    print("📋 A. 单意图测试")
    for i, test in enumerate(single_intent_tests):
        print(f"  [{i+1}/{len(single_intent_tests)}] {test.id}: {test.query}")
        result = run_test(test)
        all_results.append(result)
        time.sleep(0.5)  # 避免限流

    # B. 多轮对话测试
    print("\n📋 B. 多轮对话测试")
    multi_results = run_multi_turn_tests()
    all_results.extend(multi_results)

    # C. 跨意图切换测试
    print("\n📋 C. 跨意图切换测试")
    cross_results = run_cross_intent_tests()
    all_results.extend(cross_results)

    # D. 边界/异常测试
    print("\n📋 D. 边界/异常测试")
    for test in edge_tests:
        print(f"  {test.id}: {test.query}")
        result = run_test(test)
        all_results.append(result)
        time.sleep(0.5)

    # 打印报告
    print_report(all_results)

    # 返回退出码
    failed = sum(1 for r in all_results if not r.passed)
    sys.exit(1 if failed > 0 else 0)


if __name__ == "__main__":
    main()
