# 知识库检索优化说明

## 目录结构

```
knowledge-base/
├── faq/                    # 运营FAQ（14 + 1索引 = 15个文件）
│   ├── _index.md          ⭐ 路由索引 — 快速匹配用户问题到对应文档
│   ├── pricing.md          收费标准、会员卡、充值优惠
│   ├── recharge_guide.md   充值推荐对话（含AI行为示例）
│   ├── coupon_redeem.md    团购核销流程（含对话示例）
│   ├── newbie_guide.md     新手上网全流程
│   ├── activities.md       活动、比赛、积分
│   ├── rules.md            规则、营业时间、禁止事项
│   ├── facilities.md       设施、配置、区域
│   ├── services.md         打印/充电/预约/投屏等服务
│   ├── menu_ordering.md    菜单与点餐
│   ├── game_faq.md         游戏登录/安装/存档/加速器
│   ├── troubleshooting.md  电脑硬件故障排查
│   ├── network_faq.md      网络/WiFi/下载问题
│   ├── peripheral_faq.md   外设使用问题
│   └── account_security.md 账号安全与隐私
├── game/                   # 游戏推荐库（12 + 1索引 = 13个文件）
│   ├── _index.md          ⭐ 路由索引 — 按场景/类型匹配游戏文档
│   ├── scene_recommend.md ⭐ 场景化推荐（优先级最高）
│   ├── fps_games.md        FPS射击游戏
│   ├── moba_games.md       MOBA游戏
│   ├── rpg_games.md        RPG/单机大作
│   ├── popular_online.md   热门网游/MMO
│   ├── casual_coop.md      休闲/派对/合作
│   ├── strategy_cards.md   策略/卡牌
│   ├── survival_sandbox.md 生存/沙盒
│   ├── roguelike_indie.md  Roguelike/独立游戏
│   ├── racing_sports.md    竞速/体育
│   ├── action_classic.md   经典/动作大作
│   └── fighting_games.md   格斗游戏
└── README.md               本文件
```

## v2 增强要点

### 1. YAML Frontmatter 元数据
每个文件头部添加了结构化元数据：
- **keywords**: 核心关键词，提升 embedding 时的语义密度
- **common_questions**: 用户常见问法，直接作为向量匹配锚点
- **related_docs**: 交叉引用，支持多文档联合检索
- **games_included**: （游戏文件）包含的游戏清单，支持精确匹配

### 2. 路由索引文件 `_index.md`
- FAQ 和 Game 各有一个路由索引
- 短小精悍，包含所有主题的触发词和速答
- 被检索到时能快速回答简单问题，或引导到详细文档
- **Dify 建议**：索引文件的权重可适当提高

### 3. 引导性描述（blockquote）
每个文件的标题下方添加了 `>` 引导描述：
- 明确说明本文件的适用场景
- 标注相关文档的交叉引用
- 帮助 LLM 判断是否选用了正确的知识片段

### 4. 内容去重与边界划分
- troubleshooting.md ← 硬件故障（卡顿/蓝屏/黑屏/外设）
- network_faq.md ← 网络问题（WiFi/网速/延迟/下载）
- game_faq.md ← 游戏软件问题（登录/安装/更新/存档）
- peripheral_faq.md ← 外设使用（DPI/灯光/声音/投屏）

## Dify 知识库配置建议

### 分词与切片
```
推荐切片设置：
- 切片方式：按标题分割（Markdown Header）
- 最大切片长度：1000 tokens
- 切片重叠：100 tokens
- 分隔符优先级：## > --- > \n\n
```

### 检索参数优化
```yaml
# 当前配置
top_k: 3
score_threshold: 0.5

# 建议优化为
top_k: 5                    # 增大召回量，路由索引+详细文档都能被召回
score_threshold: 0.4         # 略微降低阈值，避免长尾问题被过滤
reranking: true              # 开启 rerank 模型，对 top_k 结果重排序
retrieval_mode: hybrid       # 混合检索（向量+关键词），提升精确匹配
```

### 知识库导入顺序
1. 先导入 `_index.md` 路由索引（FAQ和Game各一个）
2. 再导入其他详细文档
3. Dify 中可设置 `_index.md` 的检索权重更高

### 多知识库策略
- **网吧FAQ** 知识库：导入 `faq/` 下所有文件
- **游戏推荐** 知识库：导入 `game/` 下所有文件
- DSL 中按意图分流到不同知识库，避免跨域干扰
