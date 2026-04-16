# MOII MVP — 产品 Leader 执行手册

> **版本:** v1.0 | **日期:** 2026-03-24 | **适用角色:** 产品负责人 / Tech Lead
>
> **⚠️ 2026-04-16 更新**：文档已归档至 `docs/archive/`；文中 QQ 机器人相关章节**整体暂缓**（见 memory `project_qq_bot_deferred.md`）。本文档为产品 Leader 执行框架历史版本，保留原貌仅作存档参考。
>
> 本手册从产品 Leader 视角，系统梳理 MVP 的执行框架、知识库搭建规范、Custom Tool 开发模板，
> 以及各阶段的交付标准和验收清单，确保团队高效推进、质量可控。

---

## 一、执行框架总览

### 1.1 阶段划分与产品 Leader 职责

```mermaid
flowchart TB
    subgraph W0["W0 准备期 (3/24-3/28)"]
        W0A["技术验证 ✅ 已完成"]
        W0B["外部信息收集"]
        W0C["开发规范制定"]
        W0D["知识库框架搭建"]
    end

    subgraph W1["W1 平台就绪 (3/31-4/4)"]
        W1A["第一个 Skill 端到端"]
        W1B["LobeChat 对接 Dify"]
        W1C["Custom Tool 模板固化"]
        W1D["知识库内容第一批导入"]
    end

    subgraph W2["W2 全部上线 (4/7-4/11)"]
        W2A["5个 Skill 全部可用"]
        W2B["QQ 机器人接入"]
        W2C["范围冻结"]
        W2D["知识库内容完善"]
    end

    subgraph W3["W3 打磨测试 (4/14-4/18)"]
        W3A["Prompt 调优"]
        W3B["Bug 修复"]
        W3C["部署包输出"]
        W3D["UAT 验收"]
    end

    subgraph W4["W4 部署上线 (4/21-4/30)"]
        W4A["5家店部署"]
        W4B["适配调试"]
        W4C["用户反馈收集"]
        W4D["MVP 评估报告"]
    end

    W0 --> W1 --> W2 --> W3 --> W4

    style W0 fill:#4dabf7,color:#fff
    style W1 fill:#748ffc,color:#fff
    style W2 fill:#9775fa,color:#fff
    style W3 fill:#f783ac,color:#fff
    style W4 fill:#ff6b6b,color:#fff
```

### 1.2 产品 Leader 每周核心动作

| 周次 | 核心动作 | 交付物 | 验收标准 |
|------|----------|--------|----------|
| W0 | 制定规范、收集外部信息、搭知识库框架 | 本手册 + 外部需求清单 + 知识库模板 | 全部 P0 信息到位 |
| W1 | Review 第一个 Skill、定义 Tool 规范 | 计费 Skill Demo + Tool 开发模板 | "查余额"端到端跑通 |
| W2 | 验收 5 个 Skill、冻结范围 | 全 Skill Demo + 范围冻结声明 | 16 条测试用例全通过 |
| W3 | 主导 Prompt 调优、UAT 验收 | 调优报告 + 部署包 | P0/P1 Bug 清零 |
| W4 | 协调部署、收集反馈 | MVP 评估报告 | 5 家店稳定运行 |

### 1.3 决策权矩阵

```mermaid
flowchart LR
    subgraph 产品Leader["产品 Leader 决策"]
        A1["Skill 范围增减"]
        A2["优先级调整"]
        A3["Prompt 策略"]
        A4["知识库内容标准"]
        A5["验收通过/不通过"]
    end

    subgraph TechLead["Tech Lead 决策"]
        B1["架构选型"]
        B2["Tool API 设计"]
        B3["模型选择"]
        B4["性能优化方案"]
    end

    subgraph 项目负责人["项目负责人 决策"]
        C1["人员调配"]
        C2["进度风险决策"]
        C3["砍范围决策"]
        C4["对外沟通"]
    end

    style 产品Leader fill:#4dabf7,color:#fff
    style TechLead fill:#748ffc,color:#fff
    style 项目负责人 fill:#ff6b6b,color:#fff
```

---

## 二、5 个 Skill 的 PRD 模板

