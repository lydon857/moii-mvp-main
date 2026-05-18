---
title: MOII 知识库总索引
priority: routing
last_updated: 2026-04-27
status: active
---

# MOII 知识库总索引

> 本文件是整个 `knowledge-base/` 的目录地图，列出所有 KB 文档及其用途。
> 当前 RAG backend = **Dify**（过渡方案），未来迁 **LightRAG** — 见 [MIGRATION-LIGHTRAG.md](../docs/architecture/rag/MIGRATION-LIGHTRAG.md)。

## 文件元信息标准（所有 .md 文档遵循）

每份文档头部 YAML frontmatter：

```yaml
---
title: 人话标题
category: game/<type>     # game/* 用 category
domain: <area>            # faq/* 用 domain
keywords: [关键词1, 关键词2, ...]   # 用户可能用的触发词
priority: detail | routing | reference
status: active | draft | deprecated
last_updated: YYYY-MM-DD
source: 维护责任方
---
```

`_index.md` 类文件 `priority: routing`，普通内容文档 `priority: detail`。

---

## game/ — 游戏推荐知识库（11 分类 × 155 单游戏文件 + 索引）

LangGraph 工具：`rag.game`（Dify KB ID 见 .env `DIFY_GAME_KB_ID`）
代码层兜底：[`apps/moii/skills/game/catalog.json`](../langgraph-server/apps/moii/skills/game/catalog.json) — 9 类目 / 39 款游戏 + 12 aliases

**结构（已按游戏拆分）**：每个游戏独立 `game/<cat>/<slug>.md` 文件，含 frontmatter；原大文档（如 `rpg_games.md`）改成"游戏列表 overview"列出该类下所有游戏链接。

| 类目目录 | overview 文档 | 游戏数 |
|---|---|---|
| [game/rpg/](game/rpg/) | [rpg_games.md](game/rpg_games.md) | 25 |
| [game/fps/](game/fps/) | [fps_games.md](game/fps_games.md) | 21 |
| [game/online/](game/online/) | [popular_online.md](game/popular_online.md) | 17 |
| [game/casual/](game/casual/) | [casual_coop.md](game/casual_coop.md) | 17 |
| [game/strategy/](game/strategy/) | [strategy_cards.md](game/strategy_cards.md) | 16 |
| [game/roguelike/](game/roguelike/) | [roguelike_indie.md](game/roguelike_indie.md) | 14 |
| [game/sandbox/](game/sandbox/) | [survival_sandbox.md](game/survival_sandbox.md) | 14 |
| [game/sports/](game/sports/) | [racing_sports.md](game/racing_sports.md) | 12 |
| [game/action/](game/action/) | [action_classic.md](game/action_classic.md) | 9 |
| [game/fighting/](game/fighting/) | [fighting_games.md](game/fighting_games.md) | 6 |
| [game/moba/](game/moba/) | [moba_games.md](game/moba_games.md) | 4 |
| _ | [scene_recommend.md](game/scene_recommend.md) | 场景推荐（不拆） |
| _ | [hot_ranking_2026q1.md](game/hot_ranking_2026q1.md) | 季度排行榜（不拆） |

按字母排序的全游戏速查表见 [game/_index.md](game/_index.md)（自动生成，跑 `python3 scripts/regen_game_index.py` 重生成）。

---

## faq/ — 网吧 FAQ 知识库（14 个 domain 文档 + 索引）

LangGraph 工具：`rag.faq`（Dify KB ID 见 .env `DIFY_FAQ_KB_ID`）

**结构**：每个 domain 一个文档，内含多个 Q&A 段落（## 标题）。Q&A 多但每条短（5-20 行），同 domain 内强相关，**不进一步拆单 Q&A 文件**——拆了反而碎片化维护。

| 文档 | 域 | 触发词 | 行数 |
|---|---|---|---|
| [_index.md](faq/_index.md) | routing | 域路由表 | 105 |
| [pricing.md](faq/pricing.md) | pricing | 多少钱/收费/上网费/时费 | 58 |
| [recharge_guide.md](faq/recharge_guide.md) | recharge | 充值/充钱/余额/包时/通宵包/金卡 | 156 |
| [coupon_redeem.md](faq/coupon_redeem.md) | coupon | 抖音券/团购/核销/美团/去哒 | 103 |
| [activities.md](faq/activities.md) | promotions | 活动/会员日/优惠/比赛/积分 | 233 |
| [newbie_guide.md](faq/newbie_guide.md) | newbie | 第一次/新手/流程/身份证 | 87 |
| [rules.md](faq/rules.md) | rules | 实名/未成年/禁止/须知 | 171 |
| [account_security.md](faq/account_security.md) | account | 账号安全/退出登录/Steam/QQ | 89 |
| [facilities.md](faq/facilities.md) | facility | 普通区/电竞区/VIP/包间/区域 | 149 |
| [network_faq.md](faq/network_faq.md) | network | WiFi/密码/网速/断网 | 69 |
| [peripheral_faq.md](faq/peripheral_faq.md) | peripheral | 鼠标/键盘/耳机/自带外设 | 69 |
| [menu_ordering.md](faq/menu_ordering.md) | menu | 饮品/菜单/价格/点单 | 70 |
| [services.md](faq/services.md) | services | 餐饮服务/AI助手/帮忙 | 59 |
| [game_faq.md](faq/game_faq.md) | game-usage | Steam登录/启动器/游戏崩溃 | 169 |
| [troubleshooting.md](faq/troubleshooting.md) | trouble | 卡顿/蓝屏/死机/黑屏/报障 | 157 |

---

## 其他类目（运营提供，未全量整合到 RAG）

下列目录的内容**暂未进 Dify KB**，由 langgraph-server 直接调相应工具/数据库：

| 目录 | 用途 | 当前状态 |
|---|---|---|
| `stores/` | 门店元数据（store_id/name/wifi/营业时间）| 各电竞馆按模板提交 |
| `billing/` | 计费规则 / 会员权益 | 8圈 + 各电竞馆 |
| `menu/` | 餐饮菜单（实时数据由 api-server-menu 提供）| 各电竞馆 |
| `troubleshooting/` | 故障排查指南（独立于 faq/troubleshooting）| 8圈 + 网管 |
| `operations/` | 业务操作指南 | 8圈 |
| `promotions/` | 活动与优惠（独立于 faq/activities）| 各门店 |
| `coupon/` | 团购核销规则（独立于 faq/coupon_redeem）| 8圈 |
| `api/` | 接口文档（开发参考，非 RAG 来源）| 8圈技术 |
| `lol/` `dota2/` `valorant/` `genshin/` `honor-of-kings/` | 游戏内详情数据（英雄/装备/地图）| 自维护 |

---

## 内容贡献流程

1. 找到对应目录（`game/` 或 `faq/`），按 frontmatter 标准新建/编辑 `.md` 文件
2. 文档 commit 后跑 `python scripts/check-kb-consistency.py` 校验：
   - frontmatter 字段齐全
   - catalog.json 引用的游戏在 game/ 文档中能找到
   - 路由 `_index.md` 列了新文档
3. （Dify 阶段）登 Dify 后台手动 reimport 对应 KB
4. （LightRAG 阶段）跑 `scripts/ingest_lightrag.py` 同步整个目录

## 路由 backend 切换

代码读取 KB 的入口在 `langgraph-server/apps/moii/tools/rag.py`。
切换 backend 见 [MIGRATION-LIGHTRAG.md](../docs/architecture/rag/MIGRATION-LIGHTRAG.md)。
