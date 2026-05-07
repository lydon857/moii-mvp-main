---
title: MOBA 游戏
category: game/moba
keywords: [MOBA, 英雄联盟, LOL, DOTA2, 王者荣耀, 推塔, 排位]
priority: detail
status: active
last_updated: 2026-04-27
source: 自维护
---
# MOBA 游戏总览

> 本分类共 **4** 款游戏，每款详情见 `moba/` 子目录单独文档。
> 大文档已按游戏拆分（2026-04-27 重构），方便 RAG chunking 精准命中和单游戏单 commit 维护。

## 游戏列表

- [英雄联盟（League of Legends）](./moba/英雄联盟.md)
- [DOTA2](./moba/dota2.md)
- [云顶之弈 / 金铲铲之战（Teamfight Tactics）](./moba/云顶之弈-金铲铲之战.md)
- [风暴英雄（Heroes of the Storm）](./moba/风暴英雄.md)

## 维护

- 增删游戏：在 `moba/` 下新建 `<slug>.md`（参考 frontmatter 格式）后跑 `python3 scripts/regen_game_index.py` 同步索引
- 改某款游戏：直接编辑 `moba/<slug>.md`，无需触动其他游戏