每个 Skill 按以下模板输出 PRD，确保开发、测试、验收有据可依。

### 2.1 PRD 模板结构

```markdown
# Skill PRD: [Skill名称]

## 基本信息
- Skill 名称：
- 优先级：P0 / P1 / P2
- Owner：
- 对接系统：
- Agent 类型：FunctionCalling Agent / LLM 节点

## 用户故事
作为 [电竞馆顾客]，我希望 [通过自然语言查询余额]，以便 [随时了解消费情况]。

## 意图触发词
- 主触发词：余额、还剩多少钱、查费用
- 辅助触发词：卡里还有钱吗、消费了多少
- 反例（不应触发）：多少钱一小时、套餐价格

## 对话流程
1. 用户输入 → 意图分类器识别为"计费查询"
2. 路由至计费 Agent
3. Agent 提取 card_id → 调用 balance_query
4. 格式化返回 → 回复用户

## 所需 Tool
| Tool | 用途 | 必需参数 | 返回字段 |
|------|------|----------|----------|
| balance_query | 查余额 | card_id | balance, username |

## 测试用例
| 输入 | 预期行为 | 预期输出关键词 |
|------|----------|----------------|
| "卡号CARD001，查余额" | 调用 balance_query | 余额、元 |
| "我还剩多少钱" | 询问卡号 | 卡号 |

## 验收标准
- [ ] 正确识别意图，不与其他 Skill 混淆
- [ ] 有卡号时直接返回结果
- [ ] 无卡号时友好引导用户提供
- [ ] 回复全中文，无英文混杂
- [ ] 响应时间 < 10 秒
```

### 2.2 5 个 Skill PRD 要点速查

```mermaid
mindmap
  root((MOII<br/>5个Skill))
    计费查询
      对接: 8圈计费系统
      Tool: balance_query<br/>consume_records<br/>package_query
      关键: card_id 提取
      验收: 余额/消费/套餐准确
    故障报障
      对接: 无盘系统
      Tool: machine_status<br/>report_issue<br/>machine_restart
      关键: machine_id 提取
      验收: 工单号返回
    商品点单
      对接: 收银/菜单系统
      Tool: product_list<br/>hot_products
      关键: 分类和推荐逻辑
      验收: 价格准确
    游戏推荐
      对接: 无(纯知识库)
      节点: LLM + Knowledge Retrieval
      关键: 知识库内容质量
      验收: 推荐有理有据
    电竞馆FAQ
      对接: 知识库 + package_query
      节点: Agent(混合模式)
      关键: 区分通用咨询vs个人查询
      验收: FAQ命中率>90%
```

---

## 三、知识库搭建规范

### 3.1 知识库架构

```mermaid
flowchart TB
    subgraph KB["Dify 知识库"]
        subgraph GameKB["游戏推荐 KB"]
            G1["fps_games.md"]
            G2["moba_games.md"]
            G3["rpg_games.md"]
            G4["racing_sports.md"]
            G5["popular_online.md"]
            G6["new_releases.md ← 待补充"]
            G7["indie_games.md ← 待补充"]
        end

        subgraph FAQKB["电竞馆 FAQ KB"]
            F1["pricing.md"]
            F2["facilities.md"]
            F3["activities.md"]
            F4["services.md"]
            F5["rules.md"]
            F6["troubleshooting.md ← 待补充"]
            F7["membership.md ← 待补充"]
        end

        subgraph StoreKB["门店差异 KB ← 新增"]
            S1["store_A.md"]
            S2["store_B.md"]
            S3["store_C.md"]
        end
    end

    style GameKB fill:#69db7c,color:#000
    style FAQKB fill:#4dabf7,color:#fff
    style StoreKB fill:#ffa94d,color:#000
```

### 3.2 知识库文档编写规范

#### 游戏推荐文档模板

每个游戏条目必须包含以下字段，确保 LLM 能准确检索和推荐：

