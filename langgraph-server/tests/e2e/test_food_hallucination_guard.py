"""食物反幻觉护栏 e2e — food_hallucination_guard（PR #136 Q9 已合能力）。

注：这是独立的护栏覆盖，**不是规划文档的 S2 主动推送**（主动推送见 test_s2_proactive_push.py）；
故文件/用例不挂 S 编号，避免与规划 S2 混淆。

happy：推荐菜单里真有的商品（可乐）→ 护栏放行，答案含真菜名
edge ：推荐菜单没有的商品（佛跳墙/价格非法）→ 护栏拦截 → 兜底，答案不含幻觉项
"""
from __future__ import annotations

import pytest

pytestmark = pytest.mark.asyncio


async def test_food_happy_real_item_passes_guard(e2e_client, fake_llm, mock_upstream, db, chat_payload):
    """ReAct 调 food.list 拿菜单(可乐 300 分=3元)→ 答含可乐 → 护栏放行。"""
    # 轮1 调 food.list 拿带价菜单；轮2 出最终答案（含真菜名+合法价）
    # 答案同时含查询词"饮料"(过 relevance 门)+ 真商品"可乐"+合法价"3元"(过 price 门)
    fake_llm.set_tool_then_answer(
        "food.list", {"category_id": 1}, "给你推荐饮料，可乐 3元一瓶，冰的爽口~"
    )
    # "推荐饮料"：routes food(seed 词) + 命中 3rd 条 fast_path(inject 多轮，允许再调 food.list)
    resp = await e2e_client.post(
        "/v1/chat-messages", json=chat_payload("推荐饮料", "E2E_FOODGUARD_HAPPY")
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["metadata"]["intent"] == "food", f"路由跑偏到 {resp.json()['metadata'].get('intent')!r}，护栏断言会假阴"
    ans = resp.json()["answer"]
    assert "可乐" in ans, f"护栏误杀真商品？answer={ans}"


async def test_food_happy_hungry_recommends_no_hallucination(e2e_client, fake_llm, mock_upstream, db, chat_payload):
    """字面'我饿了'：命中 single_turn fast_path 注入品类(禁具体商品/价格)→ 荐真实品类、
    无幻觉 → 护栏放行。断言用 stub 独有存活标记"饿啦"(护栏兜底文案也含"零食/饮料"，
    不能用品类词判存活，否则假阴)。"""
    fake_llm.set_final_answer("饿啦?咱家饮品和零食都不错，想看哪一类~")
    resp = await e2e_client.post("/v1/chat-messages", json=chat_payload("我饿了", "E2E_FOODGUARD_HUNGRY"))
    assert resp.status_code == 200, resp.text
    assert resp.json()["metadata"]["intent"] == "food", f"路由跑偏到 {resp.json()['metadata'].get('intent')!r}"
    ans = resp.json()["answer"]
    assert "饿啦" in ans, f"正常品类推荐被护栏误杀（变兜底）：{ans}"


async def test_food_real_item_wrong_price_rejected(e2e_client, fake_llm, mock_upstream, db, chat_payload):
    """真商品(可乐)+错价格(99元,菜单实为 3元)→ 护栏 price_not_in_matched_goods_prices 拦截 → 兜底。
    考验"真商品+假价格"这条 happy 没覆盖的拦截路径(不是 happy 的'喂啥过啥'自洽)。"""
    fake_llm.set_tool_then_answer("food.list", {"category_id": 1}, "给你推荐饮料，可乐 99元一瓶~")
    resp = await e2e_client.post(
        "/v1/chat-messages", json=chat_payload("推荐饮料", "E2E_FOODGUARD_WRONGPRICE")
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["metadata"]["intent"] == "food", f"路由跑偏到 {resp.json()['metadata'].get('intent')!r}，护栏断言会假阴"
    ans = resp.json()["answer"]
    assert "99" not in ans, f"真商品+错价格应被护栏拦截，却放行：{ans}"


async def test_food_edge_hallucination_rejected(e2e_client, fake_llm, mock_upstream, db, chat_payload):
    """答案推荐菜单没有的'佛跳墙 88元' → 护栏拦截 → 兜底文案不含幻觉项。"""
    fake_llm.set_final_answer("强烈推荐佛跳墙，88元一份，超值~")
    resp = await e2e_client.post(
        "/v1/chat-messages", json=chat_payload("有什么好吃的", "E2E_FOODGUARD_EDGE")
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["metadata"]["intent"] == "food", f"路由跑偏到 {resp.json()['metadata'].get('intent')!r}，护栏断言会假阴"
    ans = resp.json()["answer"]
    assert "佛跳墙" not in ans, f"幻觉没被护栏拦截：{ans}"
