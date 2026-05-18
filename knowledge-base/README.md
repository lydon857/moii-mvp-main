# MOII RAG 知识库

> 本目录存放 AI 智能助手的所有知识库内容和接口文档。
> 提交前请阅读 [知识库需求规范](../docs/architecture/rag/knowledge-base-requirements.md)。

## 目录结构

```
knowledge-base/
├── README.md               ← 你正在看的文件
│
├── stores/                 ← KB-01 门店基础信息（📄 各电竞馆提供）
│   └── _template.md           每家门店一份，按模板填写
│
├── billing/                ← KB-02 计费与会员规则（📄 8圈 + 各电竞馆提供）
│   └── _template.md           15-20 条 Q&A
│
├── menu/                   ← KB-03 餐饮菜单（📄 各电竞馆提供）
│   └── _template.md           每家门店一份菜单
│
├── troubleshooting/        ← KB-04 故障排查指南（📄 8圈 + 网管提供）
│   └── _template.md           每条含 AI 自查步骤 + 转人工条件
│
├── game/                   ← KB-05 游戏知识库（我方维护，已有 150 款）
│   ├── fps_games.md
│   ├── moba_games.md
│   └── ...
│
├── operations/             ← KB-06 业务操作指南（📄 8圈提供）
│   └── _template.md           各功能的操作说明 + AI 能做什么
│
├── promotions/             ← KB-07 活动与优惠（📄 各门店自行维护）
│   └── _template.md           常驻活动 + 限时活动
│
├── faq/                    ← KB-08/09 新手引导 + 账号安全 + 通用 FAQ（已有内容）
│   ├── activities.md
│   ├── pricing.md
│   └── ...
│
├── coupon/                 ← KB-10 团购核销规则（📄 8圈提供）
│   └── _template.md           9 条核销 Q&A
│
└── api/                    ← 🔌 接口文档（8圈技术团队提供）
    ├── README.md               接口总览和提交规范
    └── _template.md            单个接口文档模板
```

## 提交流程

1. **找到对应目录** — 根据你要提交的内容类型，找到上面对应的文件夹
2. **复制模板** — 每个文件夹里都有 `_template.md` 模板，复制一份并重命名
3. **按模板填写** — 按模板里的格式填写内容
4. **提交 PR** — 创建 Pull Request，标题格式：`kb: [模块名] 提交xxx内容`

## 命名规范

| 类型 | 命名格式 | 示例 |
|------|---------|------|
| 门店信息 | `stores/门店名.md` | `stores/万达店.md` |
| 菜单 | `menu/门店名_菜单.md` | `menu/万达店_菜单.md` |
| 活动 | `promotions/门店名_活动.md` | `promotions/万达店_活动.md` |
| 故障 | `troubleshooting/问题类别.md` | `troubleshooting/客户端报错.md` |
| 计费规则 | `billing/规则名.md` | `billing/会员等级权益.md` |
| 操作指南 | `operations/功能名.md` | `operations/外设租赁.md` |
| 团购核销 | `coupon/核销规则.md` | `coupon/核销规则.md` |
| 接口文档 | `api/API-编号_接口名.md` | `api/API-01_用户基本信息.md` |

## 负责人

| 目录 | 负责人 | 提交截止 |
|------|--------|---------|
| stores/ billing/ menu/ coupon/ | 陈洪印 + 各门店 | P0: 4月4日 |
| api/ | 邓晖 | P0: 4月4日（API-01~03, 08~09） |
| troubleshooting/ operations/ | 8圈技术 + 网管 | P1: 4月11日 |
| promotions/ | 各门店 | P1: 4月11日 |
| game/ faq/ | 我方维护 | 持续更新 |