```markdown
## [游戏名称]（[英文名]）
- 类型：[具体类型，如：竞技FPS / MOBA / 开放世界RPG]
- 开发商：[开发商名称]
- 平台：[Steam / WeGame / 官方客户端]（[免费/付费，价格]）
- 适合人群：[一句话描述目标玩家]
- 特点：[2-3个核心卖点，用逗号分隔]
- 推荐配置：CPU [型号] / 内存 [容量] / 显卡 [型号]
- 最低配置：CPU [型号] / 内存 [容量] / 显卡 [型号]
- 电竞馆热度：[★ 到 ★★★★★]
- 推荐理由：[1-2句话，为什么推荐给电竞馆玩家]
```

**编写原则：**
- 每个文档按游戏类型分文件（fps_games.md, moba_games.md 等）
- 每文件 3-8 款游戏，不宜过多（影响检索精度）
- 配置需求必须写具体型号，不写"中等配置"等模糊描述
- 热度评级基于电竞馆实际数据，不是个人喜好

#### FAQ 文档模板

```markdown
# [主题名称]

## [问题分类]
- [具体问题1]：[明确答案]
- [具体问题2]：[明确答案]
- [具体问题3]：[明确答案]
```

**编写原则：**
- 答案必须具体、唯一，不写"请咨询前台"（除非确实需要人工处理）
- 涉及价格、时间等数据必须准确，错误数据比没数据更糟
- 每家店差异化内容（价格、活动）放到门店专属文档 `store_X.md`
- 每个 FAQ 文件控制在 30 条以内

#### 门店差异文档模板（新增）

```markdown
# [门店名称] 专属信息

## 基本信息
- 门店名称：
- 地址：
- 营业时间：
- 联系电话：
- WiFi 密码：

## 收费标准（若与统一标准不同）
- [差异项1]
- [差异项2]

## 当前活动
- [活动1]：[时间] - [内容]
- [活动2]：[时间] - [内容]

## 特色设施
- [设施1]：[说明]
```

### 3.3 知识库内容收集清单

| 类别 | 文件 | 条目数(目标) | 当前状态 | 内容来源 |
|------|------|-------------|----------|----------|
| 游戏-FPS | fps_games.md | 5-8 款 | ✅ 5 款已有 | 电竞馆热门榜 + Steam 数据 |
| 游戏-MOBA | moba_games.md | 3-5 款 | ⬜ 待确认 | 同上 |
| 游戏-RPG | rpg_games.md | 5-8 款 | ⬜ 待确认 | 同上 |
| 游戏-竞速/体育 | racing_sports.md | 3-5 款 | ⬜ 待确认 | 同上 |
| 游戏-热门网游 | popular_online.md | 5-8 款 | ⬜ 待确认 | 同上 |
| 游戏-新游/独立 | new_releases.md | 3-5 款 | ⬜ 待创建 | Steam 新品 + 电竞馆反馈 |
| FAQ-收费 | pricing.md | 10-15 条 | ✅ 已有 | 电竞馆方提供 |
| FAQ-设施 | facilities.md | 8-12 条 | ✅ 已有 | 电竞馆方提供 |
| FAQ-活动 | activities.md | 5-10 条 | ✅ 已有 | 电竞馆方提供 |
| FAQ-服务 | services.md | 8-12 条 | ✅ 已有 | 电竞馆方提供 |
| FAQ-规则 | rules.md | 8-10 条 | ✅ 已有 | 电竞馆方提供 |
| FAQ-故障排除 | troubleshooting.md | 10-15 条 | ⬜ 待创建 | 网管经验 + 产品组整理 |
| FAQ-会员 | membership.md | 8-12 条 | ⬜ 待创建 | 8圈系统 + 电竞馆方 |
| 门店-A/B/C/D/E | store_X.md | 各 15-20 条 | ⬜ 待创建 | 各门店提供 |

### 3.4 知识库质量验证流程

```mermaid
flowchart LR
    A["内容编写"] --> B["格式检查"]
    B --> C["导入 Dify"]
    C --> D["构造测试问题\n(5-10 条/文件)"]
    D --> E{"检索命中率\n>= 90%?"}
    E -->|是| F["通过 ✅"]
    E -->|否| G["调整内容\n拆分/合并/补充关键词"]
    G --> C

    style E fill:#ffa94d,color:#000
    style F fill:#69db7c,color:#000
    style G fill:#ff6b6b,color:#fff
```

