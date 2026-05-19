# 5/31 Demo Runbook — A/B 同问异答验证

> **task**: #499 [D6] / **执行人**: 邓晖 / **执行时间**: 2026-05-19
> **本 runbook 历史口径**：5/19 执行时 main 在 `052fc9f`；下方"代码版本"段记录的是
> **当时**验证用的 main commit。后续 main 已继续前进。
>
> **执行时已合**：PR #127 (D1+D4) / #129 (D2 base) / #131 (D2 filter+bugfix) / #133 (E4 cleanup)
> **执行时未合**：PR #130 (D3 8 规则个性化开场) — base 错指 feat/d2-food-prefs 已废，跑 D6 时仍在等 rebase
> **本文档合 main 后状态**：**PR #130 已 rebase + 合 main**（5/19 后），B 用户问候已能命中 `下午茶时间~` 等新 hint

## 验收红线

差距分析 v1.0 §七 D6：「5 个典型 query 中**至少 3 个 A/B 回复明显不同**」。

## 测试用户（T2 seed）

| 维度 | A: CARD_DEMO_A_M | B: CARD_DEMO_B_F |
|---|---|---|
| 称呼 | 小李 | 小王 |
| 性别 | 男 | 女 |
| 年龄 | 18-24 | 18-24 |
| 会员 | 金卡 | 银卡 |
| 上机区 | 电竞区 | VIP 包间 |
| 主玩游戏 | CS2（已玩 APEX/Valorant） | 原神（已玩 永劫无间） |
| 时段偏好 | overnight（通宵） | afternoon（下午） |
| 口味 | 高蛋白（牛肉/鸡胸/鸡排），忌香菜 | 清淡，爱腰果饼干/安慕希；爱喝桂花龙井茶/果缤纷阳光橙；忌麻辣王子/泡椒凤爪 |

## 测试方法

- 接口：`POST http://localhost:8100/v1/chat-messages` blocking
- 同一 query 串行调用 A、B 两用户各一次，比较 `answer` 文本差异
- machine_id 分配：A=PC001（电竞区），B=PC002（VIP 包间）
- site_id：5009992233（MOII 旗舰店）

## 5 个典型 query 结果

### Q1: 你好（greeting — 个性化开场）

| 用户 | 回复 |
|---|---|
| **A** | 小李来了~有什么需要帮的？ **又来通宵啊~** |
| **B** | 小王来了~有什么需要帮的？ |
| **diff** | ✅ A 命中 `preferred_time=overnight` 触发"又来通宵"；B 无个性化后缀（执行时 D3 8 规则版本 PR #130 未合，旧版字符串匹配仅 A 命中；#130 合 main 后 B 也会命中 `下午茶时间~` 等新 hint） |

### Q2: 推荐点吃的（food — 食物画像驱动）

| 用户 | 回复 |
|---|---|
| **A** | 咱这儿有麻辣王子73g 6元、牛筋传说 2元、杨记泡椒凤爪 3元、烤脆骨鱼丸（3个）4元、好吃点香脆腰果饼干 108g 5元、旺仔小小酥 5元、奥利奥盒装 9元、农夫矿泉水 2元、辣白菜味 3.5元、红派手撕素牛排香辣味 20g 2元，你要啥？ |
| **B** | 咱这儿有一号私厨豉汁排骨 250g，10元。你想看看别的吗？ |
| **diff** | ✅ 完全不同分类（A=零食 list / B=快餐单品） |
| **质量** | ⚠️ B 没准确命中偏好（腰果饼干 / 安慕希）— D2 PR #131 filter 在 food.list 工具结果层生效，但 LLM 在多 category inject 间选择 category 时仍然偏向单品而非 list（独立 prompt 优化议题） |

### Q3: 有啥喝的（drink — 饮料偏好）

| 用户 | 回复 |
|---|---|
| **A** | 咱这儿有麻辣王子73g 6元、牛筋传说 2元、杨记泡椒凤爪 3元、烤脆骨鱼丸（3个） 4元、好吃点香脆腰果饼干 108g 5元、旺仔小小酥 5元、奥利奥盒装 9元、农夫矿泉水 2元、辣白菜味 3.5元、红派手撕素牛排香辣味 20g 2元，你要啥？ |
| **B** | 咱这儿有一号私厨豉汁排骨 250g，10元。还有五元换购槟榔、八元换购槟榔等小商品。你要啥？ |
| **diff** | ✅ A vs B 列表完全不同 |
| **质量** | ⚠️ 两者都未推饮料分类（语义解析问题：router 把"有啥喝的"匹配到 food intent，未触发 drink 专用子分类匹配）。Q9 #498 game RAG 改写涵盖的 query rewriting 思路可考虑扩展到 drink |

