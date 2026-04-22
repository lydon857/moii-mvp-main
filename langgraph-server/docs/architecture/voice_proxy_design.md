# 语音架构规划 v1（voice_proxy_design）

> 定稿日期：2026-04-21
> 范围：仅规划，暂不实现
> 基础：W3 HTTP `/v1/audio/*` 已交付 + memory 硬规则 + 2026-04-21 邓晖决策

---

## 1. 目标与范围

### 1.1 核心诉求（邓晖 2026-04-21 决策）
**两种交互形态并存**，共享一套 service 层：
- **形态 A：单轮 HTTP**——明确触发（按钮/快捷键）→ 录音 → 上传 → STT → LLM → TTS → 播放
- **形态 B：常驻监听**——端侧唤醒词常挂 → 检测到唤醒后推流式音频 → 流式 STT/LLM/TTS → 可打断

**共享层原则**：所有 STT/TTS/Chat 业务逻辑只能有一份（service 层），HTTP 端点和 LiveKit Agent 都是薄薄的"传输层壳子"。

### 1.2 不做什么
- 不做唤醒词常驻监听的服务端处理（硬规则 #3：唤醒词永远在端侧）
- 不做"两套语音实现"（硬规则 #2：service 层是单一真源）
- MVP 阶段 `apps/bot8p/` 不接入语音（店长 = 报表场景，语音不适配）

---

## 2. 当前状态（2026-04-21 核对）

### 2.1 服务端（langgraph-server）

| 组件 | 状态 | 位置 | 备注 |
|---|---|---|---|
| HTTP `/v1/audio/transcribe` | 已跑 | `apps/moii/main.py:705` | 一次性上传 |
| HTTP `/v1/audio/synthesize` | 已跑 | `apps/moii/main.py:664` | Edge-TTS + Redis 缓存 |
| STT Provider 抽象 | 只有一次性方法 | `providers/base.py::STTProvider` | 无 `transcribe_stream` |
| TTS Provider 抽象 | 只有一次性方法 | `providers/base.py::TTSProvider` | 无 `synthesize_stream` + cancel |
| Edge-TTS 实现 | 已跑 | `providers/tts_edge.py` | |
| Whisper STT | 已跑（dev） | — | 生产需阿里云凭证 |
| 阿里云 ASR | 占位 501 | — | 待凭证 |
| voice service 层 | 空壳 | `apps/moii/services/voice/README.md` | 占位目录 |
| `voice_proxy_design.md` | 本文档 | `docs/architecture/` | 新建 |
| LiveKit Agent | 未接入 | — | — |
| 会话状态机（5 态） | 无 | — | — |
| 分场景限流 | 粗粒度 | `RATE_LIMIT_AUDIO` 一条 | 需拆分 |

### 2.2 客户端（形态三分）

