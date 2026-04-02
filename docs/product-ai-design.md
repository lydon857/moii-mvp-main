# 产品 AI 设计方案 v4.2 — 预验尸补强

> **定位**：实时用户运营决策引擎 + 语言生成器
> **核心**：决策只有一个来源（决策引擎），LLM 降级为渲染器，关键文案走模板
> **本版**：v4.1 + 预验尸（Pre-Mortem）预防项整合

---

## 一、架构

```
工具结果
   ↓
① 增强器（衍生计算 → 结构化 facts + 候选 suggestions）
   ↓
② 决策引擎（唯一决策源：评分 + 过滤 + 互斥 + 冷却 + 动态TopK）
   ↓
③ 模板层（策略文案渲染，带过期机制）
   ↓
④ post_process_pipeline（统一入口，三条路径共用）  ← 阿架建议
   ↓
⑤ LLM（拼接 core_answer + facts + 模板文案 → 自然语言）
   ↓
⑥ 护栏（money 硬拦截 + 数字校验 + 人设校验）
```

| 层 | 职责 | 决策权 |
|----|------|--------|
| 增强器 | 计算 facts，生成候选 suggestions | 无 |
| 决策引擎 | **唯一决策源**：评分 + 过滤 + 互斥 + 冷却 | **有** |
| 模板层 | 策略文案（strong/soft），带 valid_until | 无 |
| pipeline | 统一注入入口，三条路径（fast/single/react）共用 | 无 |
| LLM | 自然语言包装 | 只决定措辞 |
| 护栏 | money 硬拦截 + 数字原样校验 + 人设校验 | 否决权 |

---

## 二、设计原则

1. **先回答，再延伸** — 核心答案不能被建议淹没
2. **引导 ≠ 推销** — 建议必须对用户当前有用
3. **画像用得自然** — "你上次玩CS2"而不是"根据画像显示"
4. **跨域要有逻辑** — 查余额→推套餐（有关联），查WiFi→推充值（无关联，禁止）
5. **失败不乱说** — 数据缺失时只回答核心问题，不做推荐
6. **能不说就不说** — 0 条建议是最高级策略
7. **模板不推错承诺** — 过期活动自动跳过  ← 阿险

---

## 三、第一层：增强器

### 输出结构

```python
{
    "facts": {
        "balance": 63,
        "remaining_hours": 7.8,
        "time_desc": "能玩到明早6点",
        "area": "电竞区",
        "area_price": 8,
        "online": True,
        "loyalty_tag": "老伙计",
    },
    "suggestions": [
        {
            "id": "recharge_100_20",
            "type": "recharge",
            "group": "money",
            "base_priority": 0.9,
            "reason": "low_balance",
            "detail": "充100送20",
        },
        ...
    ],
    "profile": {
        "games": ["CS2", "APEX"],
        "drinks": ["红牛", "可乐"],
        "visit_count": 15,
        "is_regular": True,
    },
    "features": {
        "is_low_balance": True,
        "is_night": True,
        "is_idle": False,
        "is_offline": False,
        "is_regular": True,
    },
}
```

### facts 语义化

```python
remaining_hours = balance / area_price
current_hour = datetime.now().hour
end_hour = current_hour + remaining_hours

if remaining_hours > 12:
    time_desc = "够玩一整天"
elif end_hour > 24:
    time_desc = f"能玩到明早{int(end_hour % 24)}点"
elif remaining_hours >= 1:
    time_desc = f"还能玩{remaining_hours:.0f}小时左右"
else:
    time_desc = f"只够再玩{int(remaining_hours * 60)}分钟了"

loyalty_tag = "老伙计" if visit_count > 10 else ("常客" if visit_count > 3 else "")
```

### 各场景增强规则

#### billing

| 条件 | suggestion_id | type | group | base_priority |
|------|--------------|------|-------|---------------|
| balance < 30 | recharge_100_20 | recharge | money | 0.9 |
| balance 30-100 | recharge_100_20 | recharge | money | 0.5 |
| hour >= 21 且 balance >= 45 | all_night_45 | all_night | money | 0.7 |
| profile.games 非空 | continue_{game} | continue_game | entertainment | 0.5 |

#### game

| 条件 | suggestion_id | type | group | base_priority |
|------|--------------|------|-------|---------------|
| profile.drinks 非空 | pair_{drink} | pair_drink | consumption | **0.55** |  ← 阿产：饮品提权
| hour >= 22 | overnight_tip | overnight_game | entertainment | 0.3 |

#### food

