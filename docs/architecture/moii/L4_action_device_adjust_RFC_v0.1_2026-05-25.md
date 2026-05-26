# L4 动作 #1 — device_adjust 服务端 RFC v0.1

**Task**: MOII-324 (Q5)
**Date**: 2026-05-25
**Status**: Draft (alpha 5/31 MVP scope)
**Owner**: 邓晖（服务端）+ 何建峰（桌宠端）

---

## 1. 目标

用户在桌宠对话中**连续多次提"声音"**（"声音太小" / "听不到声音" 等含"声音"子串）时，
MOII 自动触发一次 **device_adjust 关怀动作**：
- **v1.0 alpha（本 PR）**：
  - 服务端通过 CareRulesEngine 命中 device_adjust_sound 规则
  - lifespan 注册 ActionDef 到 action_flow registry
  - action_flow_node 触发 execute → state["action_flow_message"] = rule.message
  - **aggregator 末尾 append** action_flow_message 到 response（用户在 chat 看到 "💡 ..."）
  - **不真调声卡**，文案是中性建议（"建议你试试调高桌宠音量"）
- **v1.1**：服务端通过 HeartbeatChannel SSE (MOII-325 / Q7) 推 `device_adjust` 事件到桌宠端
- **v1.2**：桌宠 Qt 端接事件 → 调系统声卡 API（音量 / 麦克风灵敏度）+ 屏幕亮度

---

## 2. 触发条件（CareRule）

走现有 `behavior` trigger 类型（`engine/care_rules.py:_eval_behavior`），
**不扩 schema**（v1.0 alpha 最小修改）：

```yaml
# knowledge-base/care_rules/example.yaml
- name: device_adjust_sound
  trigger_type: behavior
  trigger_config:
    query_pattern: "声音"        # 子串匹配：仅命中 query 含"声音"子串（不覆盖"听不清/没声"同义词）
    match_count_min: 2           # 最近 N 条 user query 中出现 ≥ 2 次
  priority: 6                    # 比时段高（设备问题影响体验）
  cooldown_sec: 1800             # 30 min cooldown
  # 中性文案 — 不声称已调音量（v1.0 alpha 服务端不真调声卡，避免假承诺）
  message: "听起来你那边声音不太对？建议你试试调高桌宠音量；不行的话告诉我，我让前台帮你看看。"
  intent_override: fault         # 路由到 fault skill，让用户能继续追问
```

**MVP 局限**（codex review v0.1 P2#1 修正）：
- `behavior` trigger 是**子串匹配**：query_pattern="声音" 只命中含"声音"子串的 query
- **不覆盖**"听不清" / "没声" 等同义词（不含"声音"二字）
- 实际部署可加多条规则用不同关键词：`device_adjust_lag`（"卡"）/ `device_adjust_screen`（"屏幕"）
- v1.1+ 可考虑扩 schema 支持 `query_patterns: list[str]` 或接情感分析模型

---

## 3. 事件 schema（v1.1 SSE 协议预留）

> ⚠️ **v1.0 alpha 不实装下面这套**，先用 CareRule.message 文字关怀；v1.1 SSE 上线时桌宠 Qt 端接此事件。

### 3.1 服务端 → 桌宠端事件

通过 HeartbeatChannel SSE (Q7 MOII-325) 推送：

```json
{
  "type": "device_adjust",
  "device": "audio",
  "action": "volume_up",
  "delta": 10,
  "trigger_rule": "device_adjust_sound",
  "ts": 1779689621
}
```

| 字段 | 类型 | 描述 |
|---|---|---|
| `type` | string | 固定 `"device_adjust"` |
| `device` | enum | `"audio"` / `"mic"` / `"screen_brightness"` |
| `action` | enum | `"volume_up"` / `"volume_down"` / `"mute"` / `"unmute"` |
| `delta` | int | 调整幅度（0-100，audio/brightness 用） |
| `trigger_rule` | string | 触发规则名（debug 用） |
| `ts` | float | unix 秒 |

### 3.2 桌宠端 → 服务端 ack（可选）

```json
{
  "type": "device_adjust_ack",
  "trigger_rule": "device_adjust_sound",
  "result": "success" | "failed" | "denied_by_user",
  "ts": 1779689625
}
```

---

## 4. 桌宠端协议（何建峰协同）

### v1.0 alpha 期（这个 PR 做完后）