---

## 四、Custom Tool 开发模板

### 4.1 开发规范总览

```mermaid
flowchart TB
    subgraph 开发流程["Custom Tool 开发流程"]
        direction TB
        S1["1. 定义接口\n(OpenAPI Schema)"] --> S2["2. 实现 Mock\n(FastAPI)"]
        S2 --> S3["3. 接入 Dify\n(Custom Tool)"]
        S3 --> S4["4. 编写 Agent Prompt"]
        S4 --> S5["5. 自动化测试"]
        S5 --> S6["6. 替换为真实 API"]
    end

    subgraph 文件产出["每个 Tool 的文件产出"]
        F1["mock-api/main.py\n(Mock 实现)"]
        F2["mock-api/dify-tools-openapi.json\n(OpenAPI Schema)"]
        F3["dify/dsl/xxx.yml\n(Agent DSL)"]
        F4["tests/test_xxx.py\n(测试用例)"]
    end

    开发流程 --> 文件产出

    style 开发流程 fill:#4dabf7,color:#fff
    style 文件产出 fill:#69db7c,color:#000
```

### 4.2 FastAPI Mock 代码模板

新增 Tool 时，复制以下模板到 `mock-api/main.py`：

```python
# ========== [模块名称] 相关 ==========

# --- 数据模型 ---
class [EntityName]Response(BaseModel):
    """[接口返回描述]"""
    field_1: str       # [字段说明]
    field_2: float     # [字段说明]
    field_3: bool = False  # [可选字段说明]

# --- 查询接口 (GET) ---
@app.get("/api/[resource]/{param_id}", response_model=[EntityName]Response)
def get_[resource](param_id: str):
    """[接口中文描述] — 此描述会显示在 Swagger 文档中"""
    return [EntityName]Response(
        field_1="mock_value",
        field_2=99.9,
        field_3=True
    )

# --- 操作接口 (POST) ---
@app.post("/api/[resource]/{param_id}/[action]")
def [action]_[resource](param_id: str, reason: str = ""):
    """[操作中文描述]"""
    return {
        "success": True,
        "ticket_id": f"T{param_id}001",  # 唯一标识
        "message": "[操作]成功"
    }

# --- 列表接口 (GET, 无参数) ---
@app.get("/api/[resources]")
def get_[resources]():
    """[列表中文描述]"""
    return {
        "[resources]": [
            {"id": 1, "name": "示例1", "price": 10.0, "category": "分类A"},
            {"id": 2, "name": "示例2", "price": 20.0, "category": "分类B"},
        ]
    }
```

**编码规范：**

| 规则 | 说明 |
|------|------|
| 接口路径 | `/api/[resource]/{id}` 格式，RESTful 风格 |
| 命名 | 函数名用英文下划线，docstring 用中文 |
| 返回格式 | 列表用 `{"items": [...]}` 包裹，单条直接返回对象 |
| 错误处理 | Mock 阶段不做错误处理；真实 API 阶段用 HTTPException |
| Mock 数据 | 尽量贴近真实数据的字段名和值域 |

### 4.3 OpenAPI Schema 模板

新增 Tool 时，在 `mock-api/dify-tools-openapi.json` 的 `paths` 中添加：

```json
// GET 查询接口
"/api/[resource]/{param_id}": {
  "get": {
    "operationId": "[resource]_query",
    "description": "[中文描述]，[补充说明让 LLM 知道何时调用]",
    "parameters": [
      {
        "name": "param_id",
        "in": "path",
        "required": true,
        "schema": { "type": "string" },
        "description": "[参数中文说明]"
      }
    ]
  }
}

// POST 操作接口
"/api/[resource]/{param_id}/[action]": {
  "post": {
    "operationId": "[resource]_[action]",
    "description": "[中文描述]",
    "parameters": [
      {
        "name": "param_id",
        "in": "path",
        "required": true,
        "schema": { "type": "string" }
      }
    ],
    "requestBody": {
      "content": {
        "application/json": {
          "schema": {
            "type": "object",
            "properties": {
              "reason": {
                "type": "string",
                "description": "[字段说明]"
              }
            }
          }
        }
      }
    }
  }
}
```