| 条件 | suggestion_id | type | group | base_priority |
|------|--------------|------|-------|---------------|
| profile.drinks 非空 | fav_{drink} | suggest_favorite | consumption | 0.55 |  ← 和 pair_drink 对齐
| order > balance | recharge_low | recharge | money | 0.9 |

#### fault — 不做营销推荐

#### faq — 仅 通宵/办卡 场景轻引导

---

## 四、第二层：决策引擎（唯一决策源）

### 4.1 评分体系

```python
def score_suggestion(suggestion, features, profile, stats):
    score = suggestion.base_priority

    # 状态加成
    boosts = 0
    if features.is_low_balance and suggestion.type == "recharge":
        boosts += 0.15
    if features.is_night and suggestion.type in ("all_night", "overnight_game"):
        boosts += 0.1
    if features.is_regular and suggestion.type == "continue_game":
        boosts += 0.1
    if suggestion.type == "pair_drink" and profile.drinks:
        boosts += 0.1

    # 总 boost 上限 0.4，防止多重叠加把分推太高  ← 阿数建议
    boosts = min(boosts, 0.4)
    score += boosts

    # CTR 加成（权重自调）
    if stats and stats.show >= 30:
        ctr = (stats.click + 1) / (stats.show + 10)  # 拉普拉斯平滑，先验10%
        ctr_boost = (ctr * 10) - 1
        # 新 suggestion 保护期：前50次只允许正向boost  ← 阿数预验尸
        if stats.show < 50:
            score += max(0, min(0.15, ctr_boost))     # 保护期内不惩罚
        else:
            score += max(-0.05, min(0.15, ctr_boost)) # ← 阿数建议：负向初期-0.05

    return min(score, 1.5)
```

### 4.2 场景黑名单

```python
SCENE_BLACKLIST = {
    "fault": ["money", "consumption"],
    "billing": ["entertainment"],
}
```

### 4.3 策略组互斥

```python
STRATEGY_GROUPS = {
    "money":         ["recharge", "all_night", "all_night_info", "recharge_promo"],
    "entertainment": ["continue_game", "overnight_game", "kill_time"],
    "consumption":   ["pair_drink", "suggest_favorite"],
}
```

### 4.4 冷却机制

```python
COOLDOWN_SECONDS = {
    "recharge":         900,    # 15分钟  ← 阿产：从5分钟加长
    "all_night":        1800,   # 30分钟  ← 阿产：从10分钟加长
    "pair_drink":       300,    # 5分钟
    "continue_game":    600,    # 10分钟
    "suggest_favorite": 300,
}
```

#### 全局冷却（Master Cooldown）+ 白名单穿透  ← 阿险

```python
NEGATIVE_KEYWORDS = ["别推了", "不要推荐", "烦", "滚", "闭嘴", "别说了", "别推了谢谢"]  # ← 阿产：加礼貌拒绝

# 用户主动询问优惠时穿透全局冷却  ← 阿险建议
PROACTIVE_KEYWORDS = ["优惠", "活动", "充值", "办卡", "有什么套餐", "划算"]

def check_negative_feedback(user_message, session_id):
    if any(kw in user_message for kw in NEGATIVE_KEYWORDS):
        set_master_cooldown(session_id, ttl=86400)

def should_bypass_cooldown(user_message):
    """用户主动问优惠 → 穿透全局冷却"""
    return any(kw in user_message for kw in PROACTIVE_KEYWORDS)
```

#### Session 推荐次数上限  ← 阿产

```python
MAX_SUGGESTIONS_PER_SESSION = 3   # ← 阿产预验尸：首月保守，观察负反馈率>5%再调

def check_session_limit(session_id):
    count = get_session_suggestion_count(session_id)
    return count < MAX_SUGGESTIONS_PER_SESSION
```

### 4.5 动态 TopK

```python
def dynamic_topk(context):
    if context.intent == "fault":
        return 0
    if context.features.is_idle:
        return 0
    if context.features.is_offline:
        return 0
    if context.intent in ("billing", "faq"):
        return 1
    return 2
```

### 4.6 cooldown key  ← 阿险

```python
# 双重绑定，防止串号
def cooldown_key(suggestion_type, user_id, session_id):
    return f"cd:{user_id}:{session_id}:{suggestion_type}"
```

### 4.7 完整决策流程