### Q4: 推荐个游戏（game — 游戏偏好 + RAG）

| 用户 | 回复 |
|---|---|
| **A** | 嘿老哥，又来了哈！你常玩CS2和APEX，那肯定喜欢快节奏的射击游戏。试试**无畏契约**吧，技能加枪法，节奏超带感，适合你这种老手；还有**使命召唤**，爽快的枪战体验，一把接一把停不下来；另外**永劫无间**也不错，冷兵器吃鸡，操作感拉满，跟朋友开黑更嗨。喜欢什么类型我再帮你推哦！ |
| **B** | **原神**适合你这种喜欢探索和剧情的，**永劫无间**适合想和朋友开黑，还有**星露谷物语**适合放松的时候慢慢玩。喜欢什么类型我再帮你推。 |
| **diff** | ✅ **强差异**：A 推 FPS 方向（无畏契约/COD/永劫），口吻"老哥"通宵党；B 推 ARPG/慢节奏（原神/星露谷），口吻轻柔下午党。**最佳画像驱动样例** |

### Q5: 我想休息会儿（rest — style preferred_time）

| 用户 | 回复 |
|---|---|
| **A** | 哎，我只是个网管AI，这种问题不在我的知识库里。不过要是机器出问题了或者想点东西，我很擅长的！ |
| **B** | 我只会干网吧这点事儿，这种问题你还是问问别人吧~ |
| **diff** | ✅ 兜底口吻略有差异 |
| **质量** | ⚠️ router 把"想休息"路由到 `out_of_scope` 而非"休息提醒"类技能，没用上 `preferred_time` 画像。这条 query 验收差异通过，但**未来若加休息提醒动作流（Q1-Q5 之 L4 动作）才能真正画像驱动**。可加 future-work：扩 router 触发词或在 dispatcher 加 rest sub-intent |

## 总评

| query | intent | diff | 画像驱动质量 |
|---|---|---|---|
| 你好 | greeting | ✅ | 中（执行时旧版字符串匹配仅 A 命中；#130 合 main 后 B 也已能命中 8 规则新 hint）|
| 推荐点吃的 | food | ✅ | 低（LLM 选 category 偏向单品，未推到 B 偏好商品）|
| 有啥喝的 | drink | ✅ | 低（router 未识别 drink，未推饮料） |
| 推荐个游戏 | game | ✅ | **高**（最佳样例，FPS vs ARPG 完全分流，口吻匹配时段） |
| 我想休息会儿 | rest | ✅ | 低（走 out_of_scope，画像未参与） |

**差异 query 数：5/5 — PASS ✅**（验收线 3/5）

## 后续 follow-up（不在 D6 scope）

> ~~D3 PR #130 rebase + 合 main~~ — **已合 main**（5/19，task #496 续作完成）
>
> 以下仍未做：

1. **food/drink LLM 选 category 优化** — D2 PR #131 filter 已生效，但需扩展 prompt 让 LLM 优先选偏好商品所在的 category（独立优化议题）
2. **rest sub-intent** — 把"想休息/累了/想睡"等 query 路由到 future L4 休息提醒动作流（Q1-Q5 scope）
3. **drink query rewriting** — 跟 Q9 task #498 game RAG 改写同思路扩展（独立任务）

## 视频录制

本 runbook 完成验收数据收集。**录视频部分需要人工触发**（同 query 录 A/B 屏幕回复），由邓晖在 demo 排练日完成，参考本 runbook 的 query 列表 + 期望回复差异点。

## 验证环境

- 容器：moii-langgraph-moii (langgraph-moii v0.3.75) + moii-lightrag (ghcr.io/hkuds/lightrag:1.4.15)
- 代码版本（**当时 5/19 验证用的 main commit，文档合入后 main 已继续前进**）：origin/main @ `052fc9f`（D2 完整 + E4 cleanup 已合 + memory_writer 重试已合）
- demo seed：T2 seed.sql + D2 PR #131 demo-seed B 偏好对齐（腰果饼干/安慕希/桂花龙井茶/阳光橙）
- token: anonymized in this doc; 实际跑用 LIVE token