**Schema 编写关键点：**

| 字段 | 重要性 | 说明 |
|------|--------|------|
| `operationId` | 🔴 关键 | Dify Agent 通过此 ID 调用工具，命名用 `snake_case` |
| `description` | 🔴 关键 | LLM 靠此判断何时调用，必须准确描述功能和适用场景 |
| `parameters[].description` | 🟡 重要 | 帮助 LLM 理解参数含义，提高参数提取准确率 |

### 4.4 现有 Tool 清单与扩展计划

```mermaid
flowchart LR
    subgraph 已有Tool["✅ 已有 (Mock)"]
        T1["balance_query\n查余额"]
        T2["consume_records\n消费记录"]
        T3["package_query\n套餐查询"]
        T4["machine_status\n机器状态"]
        T5["report_issue\n故障报障"]
        T6["machine_restart\n远程重启"]
        T7["product_list\n商品列表"]
        T8["hot_products\n热销商品"]
    end

    subgraph 待开发Tool["⬜ 待开发"]
        N1["order_create\n下单"]
        N2["order_status\n订单状态"]
        N3["recharge\n充值"]
        N4["member_info\n会员信息"]
        N5["seat_status\n座位状态"]
        N6["activity_list\n活动列表"]
    end

    subgraph V2Tool["🔮 V2 规划"]
        V1["store_config\n门店配置"]
        V2["usage_stats\n使用统计"]
        V3["feedback\n用户反馈"]
    end

    style 已有Tool fill:#69db7c,color:#000
    style 待开发Tool fill:#ffa94d,color:#000
    style V2Tool fill:#e9ecef,color:#666
```

### 4.5 从 Mock 到真实 API 的切换流程

```mermaid
flowchart TB
    A["Mock API 开发完成\n测试通过"] --> B["获取真实 API 文档"]
    B --> C{"接口一致?"}
    C -->|"字段/路径一致"| D["修改 OpenAPI Schema\n的 servers.url"]
    C -->|"字段不同"| E["开发 Adapter 层\n转换请求/响应格式"]
    D --> F["回归测试\n(同一套测试用例)"]
    E --> F
    F --> G{"全部通过?"}
    G -->|是| H["上线 ✅"]
    G -->|否| I["修复差异\n更新 Prompt"]
    I --> F

    style A fill:#69db7c,color:#000
    style H fill:#69db7c,color:#000
    style E fill:#ffa94d,color:#000
```

**切换方式（按复杂度排序）：**

| 方式 | 适用场景 | 改动范围 |
|------|----------|----------|
| 改 URL | 真实 API 与 Mock 字段完全一致 | 只改 `dify-tools-openapi.json` 的 `servers.url` |
| 加 Adapter | 字段名/格式不同 | 新增转换层，Mock API 改为代理模式 |
| 重写 Tool | 接口逻辑差异大 | 重写 `main.py` 对应接口 + 更新 Schema |

---

## 五、Agent Prompt 调优指南

### 5.1 Prompt 结构模板

```
你是MOII电竞馆智能助手。你的职责是[具体职责描述]。

## 工作规则
1. 回复必须全部使用中文
2. [规则2]
3. [规则3]

## 参数提取规则
- card_id：用户提到的卡号，如 CARD001、C001。若未提供，礼貌询问
- machine_id：以 PC 开头的编号，如 PC003。若用户说"我的电脑"，需询问具体编号

## 回复格式
- 余额查询：使用 "💰 您的余额为 XX 元" 格式
- 错误情况：使用 "⚠️ [错误说明]" 格式

## 禁止行为
- 不要编造数据，所有数值必须来自工具返回
- 不要推荐工具列表中没有的服务
```

### 5.2 已验证的 Prompt 踩坑经验