```python
def decide(suggestions, context, user_message=""):
    # 0. 全局冷却（但用户主动问优惠可穿透）
    if is_master_cooled(context.session_id) and not should_bypass_cooldown(user_message):
        return []

    # 0.5 session 推荐次数上限
    if not check_session_limit(context.session_id):
        return []

    # 1. 场景黑名单
    blacklisted = SCENE_BLACKLIST.get(context.intent, [])
    filtered = [s for s in suggestions if s.group not in blacklisted]

    # 2. 条件过滤（含画像 staleness）
    filtered = [s for s in filtered if passes_conditions(s, context)]
    # 画像过时不引用  ← 阿产/阿数预验尸
    if context.features.get("is_profile_stale"):
        filtered = [s for s in filtered if s.type not in ("continue_game", "pair_drink", "suggest_favorite")]

    # 3. 冷却过滤
    filtered = [s for s in filtered
                if not is_cooled_down(s.type, context.user_id, context.session_id)]

    # 4. 评分排序
    for s in filtered:
        s.final_score = score_suggestion(s, context.features, context.profile, get_cached_stats(s.type))
    filtered.sort(key=lambda x: x.final_score, reverse=True)

    # 5. 策略组互斥
    seen_groups = set()
    result = []
    for s in filtered:
        if s.group in seen_groups:
            continue
        seen_groups.add(s.group)
        result.append(s)

    # 6. 动态 TopK
    top_k = dynamic_topk(context)
    approved = result[:top_k]

    # 7. 分级
    for s in approved:
        s.level = "strong" if s.final_score >= 0.7 else "soft"

    # 8. 标记冷却 + 埋点
    for s in approved:
        mark_cooled_down(s.type, context.user_id, context.session_id)
        increment_session_suggestion_count(context.session_id)
        track_suggestion_shown(s.id, context.session_id)

    return approved
```

---

## 五、第三层：模板层（带过期机制）← 阿险

```python
SUGGESTION_TEMPLATES = {
    "recharge_100_20": {
        "strong": "充100送20，挺划算的",
        "soft": "要是准备多玩会儿，可以考虑充点",
        "valid_until": "2026-06-30",       # 活动到期日，过期自动跳过
        "is_money": True,                  # money 类标记 → 模板直出不经 LLM
    },
    "all_night_45": {
        "strong": "通宵场45块，比按小时算划算不少",
        "soft": "快到通宵时间了",
        "valid_until": "permanent",        # "permanent" = 永久有效（不允许 None）
        "is_money": True,
    },
    "continue_CS2": {
        "soft": "你上次玩CS2来着，今天继续？",
        "valid_until": "permanent",
        "is_money": False,
        "staleness_days": 14,              # ← 阿产/阿数：画像超14天不引用
    },
    "pair_红牛": {
        "soft": "打累了来杯红牛？",
        "valid_until": "permanent",
        "is_money": False,
    },
    "pair_可乐": {
        "soft": "渴了来杯可乐？",
        "valid_until": "permanent",
        "is_money": False,
    },
    "fav_可乐": {
        "soft": "老样子来杯可乐？",
        "valid_until": "permanent",
        "is_money": False,
    },
}

def render_suggestion(suggestion):
    template = SUGGESTION_TEMPLATES.get(suggestion.id)

    # 模板未命中 → 告警，不静默 fallback  ← 阿架预验尸
    if not template:
        logger.warning(f"模板未命中: {suggestion.id}，跳过")
        return None

    # 过期检查（valid_until 强制非空）← 阿险预验尸
    valid_until = template.get("valid_until")
    if valid_until is None:
        logger.error(f"模板缺少 valid_until: {suggestion.id}，拒绝加载")
        return None
    if valid_until != "permanent":
        from datetime import date
        if date.today() > date.fromisoformat(valid_until):
            logger.warning(f"模板已过期: {suggestion.id} valid_until={valid_until}")
            return None

    text = template.get(suggestion.level)
    if not text and suggestion.level == "strong":
        text = template.get("soft")
    return text or None  # 没有文案就跳过，不用 detail 兜底
```

---

## 六、第四层：统一 Pipeline 入口  ← 阿架

