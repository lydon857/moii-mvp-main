# 8PClaw — 意图分类增强方案

> 在 Dify 控制台手动操作指南

---

## 一、架构变更

```
之前: Start → 意图分类器 → 各 Agent
之后: Start → Code节点(关键词预判) → 意图分类器(增强) → 各 Agent
```

## 二、操作步骤

### Step 1: 添加 Conversation Variable

在 Chatflow 编辑器中：
1. 点击左上角"变量"图标
2. 添加一个 **Conversation Variable**:
   - 变量名: `last_intent`
   - 类型: `String`
   - 默认值: (空)

### Step 2: 添加 Code 节点

在 Start 节点和意图分类器之间插入一个 **Code 节点**：

1. 从 Start 节点断开到意图分类器的连线
2. 添加 Code 节点，命名为 "关键词预判"
3. 连接: Start → 关键词预判 → 意图分类器

#### Code 节点配置

**输入变量:**
| 变量名 | 类型 | 来源 |
|--------|------|------|
| query | String | `{{#sys.query#}}` |
| last_intent | String | `{{#conversation.last_intent#}}` |

**代码 (Python):**

```python
def main(query: str, last_intent: str) -> dict:
    q = query.strip().lower()

    # ========== 关键词硬匹配 ==========

    # 计费
    billing_kw = ["余额", "还剩", "卡里", "消费记录", "花了多少",
                  "充值", "查余额", "剩多少钱", "充了多少"]
    for kw in billing_kw:
        if kw in q:
            return {"enhanced_query": query, "matched_intent": "billing"}

    # 运维
    fault_kw = ["蓝屏", "死机", "卡了", "卡顿", "黑屏", "断网", "没网",
                "打不开", "重启", "坏了", "报障", "鼠标不动", "键盘没反应",
                "显示器", "开不了机", "没声音", "很慢", "卡死"]
    for kw in fault_kw:
        if kw in q:
            return {"enhanced_query": query, "matched_intent": "fault"}

    # 点单
    food_kw = ["菜单", "吃的", "喝的", "点餐", "下单", "泡面", "可乐",
               "红牛", "薯片", "辣条", "零食", "饮料", "雪碧", "好吃",
               "火腿肠", "来份", "来瓶", "来包", "来杯"]
    for kw in food_kw:
        if kw in q:
            return {"enhanced_query": query, "matched_intent": "food"}

    # 游戏
    game_kw = ["游戏", "好玩", "推荐游戏", "fps", "moba", "吃鸡",
               "英雄联盟", "lol", "cs", "好耍", "打游戏", "开黑"]
    for kw in game_kw:
        if kw in q:
            return {"enhanced_query": query, "matched_intent": "game"}

    # FAQ
    faq_kw = ["wifi", "密码", "营业", "关门", "几点", "地址", "在哪",
              "办卡", "会员", "包间", "打印", "抽烟", "规则", "包夜",
              "通宵", "收费", "多少钱一小时", "价格", "怎么上网"]
    for kw in faq_kw:
        if kw in q:
            return {"enhanced_query": query, "matched_intent": "faq"}

    # ========== 追问检测 ==========
    followup_kw = ["要等多久", "好了吗", "修好了", "怎么还没", "进度",
                   "还要多久", "然后呢", "记录呢", "套餐呢", "还有呢",
                   "就这些", "对的", "好的下单", "确认"]
    for kw in followup_kw:
        if kw in q:
            if last_intent:
                return {
                    "enhanced_query": f"[上轮意图:{last_intent}] {query}",
                    "matched_intent": last_intent
                }

    # ========== 未匹配 → 交给 LLM ==========
    return {"enhanced_query": query, "matched_intent": "unknown"}
```

**输出变量:**
| 变量名 | 类型 |
|--------|------|
| enhanced_query | String |
| matched_intent | String |

### Step 3: 修改意图分类器

1. 将分类器的 **查询变量** 从 `sys.query` 改为 Code 节点的 `enhanced_query` 输出
2. 更新分类器 instruction，在最前面加上：

```
## 关键词预判提示
如果输入以 [上轮意图:xxx] 开头，说明用户在追问上一轮的话题，
应该优先分类到该意图，除非用户明显切换了话题。

## 分类示例
"[上轮意图:fault] 要等多久" → 故障报障（追问报障进度）
"[上轮意图:billing] 套餐呢" → 计费查询（追问套餐）
"[上轮意图:fault] 有什么好吃的" → 商品餐饮（明确切换话题）
```

### Step 4: 添加 Variable Assigner 节点

在每个 Agent 的回复节点**之后**，添加 **Variable Assigner** 节点，
将当前意图写入 `last_intent` conversation variable：

| Agent 回复节点之后 | 写入值 |
|-------------------|--------|
| 计费回复 | `billing` |
| 运维回复 | `fault` |
| 点单回复 | `food` |
| 游戏回复 | `game` |
| FAQ回复 | `faq` |

配置方式：
- 变量: `conversation.last_intent`
- 操作: `Set`（覆写）
- 值: 固定字符串（如 `billing`）

### Step 5: 验证

重新发布后，测试以下场景：

```
用户: 电脑蓝屏了
助手: 已报障，工单号 TPC003001，预计30分钟

用户: 大概要等多久     ← 之前被分到 FAQ，现在应该留在运维
助手: 预计30分钟内处理   ← 正确！从上轮上下文回忆
```

---

## 三、Chatflow 最终架构图

```
用户输入
  │
  ▼
Code 节点（关键词预判）
  │ enhanced_query + matched_intent
  ▼
意图分类器（LLM，只处理 unknown 的情况也会更准确）
  │
  ├── cls_billing → 计费 Agent → 计费回复 → [set last_intent=billing]
  ├── cls_fault   → 运维 Agent → 运维回复 → [set last_intent=fault]
  ├── cls_food    → 点单 Agent → 点单回复 → [set last_intent=food]
  ├── cls_game    → 游戏 KB → 游戏 LLM → 游戏回复 → [set last_intent=game]
  └── cls_faq     → FAQ KB → FAQ Agent → FAQ回复 → [set last_intent=faq]
```

节点数量：14 → 20（增加 1 个 Code + 5 个 Variable Assigner）

---

## 四、关键词维护

后续如果发现新的口语表达没被匹配到，只需在 Code 节点的关键词列表中添加即可。

例如用户说"网好卡"没被匹配到运维，就在 `fault_kw` 中加入 `"网好卡"`。

**关键词匹配的优势：零 token 消耗、零延迟、100% 确定性。**