| 问题 | 原因 | 解决方案 |
|------|------|----------|
| FAQ Agent 反复要卡号 | 7b 模型不遵循弱指令 | 加强语气："**绝对禁止**向用户询问卡号" |
| 价格咨询误分类到计费 | 分类器 instruction 不清晰 | 明确规则："不带个人卡号的价格咨询→FAQ" |
| 运维 Agent 不识别 PC003 | Prompt 未说明提取规则 | 加规则："以PC开头的字符串即为 machine_id" |
| 回复夹杂英文 | 7b 模型默认行为 | 在 system prompt 首行强调"全部中文回复" |
| Agent 不调用工具直接回答 | Prompt 未约束 | 加规则："必须调用工具获取数据，禁止编造" |

### 5.3 Prompt 调优流程

```mermaid
flowchart LR
    A["编写 Prompt\nV1"] --> B["运行测试用例\n(16条)"]
    B --> C{"通过率\n>= 95%?"}
    C -->|是| D["冻结版本\n记录 changelog"]
    C -->|否| E["分析失败用例"]
    E --> F["调整 Prompt"]
    F --> B

    style C fill:#ffa94d,color:#000
    style D fill:#69db7c,color:#000
```

---

## 六、测试与验收体系

### 6.1 测试分层

```mermaid
flowchart TB
    subgraph L1["L1 单接口测试"]
        T1["Mock API 各接口\ncurl / pytest"]
    end

    subgraph L2["L2 Agent 测试"]
        T2["Dify Chat API\nblocking 模式\n16 条用例"]
    end

    subgraph L3["L3 端到端测试"]
        T3["LobeChat → dify2openai\n→ Dify → Tool\n→ 回复到前端"]
    end

    subgraph L4["L4 场景测试"]
        T4["连续 10 轮对话\n多意图切换\n边界输入"]
    end

    L1 --> L2 --> L3 --> L4

    style L1 fill:#69db7c,color:#000
    style L2 fill:#4dabf7,color:#fff
    style L3 fill:#9775fa,color:#fff
    style L4 fill:#f783ac,color:#fff
```

### 6.2 自动化测试模板

基于现有 `test-v4.py` 的模式，新增 Skill 时按以下结构添加测试用例：

```python
# test_cases 新增模板
{
    "name": "[测试名称，简明扼要]",
    "query": "[用户输入]",
    "expected_keywords": ["关键词1", "关键词2"],  # 回复中必须包含
    "unexpected_keywords": ["不应出现的词"],        # 回复中不应包含（可选）
    "category": "[计费/运维/点单/游戏/FAQ]",
}
```

### 6.3 每周验收 Checklist

**W1 验收（4月4日）：**
- [ ] 计费 Skill 端到端：LobeChat → Dify → Tool → 返回余额
- [ ] LobeChat 可正常对话，流式输出无乱码
- [ ] Docker Compose 一键启动所有服务
- [ ] 测试用例通过率 ≥ 95%

**W2 验收（4月11日）：**
- [ ] 5 个 Skill 全部可用
- [ ] 意图路由准确率 ≥ 95%（16 条用例）
- [ ] QQ 机器人可正常收发消息
- [ ] Widget 可嵌入网页
- [ ] 连续 10 轮对话不丢上下文

**W3 验收（4月18日）：**
- [ ] P0/P1 Bug 全部关闭
- [ ] Prompt 调优后回复质量达标（全中文、格式统一）
- [ ] 部署脚本在全新 Ubuntu 上 30 分钟内跑通
- [ ] UAT 产品组签字通过

**W4 验收（4月30日）：**
- [ ] 5 家店全部上线运行
- [ ] 各店 8 圈 + 无盘适配完成
- [ ] 监控告警正常（服务可用性 > 99%）
- [ ] MVP 评估报告输出

---

## 七、风险预案与砍范围策略

### 7.1 风险应对决策树