```python
async def post_process_pipeline(
    core_answer: str,
    intent: str,
    tool_results: list,
    user_memory: str,
    user_state: dict,
    session_id: str,
    user_id: str,
    user_message: str = "",
) -> str:
    """
    统一后处理入口。fast_path / single_shot / react 三条路径出口都调它。
    增强器 → 决策引擎 → 模板渲染 → LLM 表达 → 护栏校验
    """
    try:
        # 1. 增强
        enhanced = enhance(intent, tool_results, user_memory, user_state)

        # 2. 决策
        approved = decide(enhanced.suggestions, context, user_message)

        # 3. 模板渲染
        suggestion_texts = []
        for s in approved:
            text = render_suggestion(s)
            if text:
                suggestion_texts.append({"level": s.level, "text": text})

        # 4. money 类模板直出，不经 LLM  ← 阿险预验尸：防止 LLM 篡改金额
        money_texts = [t for t in suggestion_texts if t.get("is_money")]
        non_money_texts = [t for t in suggestion_texts if not t.get("is_money")]

        # 5. 如果没有非 money 建议也没有 facts，core_answer + money 文案直接拼接
        if not non_money_texts and not enhanced.facts:
            parts = [core_answer]
            for mt in money_texts:
                parts.append(mt["text"])
            return "\n".join(parts) if money_texts else core_answer

        # 6. LLM 表达（只处理 core_answer + facts + non_money 建议）
        llm_input = {
            "core_answer": core_answer,
            "facts": enhanced.facts,
            "suggestion_texts": non_money_texts,  # money 不给 LLM
            "profile": enhanced.profile,
        }
        answer = await llm_render(llm_input)

        # 7. 护栏
        approved_types = {s.type for s in approved}
        checked = guardrail_check(answer, approved_types)
        if checked is None:
            return sanitize_core_answer(core_answer)

        # 8. money 文案拼接到 LLM 输出后面（原文，不经 LLM）
        if money_texts:
            checked += "\n" + "\n".join(mt["text"] for mt in money_texts)

        return checked

    except Exception as e:
        # 结构化异常日志  ← 阿架预验尸
        logger.error(f"post_process_pipeline 异常: intent={intent} error={type(e).__name__}: {e}")
        return sanitize_core_answer(core_answer)
```

---

## 七、第五层：LLM 表达

### Prompt

```
你是小八，8PClaw网吧的搭子。用下面的信息回复用户。

1. 先回答 core_answer（这是用户问的）
2. facts 自然融入（"还能玩到明早6点"）
3. suggestion_texts 里的文案照用，不要改变数字和金额
4. strong 文案可以说得更明确，soft 轻轻带过
5. 用"你"不用"您"，像朋友聊天
6. 不超过3句话
7. 不要说"根据系统""根据画像"这种话
```

---

## 八、第六层：护栏（分级）

```python
def guardrail_check(llm_output, approved_suggestions):
    approved_types = {s.type for s in approved_suggestions}
    violations = []
    hard_block = False

    # ── 硬拦截：money 越权 ──
    if "recharge" not in approved_types:
        if any(kw in llm_output for kw in ["充值", "充100", "充钱", "充点"]):
            violations.append("HARD:unauthorized_recharge")
            hard_block = True
    if "all_night" not in approved_types and "all_night_info" not in approved_types:
        if any(kw in llm_output for kw in ["通宵场", "包夜"]):
            violations.append("HARD:unauthorized_all_night")
            hard_block = True

    # ── 硬拦截：数字被篡改 ── ← 阿架建议
    for s in approved_suggestions:
        template = SUGGESTION_TEMPLATES.get(s.id, {})
        text = template.get(s.level) or template.get("soft", "")
        import re
        numbers_in_template = set(re.findall(r'\d+', text))
        for num in numbers_in_template:
            if num not in llm_output and len(num) >= 2:  # 两位数以上的数字必须保留
                violations.append(f"HARD:number_altered:{num}")
                hard_block = True

    # ── 软记录：人设破坏 ──
    persona_breaks = ["根据您的画像", "数据库显示", "系统返回", "根据查询结果"]
    for pb in persona_breaks:
        if pb in llm_output:
            violations.append(f"SOFT:persona_break:{pb}")

    # ── 软记录：原始数据格式 ──
    if re.search(r'\d+\.\d+元', llm_output):
        violations.append("SOFT:raw_float_format")

    if violations:
        logger.warning(f"护栏: {violations}")
        track_guardrail_violations(violations)

    if hard_block:
        return None  # 调用方降级到 core_answer
    return llm_output


def sanitize_core_answer(core_answer):
    """core_answer 降级时的最小化校验"""  # ← 阿险建议
    if not core_answer or core_answer.strip() in ("", "None", "null"):
        return "系统开小差了，去前台问一下吧"
    # 脱敏：去掉可能的 JSON/错误信息
    if core_answer.startswith("{") or "error" in core_answer.lower():
        return "系统开小差了，去前台问一下吧"
    return core_answer
```

---

## 九、用户状态（feature，不是 rule）