桌宠端**无需改动** — CareRule 触发后 aggregator 把 message 文本 append 到 chat response 末尾（`"主回复\n\n💡 关怀文本"` 格式），同时单独透传 `out["action_flow_message"]` 字段给前端方便 v1.1 桌宠端单独 render（不依赖 chat response 字符串解析）。

**v1.0 alpha 实际用户体验**：
- 用户连续 ≥2 次说"声音太小" / "声音不对"
- 30 min 内首次触发（cooldown 防骚扰）
- chat response 末尾出现"💡 听起来你那边声音不太对？建议你试试调高桌宠音量；不行的话告诉我，我让前台帮你看看。"
- intent_override="fault" → 用户能继续追问"具体哪不对" 走 fault skill

### v1.1 SSE 上线后

桌宠端（chatmoii Vue / desktop-pet Qt）订阅 `/v1/care/stream` SSE，
看到 `type === "device_adjust"` 事件 → 调系统 API：

| device | macOS | Windows |
|---|---|---|
| `audio` volume | `osascript -e 'set volume...'` | `nircmd changesysvolume X` |
| `mic` sensitivity | macOS 系统设置 | Windows 录音设备 API |
| `screen_brightness` | `brightness` CLI | Win32 API |

具体由何建峰在桌宠 Qt 端实装（约 v1.1 task 拆 1d 工作量）。

---

## 5. 测试策略

### v1.0 alpha (这个 PR)
- 单测：
  - `test_care_rules_loader.py::test_example_yaml_contains_device_adjust_rule` 验规则加载 + 字段值
  - `test_aggregator_action_flow_wiring.py` 验 aggregator append action_flow_message 到 response
- e2e：现有 `test_s2_proactive_push.py` 已覆盖 CareRulesEngine 整体 flow，
  device_adjust 不需要单独 e2e（rule 加载 + behavior trigger 公共代码已测）

### v1.1 SSE 上线后
- e2e：「用户连续说'声音卡' → CareRule 触发 → SSE 推 device_adjust 事件 →
  Vue/Qt 端收到 + ack」全链路

---

## 6. 风险

| 风险 | 影响 | 缓解 |
|---|---|---|
| behavior trigger 单关键词限制 | 漏触发 / 多规则重复触发 | 多条同类 rule 各用一关键词，cooldown 30 min 防骚扰 |
| user 真的"声音"是闲聊不是抱怨 | 假阳触发，骚扰用户 | 关键词 + match_count_min=2（连续 2 次才触发）+ cooldown 30 min |
| **voice 模态压缩可能砍掉关怀文本** | voice 用户听不到 `💡 ...` 关怀 | v1.0 限制：voice 客户端可单独读 `response.action_flow_message` 字段 TTS 念出关怀；或 v1.1 SSE 单独 device_adjust 事件不走 response |
| v1.1 SSE 协议变 | 桌宠端要重写 | 本 RFC 锁定 device/action enum，未来加新 device 不破坏旧 contract |
| 系统 API 失败 / 用户拒绝 | 调声卡没生效 | ack 协议反馈 result，服务端可重试 / 降级文字提醒 |

---

## 7. v1.0 alpha 验收

- [x] RFC 文档写完（本文）
- [x] `example.yaml` 加 device_adjust_sound 规则
- [x] `test_care_rules_loader.py` 加 device_adjust 规则加载 + 字段值断言
- [x] lifespan `_load_care_rules()` 启动期注册 CareRule → ActionDef → action_flow registry
- [x] `aggregator` 末尾消费 `state["action_flow_message"]` append 到 response + 单独透传字段
- [x] `test_aggregator_action_flow_wiring.py` 单测验证 wiring 端到端
- [ ] 何建峰 review RFC §4 桌宠端协议确认可实施（v1.1 task 拆分前置）

---

**版本**：v0.1（initial draft）+ codex review fix 2026-05-25
**关联 task**：MOII-324 (Q5 服务端) + 何建峰 v1.1 task 待拆
**实装文件**：
- `knowledge-base/care_rules/example.yaml`（规则配置）
- `langgraph-server/apps/moii/main.py::_load_care_rules()`（lifespan 注册）
- `langgraph-server/engine/nodes/aggregator.py`（response 末尾 append）
- `langgraph-server/tests/test_care_rules_loader.py`（规则加载单测）
- `langgraph-server/tests/test_aggregator_action_flow_wiring.py`（wiring 单测）
