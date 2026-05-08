---
title: 格斗游戏
category: game/fighting
keywords: [格斗, 街霸, 拳皇, 铁拳, 罪恶装备, 对战]
priority: detail
status: active
last_updated: 2026-04-27
source: 自维护
---
# 格斗 游戏总览

> 本分类共 **6** 款游戏，每款详情见 `fighting/` 子目录单独文档。
> 大文档已按游戏拆分（2026-04-27 重构），方便 RAG chunking 精准命中和单游戏单 commit 维护。

## 游戏列表

- [街霸6（Street Fighter 6）](./fighting/街霸6.md)
- [铁拳8（Tekken 8）](./fighting/铁拳8.md)
- [拳皇15（KOF XV）](./fighting/拳皇15.md)
- [真人快打1（Mortal Kombat 1）](./fighting/真人快打1.md)
- [罪恶装备Strive（Guilty Gear Strive）](./fighting/罪恶装备Strive.md)
- [龙珠斗士Z（Dragon Ball FighterZ）](./fighting/龙珠斗士Z.md)

## 维护

- 增删游戏：在 `fighting/` 下新建 `<slug>.md`（参考 frontmatter 格式）后跑 `python3 scripts/regen_game_index.py` 同步索引
- 改某款游戏：直接编辑 `fighting/<slug>.md`，无需触动其他游戏