```python
def compute_features(balance, hour, last_action_time, is_online, visit_count, profile_updated_at=None):
    return {
        "is_offline": not is_online,
        "is_low_balance": balance is not None and balance < 30,
        "is_night": 21 <= hour or hour < 6,
        "is_idle": last_action_time and (now - last_action_time) > 600,
        "is_regular": visit_count > 10,
        "is_profile_stale": profile_updated_at and (now - profile_updated_at).days > 14,  # ← 阿产/阿数预验尸
    }
```

---

## 十、CTR stats 缓存  ← 阿架

```python
from cachetools import TTLCache

# 本地缓存 stats，30秒刷新，避免每次请求查存储
_stats_cache = TTLCache(maxsize=100, ttl=30)

def get_cached_stats(suggestion_type):
    if suggestion_type in _stats_cache:
        return _stats_cache[suggestion_type]
    stats = load_stats_from_db(suggestion_type)
    _stats_cache[suggestion_type] = stats
    return stats
```

---

## 十一、埋点  ← 阿数

```python
track_suggestion(
    session_id="xxx",
    user_id="Y-xxx",
    suggestion_id="recharge_100_20",
    type="recharge",
    level="strong",
    final_score=0.92,
    was_shown=True,
    template_used="充100送20，挺划算的",
    # 前端回传
    was_dismissed=None,       # ← 阿数：区分"没看到"和"看到了不要"
    was_clicked=None,
    was_converted=None,       # ← 阿数：实际成交
    dwell_time_ms=None,       # ← 阿数：曝光时长
)
```

---

## 十二、失败兜底

| 场景 | 行为 |
|------|------|
| API 超时 | facts={}，suggestions=[]，只答 core_answer |
| 画像为空 | 跳过画像 suggestions，不说"你上次..." |
| 增强器异常 | 返回空，pipeline 降级到 core_answer |
| LLM 异常 | 降级到 core_answer |
| 护栏硬拦截 | `sanitize_core_answer()` 兜底 |
| core_answer 本身异常 | "系统开小差了，去前台问一下吧" |
| 模板过期 | 跳过该 suggestion，不推 |

---

## 十三、技术债标注  ← 阿架

| 技术债 | 当前方案 | 迁移时机 |
|--------|---------|---------|
| TTLCache 冷却 | 内存，单实例 | 多实例部署时迁 Redis |
| CTR stats 缓存 | 内存 30s TTL | 同上 |
| 模板硬编码 | Python dict | 规则稳定后迁 YAML/DB |
| 埋点存储 | 日志 + cost_tracker | 接 Prometheus/ClickHouse |

---

## 十四、实施顺序  ← 阿架

| 步骤 | 文件 | 内容 |
|------|------|------|
| 1 | `decision_engine.py` 新建 | 评分 + 过滤 + 互斥 + 冷却 + TopK（核心骨架） |
| 2 | `reply_enhancer.py` 新建 | facts + suggestions + profile + features |
| 3 | `suggestion_templates.py` 新建 | 模板 + 过期机制 + 渲染 |
| 4 | `guardrail.py` 新建 | 分级护栏 + sanitize |
| 5 | `post_process.py` 新建 | 统一 pipeline 入口 |
| 6 | `agents/base.py` 修改 | 三条路径出口调 pipeline |
| 7 | 各 Agent prompt 修改 | 补充结构化输入说明 |
| 8 | 测试 6 个场景 | 验证 |

---

## 十五、不做什么（当前版本）

| 不做 | 原因 | 什么时候做 |
|------|------|-----------|
| ML 推荐模型 | 日均曝光 < 5000，数据不够 | 3 个月数据 + CTR 天花板  ← 阿数 |
| 探索系数（epsilon-greedy） | CTR 自调幅度已收窄，暂不需要 | CTR boost 启用后观察 |
| 行为事件流（MQTT） | 需 8 圈系统配合 | 8 圈对接时 |
| 前端 action 按钮 | 需前端配合 | 前端迭代时 |
| AB Test | 用户量不够 | 日活 > 100 |
| 续费/组队/开黑套餐场景 | 需 8 圈接口支持 | 接口就绪后  ← 阿产提出 |

---

## 十六、成熟度路线

| 版本 | 能力 | 状态 |
|------|------|------|
| v1 | 功能性回答 | 已过 |
| v2 | 规则提示 + LLM 自由发挥 | 已过 |
| v3 | 三层控制 + 护栏 + 状态机 | 已过 |
| **v4.1** | **决策统一 + 评分 + 模板(过期) + 分级护栏 + 团队评审整合** | **当前** |
| v5 | 规则配置化 + Redis + 完整埋点 | 下一步 |
| v6 | ML 推荐 + AB Test + 收入闭环 | 远期 |