| 客户端 | 技术栈 | 当前状态 | 语音能力 | 链路 |
|---|---|---|---|---|
| **desktop-pet** | Tauri + TS | 已有语音接入（由他人维护，**具体形态需与开发者对齐**） | 已接入（细节待确认） | 协议以实际实现为准 |
| **robot/** | Python（RPi/Win 硬件） | 完整语音闭环 | 本地 FunASR + TTS HTTP | 按键触发单轮 |
| **bot8p** | FastAPI（langgraph 镜像） | 规划中 | 无（MVP 不接） | — |

**客户端间关系**：
- `desktop-pet` 和 `robot/` 是**两套独立客户端**，不是同一代码库
- `desktop-pet` 是**未来主推**的客户端形态（电竞桌宠 UI + Tauri 跨平台）
- `desktop-pet` 语音接入的实际实现由本规划作者之外的开发者完成，本文档规划之前必须对齐以下事实：
  - 当前走哪条路径（形态 A 单轮 / 形态 B 常驻）？
  - STT / TTS 是客户端本地跑还是调服务端 `/v1/audio/*`？
  - 是否已有状态机 / 可打断 / 流式？
  - 后端对接的是哪个端点？
- `robot/` 的定位待定（见第 11 节 Q1）

---

## 3. 两种交互形态

### 3.1 形态 A：单轮 HTTP

```
用户按按键 → 客户端录音（完整一段）
   → POST /v1/audio/transcribe（bytes） → {text}
   → POST /v1/chat-messages（text）     → {reply}
   → POST /v1/audio/synthesize（reply）  → audio bytes
   → 客户端播放
```

**特点**：
- 链路可靠，可以完全无状态（每次请求独立）
- 延迟 4-8 秒（上传 1s + STT 1-2s + LLM 2-4s + TTS 1-2s + 下载播放 1s）
- 不需要状态机，不需要可打断
- 适合：桌宠"点按聊天"场景、手机 APP、低频交互

**现状**：服务端已就绪（`/v1/audio/*` + `/v1/chat-messages`）。客户端侧 `robot/` 已用，`desktop-pet` 待增音频按钮。

### 3.2 形态 B：常驻监听 + 实时对话（LiveKit）

```
客户端启动 → 端侧挂 Porcupine/OpenWakeWord 常驻监听
   → 检测到唤醒词 → 建立 LiveKit Session（WebRTC）
     ↓
   → 用户说话 → 音频帧流入 LiveKit
     → LiveKit Agent 订阅音频轨
       → voice_stt_service.transcribe_stream(frames, cancel_token)
         → partial/final token 流
           → partial → UI 显示"实时识别中..."
           → final → 触发 LLM 调用
             → voice_chat_service.chat_stream(text, session_ctx)
               → LLM token 流
                 → voice_tts_service.synthesize_stream(token, voice, cancel_token)
                   → audio chunk 流 → LiveKit 播放轨
   → 用户插话（VAD 检测）→ cancel_token.cancel() → 停 TTS + 停 LLM
```

**特点**：
- 延迟 300-800ms（WebRTC + 流式 STT + 流式 TTS）
- 必须流式：STT `partial/final`、TTS 流式生成、LLM 流式 token
- 必须可打断：cancel_token 从顶层贯穿
- 状态机 5 态：`idle / listening / thinking / speaking / interrupted`
- 适合：桌宠"常驻挂机"场景、机器人硬件

**现状**：**未接入**。W5+ 的目标。

### 3.3 共享 service 层的必要性

两种形态的差异集中在**传输层和调用模式**（req/res vs stream），底层**完全共享**：
- 同一 STT provider（阿里云 ASR）
- 同一 TTS provider（Edge-TTS）
- 同一 LLM 调用（moii LangGraph agent）
- 同一短句缓存
- 同一埋点字段
- 同一错误处理/兜底

**如果不建 service 层**：LiveKit Agent 和 `/v1/audio/*` 各写一遍，换 provider 要改两处，行为漂移，技术债复利累积。

---

## 4. service 层签名设计

### 4.1 目录结构

```
langgraph-server/
├── apps/moii/services/voice/
│   ├── __init__.py              # export voice_stt_service / voice_tts_service / voice_chat_service
│   ├── stt_service.py           # 对 Provider 的业务层包装
│   ├── tts_service.py           # 含短句缓存逻辑
│   ├── chat_service.py          # 语音场景下的 LLM 调用（input_modality=voice）
│   ├── cancel_token.py          # 可打断协议
│   ├── cache.py                 # Redis 短句缓存（从 tools/audio.py 搬过来）
│   └── metrics.py               # 埋点
├── providers/
│   ├── base.py                  # 扩展：加 transcribe_stream / synthesize_stream
│   ├── stt_whisper.py
│   ├── stt_aliyun.py            # 实装时要补 stream 版
│   ├── tts_edge.py              # 扩展 stream 版
│   └── tts_aliyun.py            # （若切换 provider）
└── apps/moii/tools/audio.py     # 兼容层，re-export service 层，保留老 import 不炸
```

### 4.2 核心签名

```python
# services/voice/cancel_token.py
class CancelToken:
    def cancel(self) -> None: ...
    @property
    def cancelled(self) -> bool: ...
    async def wait_or_cancelled(self, coro): ...

# services/voice/stt_service.py
class VoiceSTTService:
    async def transcribe(
        self, audio_bytes: bytes, content_type: str
    ) -> TranscriptResult:
        """HTTP 单轮路径。内部调 transcribe_stream 再聚合 final。"""

    async def transcribe_stream(
        self,
        audio_iter: AsyncIterator[bytes],
        cancel_token: CancelToken,
        sample_rate: int = 16000,
    ) -> AsyncIterator[TranscriptChunk]:
        """LiveKit 路径。yield partial / final chunks。cancel 后立即退出。"""

# services/voice/tts_service.py
class VoiceTTSService:
    async def synthesize(
        self, text: str, voice: str = "", rate: str = ""
    ) -> TTSResult:
        """HTTP 单轮 + 短句缓存命中场景。≤120 字走缓存，否则走 stream 聚合。"""

    async def synthesize_stream(
        self,
        text: str,
        voice: str,
        rate: str,
        cancel_token: CancelToken,
    ) -> AsyncIterator[AudioChunk]:
        """LiveKit 路径。可中途 abort。"""

# services/voice/chat_service.py
class VoiceChatService:
    async def chat(self, text: str, session_ctx: dict) -> str:
        """HTTP 单轮聊天（等价于现有 /v1/chat-messages blocking）。"""

    async def chat_stream(
        self, text: str, session_ctx: dict, cancel_token: CancelToken,
    ) -> AsyncIterator[str]:
        """LiveKit 路径，LLM token 流。cancel 后立刻停生成。"""
```

### 4.3 Provider 抽象扩展

```python
# providers/base.py
class STTProvider(Protocol):
    name: str
    async def transcribe(self, audio: bytes, content_type: str) -> str: ...
    async def transcribe_stream(
        self, audio_iter: AsyncIterator[bytes], cancel: CancelToken
    ) -> AsyncIterator[TranscriptChunk]: ...

class TTSProvider(Protocol):
    name: str
    async def synthesize(self, text: str, voice: str, rate: str) -> TTSResult: ...
    async def synthesize_stream(
        self, text: str, voice: str, rate: str, cancel: CancelToken
    ) -> AsyncIterator[AudioChunk]: ...
```

**过渡策略**：
- `transcribe_stream` 默认实现 = 调 `transcribe` 再 yield 一次 final（降级）
- `synthesize_stream` 默认实现 = 调 `synthesize` 再 yield 一次完整 chunk（降级）
- 阿里云 ASR / TTS 等原生支持流式的 provider 覆盖默认实现
- Edge-TTS 需要验证是否支持流式（若不支持，对 Edge-TTS 用降级方式，不影响其他 provider）

### 4.4 传输层壳子

**HTTP（`apps/moii/main.py`）**：
```python
@app.post("/v1/audio/transcribe")
async def audio_transcribe(request: Request):
    audio = await request.body()
    result = await voice_stt_service.transcribe(audio, request.headers["content-type"])
    return {"text": result.text, "provider": result.provider}

@app.post("/v1/audio/synthesize")
async def audio_synthesize(req: SynthesizeRequest):
    result = await voice_tts_service.synthesize(req.text, req.voice, req.rate)
    return Response(content=result.audio, media_type=result.content_type, headers=...)
```

**LiveKit Agent**（新建 `apps/moii/services/voice/livekit_agent.py`）：
```python
class MoiiVoiceAgent(livekit.agents.VoiceAgent):
    async def on_audio(self, audio_track):
        cancel = CancelToken()
        async for chunk in voice_stt_service.transcribe_stream(audio_track, cancel):
            if chunk.is_final:
                async for token in voice_chat_service.chat_stream(chunk.text, ctx, cancel):
                    async for audio in voice_tts_service.synthesize_stream(token, "", "", cancel):
                        await self.playback_track.send(audio)
        # 用户插话 VAD → cancel.cancel()
```

关键约束：**LiveKit Agent 绝不调 HTTP 端点**（硬规则 #1），全部函数调用 service 层。

---

## 5. 会话状态机

### 5.1 5 态定义

| 状态 | 含义 | 触发迁移 |
|---|---|---|
| `idle` | 待命（端侧唤醒词常驻监听） | 检测到唤醒词 → `listening` |
| `listening` | 正在收音 | VAD 检测到结束 → `thinking`；超时静默 → `idle` |
| `thinking` | STT final 后调 LLM 中 | LLM 首 token → `speaking`；用户插话 → `interrupted` |
| `speaking` | TTS 播放中 | TTS 完 → `listening`；用户插话 → `interrupted` |
| `interrupted` | 被打断 | cancel 清空流后 → `listening` |

### 5.2 维护位置

- **形态 A（HTTP 单轮）**：无状态机，每次请求独立
- **形态 B（LiveKit）**：
  - 服务端 LiveKit Agent 持有状态机（内存，随 session 生命周期）
  - 客户端镜像状态机（驱动 UI：小灯闪烁 / 动画 / 进度条）
  - 同步通道：LiveKit DataChannel 推 `state_change` 消息

---

## 6. 分场景限流

当前 `RATE_LIMIT_AUDIO` 一条统一策略不合理：语音上传大（几十 KB 一次），聊天请求多（一句一次），LiveKit 是长会话——放一个桶里算毫无意义。

### 6.1 拆分策略

| 场景 | key | 粒度 | 建议值 |
|---|---|---|---|
| HTTP STT | `rl:audio:transcribe:{ip}` | 每 IP QPM | 30/min |
| HTTP TTS | `rl:audio:synthesize:{ip}` | 每 IP QPM | 60/min（缓存命中不计） |
| HTTP Chat | `rl:chat:{ip or user}` | 每用户 QPM | 30/min |
| LiveKit session 建立 | `rl:lk:new:{ip}` | 每 IP 每分钟 | 5/min |
| LiveKit 并发 session | `rl:lk:active:{ip}` | 单 IP 同时活跃数 | 2 |
| LiveKit 音频帧流入 | 不限流（session 级已有压力） | — | — |

### 6.2 实施位置

- 传输层（HTTP 端点 / LiveKit 入口）各自加 middleware / dependency
- service 层**不关心限流**（硬规则：service 与传输解耦）

---

## 7. 桌宠端（desktop-pet）语音接入

### 7.1 前置：和 desktop-pet 开发者对齐实情
desktop-pet 语音接入**已有实现**，但非本规划作者所写。继续规划前必须对齐：
- [ ] 当前语音形态（单轮按键 / 常驻唤醒 / 两者都有）
- [ ] STT/TTS 的落点（端侧本地 / 服务端 `/v1/audio/*` / 第三方）
- [ ] 是否已实现流式 / 可打断 / 状态机
- [ ] 后端实际对接的端点和协议
- [ ] 是否有未接入的计划内能力（如唤醒词、VAD）

**输出物**：一页纸的"desktop-pet 语音现状备忘"，作为本文档 Phase V5 的输入。

### 7.2 规划对接策略（待 7.1 对齐后再定案）

两种可能：

**情况 A：desktop-pet 已有方案与本规划一致（调 `/v1/audio/*` + Dify 兼容 chat）**
- 服务端只需把 service 层建好（Phase V4-V5），客户端无改动
- 形态 B LiveKit 接入是独立的新能力叠加

**情况 B：desktop-pet 走了独立语音方案（端侧 STT/TTS / 直连第三方）**
- 需决定是否向本规划的 service 层收敛
- 若不收敛 → 语音能力在客户端自成一套，服务端 service 层只服务 robot/ 和未来 LiveKit
- 若收敛 → 需协调 desktop-pet 开发者改造客户端对接

**决策时机**：Phase V4 service 层建好（重构不改行为）后，行动选项最多的时候做此决策。

### 7.3 形态 B（LiveKit 常驻）的客户端侧预设
无论情况 A/B，LiveKit 接入都是对 desktop-pet 的**增量工作**：
- 端侧挂 Porcupine（Tauri 有 Rust binding）或 OpenWakeWord
- 检测到唤醒词 → Tauri Rust 层建 LiveKit Room → JS 侧订阅 session 状态
- 工作量：大（Porcupine 授权 + LiveKit SDK 集成 + 状态机 UI）
- 执行人：desktop-pet 维护者（需协调）
- 里程碑：**W6-W7**

---

## 8. robot/ 客户端去向

`robot/` 目录是 Python 硬件版客户端（RPi/Win 机器人），当前：
- 走 Dify `/v1/chat-messages`（后端已切 moii，协议不变）
- STT 本地 FunASR（`paraformer-zh`），不走服务端 `/v1/audio/transcribe`
- TTS 走 HTTP（`_speak_chattts`）
- 按键单轮，无唤醒词常驻、无可打断

**待决策（见第 10 节 Q3）**：
- A. 标 DEPRECATED，桌宠未来统一走 desktop-pet（Tauri）
- B. 保留为"硬件版"，和 desktop-pet 并存
- C. 把 robot/ 的语音能力迁到 desktop-pet（跨平台 Tauri 跑机器人硬件上？可行性待评估）

---

## 9. 分阶段落地

### Phase V4 ── service 层打地基（W4）
- [ ] `services/voice/__init__.py` + 三个 service（stt/tts/chat）骨架
- [ ] `providers/base.py` 扩展 `transcribe_stream` / `synthesize_stream` + 默认降级实现
- [ ] `tools/audio.py` 改兼容层 re-export
- [ ] `main.py::/v1/audio/*` 改调 service 层（行为不变，只重构）
- [ ] 单元测试：stt / tts 一次性路径 + stream 路径（用 mock provider）
- [ ] 验收：现有 `/v1/audio/*` 端点 100% 兼容，回归测试通过

### Phase V5 ── 流式 + 可打断 + 分场景限流（W5）
- [ ] **前置**：与 desktop-pet 维护者对齐当前语音接入实情（见 §7.1），产出现状备忘
- [ ] `cancel_token.py` 实装
- [ ] `providers/stt_aliyun.py` 流式实装（凭证到位后）
- [ ] `providers/tts_edge.py` 流式评估 + 实装（或降级）
- [ ] HTTP / LiveKit 分场景限流中间件
- [ ] 根据 §7.2 的情况 A/B 决定桌宠端收敛/并存策略
- [ ] 验收：desktop-pet 按键说话端到端 < 5s（无论 A/B，端到端目标不变）

### Phase V6 ── LiveKit Agent（W6）
- [ ] 引入 livekit-agents python SDK
- [ ] `services/voice/livekit_agent.py` 实装（订阅音频轨 → stream 三级链路）
- [ ] 状态机（服务端 + 客户端 mirror via DataChannel）
- [ ] desktop-pet 增 LiveKit SDK + 唤醒词（Porcupine）
- [ ] 验收：唤醒→对话→打断→结束的完整闭环，首响应 < 800ms

### Phase V7 ── 性能 & 可观测性（W7）
- [ ] 语音链路埋点全量（stt_ms / llm_ms / tts_ms / 打断率 / 唤醒假阳性率）
- [ ] 成本监控（阿里云 ASR / Edge-TTS 调用量 + 缓存命中率）
- [ ] 错误兜底演练（provider 挂、Redis 挂、LiveKit 掉线）

### Phase V8+ ── 店长端语音？
- 按 bot8p Phase 3.3 末的实际使用情况评估
- 若加入，由于 bot8p 复用 engine，service 层直接可用

---

## 10. 硬规则（不可违反）

> 复述自 memory `feedback_voice_architecture.md`。评审 PR / 改相关代码时必须对照。

1. **LiveKit Agent 不得调 HTTP `/v1/audio/*`**——必须直接函数调 voice service 层
2. **STT/TTS/Chat 逻辑只有一套 voice service**——HTTP 和 LiveKit 都是传输壳子
3. **唤醒词永远在端侧**（Porcupine/OpenWakeWord）——服务端 API 不接收唤醒常驻音频
4. **流式 STT 必须 partial/final 三态**——一次性上传只适合单轮 HTTP
5. **TTS 必须可打断**——流式生成 + cancel token，不是整段合成后播
6. **会话状态机 5 态**：`idle/listening/thinking/speaking/interrupted`，客户端 + LiveKit Agent 各自维护
7. **限流按场景拆**——HTTP STT / HTTP TTS / HTTP Chat / LiveKit session 各独立策略

**违反识别**：
- LiveKit 代码里出现 `requests.post("/v1/audio/...")` → 打回
- STT/TTS 逻辑拷贝两份 → 打回，强制抽 service 层
- 新建传输层前先问："service 层签名够不够承载流式/可打断语义？"

---

## 11. 待决项

| # | 问题 | 推荐 | 需谁拍板 |
|---|---|---|---|
| Q1 | robot/ 的未来（DEPRECATED / 保留 / 合并到 desktop-pet）？ | 保留为硬件版，但不再新增能力，全力推 desktop-pet | 邓晖 |
| Q2 | LiveKit 部署方式（自建 SFU vs LiveKit Cloud）？ | 自建 Docker（已有 docker-compose 经验） | 邓晖 + 运维 |
| Q3 | 唤醒词选 Porcupine（免费版限 3 个词）还是 OpenWakeWord（开源无限）？ | Porcupine（"小八"/"八哥"/"墨一"三个词够用，识别率高） | 邓晖 |
| Q4 | Edge-TTS 是否长期使用？（微软协议风险、带宽、音色） | 短期继续，中期评估阿里云 TTS（付费但稳定） | 邓晖 |
| Q5 | 阿里云 ASR 凭证何时到位？ | 阻塞 W5 `providers/stt_aliyun.py` 流式实装 | 邓晖 |
| Q6 | desktop-pet 当前语音接入实况？ | 需与 desktop-pet 维护者对齐（见 §7.1） | desktop-pet 维护者 |
| Q7 | desktop-pet 是否向 service 层收敛？ | 取决于 Q6 结果（情况 A 无需改动 / 情况 B 需决策） | 邓晖 + desktop-pet 维护者 |
| Q8 | desktop-pet 的语音 UI 设计稿？ | 按钮式 + 状态机灯（5 色对应 5 态） | 产品/设计 |
| Q9 | bot8p 语音何时加入？ | Phase 3.3 末评估 | 邓晖 |

---

## 12. 结束语

核心判断：
1. **service 层是地基**——W4 必做，不做就一定出现"LiveKit Agent 里内嵌 STT 调用"的技术债
2. **两种交互形态并存**——不是二选一，desktop-pet 和 robot/ 各有场景
3. **形态 A 先稳（W5 desktop-pet 按键单轮）**，形态 B 跟上（W6 LiveKit）
4. **硬规则第 10 节作为 PR 评审 checklist**，不过硬规则就打回
5. **阿里云 ASR 凭证是 W5 的阻塞因素**，提前催

下一步实际动工时，按 Phase V4 起步：先改 service 层骨架，主打"重构不改行为"，验证通过再上 V5 流式能力。