```mermaid
flowchart TB
    R1{"W1: 计费 Skill\n跑不通?"} -->|"Dify 问题"| A1["周末切 FastGPT\n(2天切换成本)"]
    R1 -->|"8圈 API 问题"| A2["继续用 Mock\n延后对接真实 API"]

    R2{"W2: 5个 Skill\n做不完?"} -->|"砍到 3 个"| A3["保留: 计费 + 报障 + FAQ\n砍掉: 点单 + 游戏推荐"]

    R3{"W3: Bug 太多\n部署包出不来?"} -->|"减少部署店数"| A4["只部署 2-3 家店\n其余远程补"]

    R4{"W4: 电竞馆环境\n适配问题多?"} -->|"留问题清单"| A5["带清单回成都\n远程修复"]

    style R1 fill:#ff6b6b,color:#fff
    style R2 fill:#ff6b6b,color:#fff
    style R3 fill:#ffa94d,color:#000
    style R4 fill:#ffa94d,color:#000
```

### 7.2 砍范围优先级

| 等级 | 保留内容 | 可砍内容 |
|------|----------|----------|
| P0 必须 | Dify + 计费查询 + 故障报障 + 桌面 Widget + Docker 部署 | — |
| P1 应该 | QQ 机器人 + 游戏推荐 | 延后不砍 |
| P2 可砍 | 美食饮品 + 电竞馆 FAQ | 回成都补 |

---

## 八、产品 Leader 日常工作模板

### 8.1 每日站会模板（9:30，15分钟）

```
1. 昨日完成：[每人一句话]
2. 今日计划：[每人一句话]
3. 阻塞项：[有则说，无则跳过]
4. 产品 Leader 决策：[当场拍板，不过夜]
```

### 8.2 周五 Demo 流程

```
1. 各模块 Owner 演示本周成果（每人 10 分钟）
2. 产品组验收：通过 / 有条件通过 / 不通过
3. 测试组报告：Bug 数、通过率
4. 下周计划调整
5. 产品 Leader 总结（5 分钟）
```

### 8.3 文档管理规范

```
docs/
├── external-requirements.md   # 外部需求清单（已有）
├── product-leader-playbook.md # 本手册（已有）
├── MOII-dev-plan.md          # 开发计划（已有）
├── MOII-v4-tech-report.md    # 技术验证报告（已有）
├── prd/                       # PRD 目录（待创建）
│   ├── skill-billing.md       # 计费 Skill PRD
│   ├── skill-maintenance.md   # 报障 Skill PRD
│   ├── skill-ordering.md      # 点单 Skill PRD
│   ├── skill-game.md          # 游戏推荐 Skill PRD
│   └── skill-faq.md           # FAQ Skill PRD
├── prompt/                    # Prompt 版本管理（待创建）
│   ├── classifier-v1.md       # 意图分类器 Prompt
│   ├── billing-agent-v1.md    # 计费 Agent Prompt
│   └── ...
└── changelog/                 # 变更记录（待创建）
    └── weekly-report-w1.md
```

---

## 附录：快速参考卡片

### A. 现有 8 个 Tool 的 operationId 速查

| operationId | 接口路径 | 方法 | Agent |
|-------------|----------|------|-------|
| `balance_query` | `/api/balance/{card_id}` | GET | 计费 |
| `consume_records` | `/api/consume/{card_id}` | GET | 计费 |
| `package_query` | `/api/package/{card_id}` | GET | 计费 + FAQ |
| `machine_status` | `/api/machine/{machine_id}` | GET | 运维 |
| `report_issue` | `/api/machine/{machine_id}/report` | POST | 运维 |
| `machine_restart` | `/api/machine/{machine_id}/restart` | POST | 运维 |
| `product_list` | `/api/products` | GET | 点单 |
| `hot_products` | `/api/products/hot` | GET | 点单 |

### B. 服务端口速查

| 服务 | 端口 | 面向 |
|------|------|------|
| Dify 控制台 | 80 | 管理员 |
| LobeChat | 3210 | 用户 |
| dify2openai | 3000 | 内部 |
| Mock API | 8000 | 内部 |
| Ollama | 11434 | 内部 |
| MinIO Console | 9001 | 管理员 |
| Casdoor | 8001 | 管理员 |

### C. 关键命令速查

```bash
# 启动全部服务
docker compose up -d

# 查看服务状态
docker compose ps

# 查看某服务日志
docker compose logs -f api

# 重启某服务
docker compose restart mock-api

# 运行自动化测试
python test-v4.py

# Ollama 模型管理
ollama list
ollama pull qwen2.5:7b
```
