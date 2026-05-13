# 语音代理端点设计（voice-proxy）

> **状态**：✅ V1-V2 + V4-V6 已落地（W3 2026-04-14），V3 阿里云 ASR 待凭证
> **分支**：`feature/voice-proxy`
> **决策依据**：`docs/product-design/stt_tts_现状与决策_2026-04-14.md`
> **作者**：邓晖

---

## 〇、全景流程图（端侧唤醒 + 两条服务端路径）

> 一张图看懂整个语音交互链路。详细拆分见 §一～§九。

### 0.1 总体交互流程

```mermaid
flowchart TB
    Start([空闲 / 低功耗常驻])
    WW["🎤 端侧唤醒词常驻<br/>Porcupine / OpenWakeWord<br/><i>服务器不接收音频（隐私/流量/电量红线）</i>"]
    Branch{"路径分支"}

    Start --> WW
    WW -->|听到「墨一」/「小墨」| Branch

    Branch -->|单轮对话<br/>W3 ✅| HTTPFlow
    Branch -->|常驻实时对话<br/>W5+ ⏸| LiveKitFlow

    subgraph HTTPFlow["路径 A：HTTP 一问一答"]
        direction TB
        H1["①端侧录音 + VAD 切段"]
        H2["POST /v1/audio/transcribe<br/>(wav/pcm/mp3) → text"]
        H3["POST /v1/chat-messages<br/>inputs.input_modality=voice<br/>→ answer (aggregator 压 ≤80字)"]
        H4["POST /v1/audio/synthesize<br/>→ audio/mpeg"]
        H5["②端侧播放"]
        H1 --> H2 --> H3 --> H4 --> H5
    end

    subgraph LiveKitFlow["路径 B：LiveKit WebRTC 实时"]
        direction TB
        L1["join room (WebRTC)"]
        L2["双向音频流<br/>支持打断 · 首字 &lt;1s"]
        L3["静默 5s / 说「再见」"]
        L4["leave room"]
        L1 --> L2 --> L3 --> L4
    end

    H5 -.-> WW
    L4 -.-> WW

    classDef wake fill:#fef3c7,stroke:#d97706,stroke-width:2px
    classDef http fill:#dbeafe,stroke:#2563eb
    classDef livekit fill:#ede9fe,stroke:#7c3aed
    class WW wake
    class H1,H2,H3,H4,H5 http
    class L1,L2,L3,L4 livekit
```

### 0.2 服务端分层（传输 / voice service / provider，三层强制解耦）

> **核心约束**（见 §十一 硬规则）：
> - HTTP 端点和 LiveKit Agent 都调 **voice service 层**，是单一真源
> - **LiveKit Agent 禁止调 HTTP `/v1/audio/*`** —— 多一跳会让实时语音延迟 +100~300ms
> - STT/TTS/Chat 逻辑**只有一套**，绝不允许两套实现漂移

```mermaid
flowchart TB
    subgraph Clients["客户端"]
        direction LR
        HC["HTTP 客户端<br/>桌宠点按麦 · 批量 TTS · 运维探针"]
        LC["LiveKit 客户端<br/>桌宠/机器人常驻唤醒"]
    end

    subgraph Transport["🔌 传输层（可互换壳子）"]
        direction LR
        HE["HTTP 端点<br/>/v1/audio/transcribe<br/>/v1/audio/synthesize<br/>/v1/chat-messages"]
        LKA["LiveKit Agent<br/>WebRTC session"]
    end

    subgraph VoiceSvc["🎯 voice service 层（单一真源 · 业务逻辑全集）"]
        direction LR
        VSTT["<b>VoiceSTTService</b><br/>transcribe()<br/>transcribe_stream()<br/>（partial/final）"]
        VChat["<b>ChatService</b><br/>invoke(modality=voice)"]
        VTTS["<b>VoiceTTSService</b><br/>synthesize()<br/>synthesize_stream()<br/>支持 cancel / 可打断"]
    end

    subgraph Providers["Provider 层（可插拔云厂商）"]
        direction LR
        PSTT["AliyunNLS · Whisper<br/>TencentSTT"]
        PLLM["LangGraph pipeline<br/>router→dispatcher→agent<br/>→aggregator._compress_for_voice"]
        PTTS["Edge-TTS · AliyunTTS"]
    end

    Cache[("Redis 短句缓存<br/>voice:tts:&lt;prov&gt;:<br/>&lt;voice&gt;:&lt;rate&gt;:&lt;sha1-16&gt;<br/>TTL 7天 · ≤120字")]

    HC --> HE
    LC --> LKA

    HE -->|函数调用| VSTT
    HE -->|函数调用| VChat
    HE -->|函数调用| VTTS

    LKA -->|函数调用<br/><b>❌ 不走 HTTP</b>| VSTT
    LKA -->|函数调用<br/><b>❌ 不走 HTTP</b>| VChat
    LKA -->|函数调用<br/><b>❌ 不走 HTTP</b>| VTTS

    VSTT --> PSTT
    VChat --> PLLM
    VTTS --> PTTS
    VTTS <-.缓存查/写.-> Cache

    classDef service fill:#fef3c7,stroke:#d97706,stroke-width:3px
    classDef warn stroke:#dc2626,stroke-width:2px
    class VSTT,VChat,VTTS service
    linkStyle 7,8,9 stroke:#dc2626,stroke-width:2px
```

**为什么这样分**
- 传输层只管协议（HTTP req/resp、WebRTC 音频帧），不放业务
- voice service 层是**业务真源** —— 流式语义、短句缓存、压缩、可打断协议都在这一层定义
- Provider 层可插拔，换云厂商（阿里云 ↔ 腾讯云）只动这一层
- 鉴权/限流在 HTTP 端点和 LiveKit Agent **各自**做，不下沉到 service（见 §五 分场景限流）

### 0.3 端 / 服分界线（最重要一条）

```mermaid
flowchart LR
    subgraph Endpoint["🖥️ 端侧职责"]
        direction TB
        E1["唤醒词常驻 (Porcupine)"]
        E2["录音 / VAD 切段"]
        E3["音频播放"]
        E4["<b>麦克风始终归端侧</b>"]
    end

    subgraph ServerSide["☁️ 服务端职责"]
        direction TB
        S1["<b>不碰唤醒音频</b>"]
        S2["STT / LLM / TTS"]
        S3["Redis 短句缓存"]
        S4["Provider 切换 / 鉴权限流"]
    end

    AntiPattern["❌ 反模式：客户端常驻推流式音频上传<br/>（业界 Alexa / 小爱 / 天猫精灵均是端侧唤醒）"]

    Endpoint -. 不做 .-> AntiPattern
    AntiPattern -. 不做 .-> ServerSide

    classDef anti fill:#fee2e2,stroke:#dc2626,stroke-width:2px
    class AntiPattern anti
```

### 0.4 场景路径决策矩阵

| 场景 | 路径 | 首字延迟 | 打断 | 状态 |
|---|---|---|---|---|
| 桌宠点按麦（单轮） | A. HTTP | 2–5s | ❌ | W3 ✅ |
| 批量 TTS 预生成（FAQ 音频缓存等） | A. HTTP | — | — | W3 ✅ |
| 运维探针 / 自动化测试 | A. HTTP | — | — | W3 ✅ |
| 桌宠/机器人唤醒后连续对话 | B. LiveKit | <1s | ✅ | W5+ ⏸ |

**关键原则：两条路径并存不替代**。HTTP 给单轮桌宠 / 批量 TTS / 运维探针；LiveKit 给常驻唤醒的实时对话。详细取舍见 §9.3。

---

## 一、为什么做这个

客户端（机器人/QT 桌宠）需要 STT + TTS，但直连云 API 有三个问题：
1. **API Key 下发到客户端不安全**，被盗刷没兜底
2. **没法做短句缓存**，每次都走付费/外网调用
3. **换 provider 要挨个升客户端**（阿里云涨价想切腾讯？所有机器重装）

所以服务器加两个代理端点，客户端只认 `/v1/audio/*`，provider 是谁在 langgraph-server 里切一下就行。

### 完整语音交互链路（摘要，详见 [§0.1 全景图](#01-总体交互流程)）

1. **唤醒词检测** — 客户端本地常驻，命中「墨一」/「小墨」
2. **录音 + VAD 切段** — 客户端生成 wav/pcm
3. `POST /v1/audio/transcribe` → `text`
4. `POST /v1/chat-messages` (`inputs.input_modality="voice"`) → `answer`
5. `POST /v1/audio/synthesize` → `audio/mpeg`
6. 客户端播放 → 回到步骤 1 常驻

**唤醒词在客户端做，不走服务器**。理由：
- 常驻麦克风 → 流式上传音频 = 延迟高 + 流量贵 + 隐私风险
- 业界标准（小爱、天猫精灵、Echo）都是端侧唤醒
- 推荐方案：Porcupine（商业，中文唤醒词自定义）/ OpenWakeWord（开源）/ snowboy（deprecated 但能跑）
- 服务器侧暂不暴露唤醒词相关接口；如需埋点可在 `inputs` 里加 `wake_source: "porcupine"` 供追踪

---

## 二、接口契约

### `POST /v1/audio/synthesize`

**请求**
```http
POST /v1/audio/synthesize HTTP/1.1
Authorization: Bearer <LANGGRAPH_API_TOKEN>
Content-Type: application/json

{"text": "你好，欢迎光临。", "voice": "zh-CN-XiaoyiNeural", "rate": "+0%"}
```

- `text` 必填（去空白后不能为空）
- `voice` 可选，默认 `EDGE_TTS_VOICE`
- `rate` 可选，默认 `EDGE_TTS_RATE`

**响应**
- `200`：二进制音频流
  - `Content-Type`: provider 决定（edge-tts 固定为 `audio/mpeg`）
  - `X-TTS-Provider`: `edge` / `aliyun`
  - `X-TTS-Cache`: `hit` / `miss`
- `400`：文本为空 / provider 拒绝
- `504`：provider 超时（`AUDIO_REQUEST_TIMEOUT`）
- `500`：内部错误

**curl**
```bash
TOKEN=$(grep ^LANGGRAPH_API_TOKEN .env | cut -d= -f2)
curl -X POST http://localhost:8100/v1/audio/synthesize \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"text":"好的，稍等"}' \
  --output /tmp/reply.mp3
```

### `POST /v1/audio/transcribe`

**请求**
```http
POST /v1/audio/transcribe HTTP/1.1
Authorization: Bearer <LANGGRAPH_API_TOKEN>
Content-Type: audio/wav           # 或 audio/pcm / audio/mp3
Content-Length: 12345

<raw audio bytes>
```

- body 是原始音频字节，不用 multipart
- `Content-Type` 告诉 provider 格式
- 上限 `AUDIO_MAX_UPLOAD_BYTES`（默认 4MB）

**响应**
- `200`：`{"text": "用户说了什么", "provider": "aliyun"}`
- `400`：请求体为空
- `413`：音频超过上限
- `501`：**当前 W3 状态** — 阿里云 NLS 凭证未配置，返回明确提示；机器人临时继续用端侧 FunASR
- `504`：provider 超时

---

## 三、架构

### 3.1 TTS 链路（synthesize）

```mermaid
sequenceDiagram
    autonumber
    participant C as 客户端
    participant S as langgraph-server
    participant R as Redis 缓存
    participant P as TTS Provider

    C->>S: POST /v1/audio/synthesize<br/>{text, voice, rate}
    S->>R: GET voice:tts:<prov>:<voice>:<rate>:<sha1-16>
    alt 缓存命中
        R-->>S: audio bytes
        S-->>C: 200 audio/mpeg<br/>X-TTS-Cache: hit
    else 缓存未命中
        R-->>S: nil
        S->>P: provider.synthesize(text)
        Note right of P: Edge-TTS (默认)<br/>或 AliyunTTS (可切)
        P-->>S: audio bytes
        S->>R: SET ... EX 604800 (7天)
        S-->>C: 200 audio/mpeg<br/>X-TTS-Cache: miss
    end
```

### 3.2 STT 链路（transcribe）

```mermaid
sequenceDiagram
    autonumber
    participant C as 客户端
    participant S as langgraph-server
    participant P as STT Provider

    C->>S: POST /v1/audio/transcribe<br/>Content-Type: audio/wav<br/>body: raw bytes (≤4MB)
    S->>S: 鉴权 + 限流 + 大小校验
    S->>P: provider.transcribe(audio)
    Note right of P: AliyunSTT (待凭证)<br/>或 TencentSTT (备选)<br/>或 Whisper dev (已通)
    alt provider 就绪
        P-->>S: text
        S-->>C: 200 {"text": "...", "provider": "..."}
    else 凭证未配置 (W3 现状)
        P-->>S: not_configured
        S-->>C: 501 未配置
    else 超时
        P--xS: timeout
        S-->>C: 504
    end
```

### 文件分布

| 路径 | 说明 |
|------|------|
| `providers/base.py` | `STTProvider` / `TTSProvider` 抽象 + `TTSResult` dataclass |
| `providers/tts_edge.py` | Edge-TTS 实现（默认） |
| `providers/tts_aliyun.py` | 阿里云 TTS 占位（凭证到位后补） |
| `providers/stt_aliyun.py` | 阿里云 ASR 占位（当前 501） |
| `providers/stt_tencent.py` | 腾讯云 ASR 占位（备选） |
| `tools/audio.py` | 工厂 `get_stt()`/`get_tts()` + Redis 缓存 |
| `main.py` | 两个端点路由 + 鉴权/限流（复用现有中间件） |
| `state.py` | 新增 `input_modality: str`（text/voice） |
| `nodes/aggregator.py` | `_compress_for_voice()` — voice 模态压缩回复 ≤80 字 |

### Provider 插拔

```python
# 切换 provider：只改环境变量
STT_PROVIDER=tencent     # aliyun | tencent | whisper | whisper_openai
TTS_PROVIDER=aliyun      # edge  | aliyun

# 加新 provider：3 步
# 1. providers/<name>.py 实现 STTProvider/TTSProvider
# 2. tools/audio.py::_build_stt/_build_tts 加一个分支
# 3. config.py 读对应环境变量
```

---

### 3.3 STT Provider 选型策略（2026-04-16 补 — Whisper 是否可替代 Aliyun）

**结论：不建议"只用 Whisper"；按场景分层混用最稳。** Aliyun 留作主力（方言鲁棒 + 流式原生），Whisper 补 dev/离线/成本敏感场景。

#### 三形态对比

| 形态 | 成本 | 10s 音频延迟 | 中文质量 | 方言鲁棒性 | 流式支持 | 离线 |
|------|-----|-----|------|------|------|------|
| **Aliyun NLS**（主力） | 免费额度 + 按次 | <1s | 好 | **强**（国内大量方言训练） | ✅ 原生 | ❌ |
| **OpenAI Whisper API**（大模型云） | $0.006/分钟 | 1-2s | large-v3 可接受 | 中 | ❌ 原生非流式 | ❌ |
| **faster-whisper self-host**（`stt_whisper.py` 已在仓） | 0（占 CPU/GPU） | CPU base 3-8s<br/>GPU large <1s | base 一般 / large 好 | 中 | ❌ 原生非流式 | ✅ |

#### 场景推荐映射

| 场景 | 推荐 provider | 原因 |
|------|---|------|
| **W4 桌宠点按麦**（HTTP 单轮 3-10s） | Aliyun 主 / Whisper 备 | 方言场景 Aliyun 胜；Whisper 可按店灰度 |
| **dev / 无凭证本地联调** | `whisper`（faster-whisper base CPU） | 已接入，无需外部 Key，启动即用 |
| **网吧无网兜底** | `whisper`（base/int8 预装） | 离线唯一可行选项 |
| **W5+ LiveKit 实时流式** | **不用 Whisper** | 必须流式 ASR；走 LiveKit 官方 plugin（Deepgram / AssemblyAI / Aliyun 流式 SDK） |
| **成本敏感试点店** | OpenAI Whisper API | 按分钟计费，小流量比 Aliyun 便宜 |

#### 硬约束

1. **不删 `providers/stt_aliyun.py`** —— 永远保留方言兜底能力
2. **Whisper 只用在能忍受 1-3s 延迟的场景** —— 实时交互走 Aliyun 或专业流式
3. **OpenAI Whisper API 不直连** —— 即使用也走服务端代理（不向桌宠暴露 Key）
4. **按店 / 按机位切换**：`site.config.stt_provider` 覆盖全局 `STT_PROVIDER`（W5+ 支持多租户配额时配套实现）

#### 落地动作（W4 不做，W5+ 补）

- [ ] `providers/stt_whisper_openai.py` — OpenAI Whisper API 实现（现只有本地 faster-whisper）
- [ ] `site.config.stt_provider` 字段贯通到 `get_stt(site_id=...)`
- [ ] 真实音频对比：方言用户 Aliyun vs Whisper large-v3 识别率（需≥ 200 条样本）

---

## 四、Redis 缓存策略

### 命中条件
- `len(text) <= TTS_CACHE_MAX_TEXT`（默认 120 字，更长的命中率低不值得存）
- 同 `provider + voice + rate + sha1(text)[:16]` 命中

### Key 设计
```
voice:tts:<provider>:<voice>:<rate>:<sha1-16>
```
- `voice:` 前缀便于 `SCAN` / `FLUSHBY` 分类
- 换 voice / rate 自动生成新 key（不会串音）
- sha1 截 16 字符够散列避撞

### Value 结构
```
b"<content_type>\n<audio_bytes>"
```
- 第一个 `\n` 之前是 content-type（ASCII），之后是音频二进制
- Redis value 是 bytes，不能跟现有 `redis_client.py`（`decode_responses=True`）共用
- 所以 `tools/audio.py` 单独起了一个 `decode_responses=False` 的连接

### TTL
默认 7 天（`TTS_CACHE_TTL=604800`）。短句"好的""稍等""欢迎光临"这种高频词 7 天热度够。

---

## 五、鉴权 + 限流

**鉴权**：所有端点一致 —— `Authorization: Bearer <LANGGRAPH_API_TOKEN>`

**限流（必须按场景拆开，共用一套规则会出问题）**

单一粗粒度 IP QPM 把语音/聊天/LiveKit 混在一起算，策略失真。按端点性质分开：

| 入口 | 限流维度 | 推荐值 | 理由 |
|------|---------|--------|------|
| `POST /v1/audio/transcribe` | 每 IP QPM | 20 | 音频体积大（MB 级），上游 STT 按调用次数计费，严一点 |
| `POST /v1/audio/synthesize` | 每 IP QPM | 60 | Redis 短句缓存命中率 >70%，真打上游 <20 QPM，可放宽 |
| `POST /v1/chat-messages` | 每 IP QPM | 30 | 维持现状（`RATE_LIMIT_CHAT`） |
| LiveKit session | 每 IP 并发 room 数 | 2 | 不是 QPM 语义 —— 长连接按"同时开几间房"限，单店机器人够用 |

**当前状态**：W3 现在 4 类共用 `auth_and_rate_limit_middleware` 的单一 IP QPM（30）。W5+ 接 LiveKit 前必须拆（见 §八 V13）。

**为什么不共用**
- 单店典型负载：10 个机器人 × 10 问/分钟 = 100 QPM 文字，但这里 TTS synthesize 可能 200+（因为每问都要合成回复）
- LiveKit 长连接和 HTTP 请求根本不是一个计量单位，硬塞一个 QPM 里要么误杀要么放过
- provider 调用成本不同（STT > TTS（带缓存）> Chat），分开限流才能做差异化的熔断/降级

---

## 六、`input_modality` 贯通

客户端走 `/v1/chat-messages` 时，在 `inputs` 里加：
```json
{
  "query": "老板来瓶可乐",
  "inputs": {
    "paper_id": "...",
    "site_id": "...",
    "input_modality": "voice"   // 新增
  },
  "conversation_id": "...",
  "response_mode": "blocking"
}
```

服务端 `dify_compat.py::_build_initial_state()` 把它塞进 `AgentState.input_modality`，
aggregator 末端检测到 `voice` 时用 `_compress_for_voice()` 把回复压到 ≤ `VOICE_REPLY_MAX_CHARS`（默认 80 字）。

**压缩策略**
1. 优先取第一句（以 `。！？;` 为断点）
2. 没合适断点就硬截断 + 省略号

**为什么不让 LLM 直接生成短回复？**
- 文本模态需要完整回复展示
- 同一轮对话可能同时服务桌宠语音 + 其他文字入口（CLI / 管理后台 / 未来接入），只在 aggregator 做一次压缩，不动 Agent/skill

---

## 六-b、会话状态机（VoiceSessionState）

LiveKit 场景有打断、恢复、静默退出等复杂交互，**必须用显式状态机**，不能用 bool 散落各处。5 态定义如下：

```mermaid
stateDiagram-v2
    [*] --> idle
    idle --> listening: 唤醒词命中 (端侧)
    listening --> thinking: VAD 静默 / STT final
    thinking --> speaking: LLM answer 就绪
    thinking --> interrupted: 用户在 LLM 思考时插话
    speaking --> interrupted: 用户插话 / VAD 检出新语音
    interrupted --> listening: TTS 立即 cancel<br/>(flush audio buffer)
    speaking --> idle: TTS 播完 + 静默超时
    listening --> idle: 长静默 · 无有效输入
    idle --> [*]: leave room / 关闭客户端
```

| 状态 | 含义 | 入口条件 | 出口条件 |
|------|------|---------|---------|
| `idle` | 空闲，端侧唤醒词常驻 | 初始 / `speaking` 播完 / `listening` 长静默 | 唤醒词命中 |
| `listening` | 采集用户语音 | 唤醒词命中 / 从 `interrupted` 恢复 | VAD 静默达阈值 / STT final |
| `thinking` | LLM 推理中 | `listening` 结束 | LLM 返回 answer / 用户插话 |
| `speaking` | 流式 TTS 播放 | `thinking` 完成 | 播放完毕 / 用户插话 |
| `interrupted` | 被打断 | `speaking`/`thinking` 中 VAD 检出新语音 | TTS/LLM 停止，过渡回 `listening` |

**落地要求**
- **LiveKit Agent 侧必须实现**（W5+，Python dataclass/Enum），状态变化发 LiveKit room event 让客户端同步 UI（桌宠表情：listening=耳朵竖起，speaking=嘴动，thinking=眨眼）
- **HTTP 路径**不强制状态机（单轮交互天然串行），但客户端 SDK 可维护 idle/listening/speaking 三态以同步 UI
- **interrupted 的语义最关键** —— TTS 必须支持 `cancel_token`，被打断时立刻停播 + flush buffer，不能"播完当前句再停"
- 状态机**由客户端/Agent 维护，服务端 voice service 层无状态** —— 每个 transcribe_stream/synthesize_stream 调用是独立的，cancel 通过 async cancellation / cancel token 传递

---

## 七、配置一览

| 环境变量 | 默认值 | 说明 |
|---------|--------|------|
| `STT_PROVIDER` | `aliyun` | `aliyun` / `tencent` |
| `TTS_PROVIDER` | `edge` | `edge` / `aliyun` |
| `ALIYUN_NLS_APPKEY` | 空 | 阿里云 NLS AppKey |
| `ALIYUN_NLS_TOKEN` | 空 | 预签发 token（由运维定期刷新） |
| `ALIYUN_NLS_REGION` | `shanghai` | NLS 区域 |
| `EDGE_TTS_VOICE` | `zh-CN-XiaoyiNeural` | Edge-TTS 人设（女声活泼） |
| `EDGE_TTS_RATE` | `+0%` | 语速 |
| `TTS_CACHE_TTL` | `604800`（7天） | Redis TTL |
| `TTS_CACHE_MAX_TEXT` | `120` | 超过则不缓存 |
| `AUDIO_MAX_UPLOAD_BYTES` | `4194304`（4MB） | 上传上限 |
| `AUDIO_REQUEST_TIMEOUT` | `15` | provider 调用超时 |
| `VOICE_REPLY_MAX_CHARS` | `80` | 语音模态回复上限 |

---

## 八、W3 交付范围 & 后续

### 已交付（W3，2026-04-14 ~ 04-16）

| # | 子任务 | 状态 |
|---|--------|------|
| V1 | Provider 骨架 + 工厂 + 配置 | ✅ |
| V2 | Edge-TTS 实现 + curl 跑通 | ✅ |
| V3 | 阿里云 ASR 实现 | ⏸️ 等凭证（已占位 501） |
| V4 | `/v1/audio/*` 端点 + 鉴权 | ✅ |
| V5 | Redis TTS 缓存 | ✅ |
| V6 | `input_modality` 贯通 + 回复压缩 | ✅ |
| V7 | 本文档 | ✅ |
| V8 | 本地 Whisper STT（dev 验证用） | ✅ |

### W5+ 必补项（不做完直接上 LiveKit 会出架构债）

> 邓晖 2026-04-16 架构审查点名，优先级从高到低。详细理由见 §十一 硬规则。

| # | 子任务 | 状态 | 关联硬规则 |
|---|--------|------|------------|
| **V9**  | **voice service 层抽象**（`services/voice/`，HTTP + LiveKit 共用） | ⏳ 规范已定，代码待做 | §十一 #1、#2 |
| **V10** | **流式 STT** —— `transcribe_stream()` async gen，支持 partial/final | ⏸️ W5+ | §十一 #4 |
| **V11** | **可打断 TTS** —— `synthesize_stream()` + cancel token，流式生成 + 中途 abort | ⏸️ W5+ | §十一 #5 |
| **V12** | **会话状态机** —— `VoiceSessionState` 5 态，LiveKit Agent 侧实现 | ⏸️ W5+ | §十一 #6 |
| **V13** | **分场景限流** —— `/audio/transcribe` / `/audio/synthesize` / `/chat-messages` / LiveKit session 各自策略 | ⏸️ W5+ | §十一 #7 |
| V14 | LiveKit Agent 接入（陈洪印 issue #41），必须过 V9-V13 | ⏸️ W5+ | 全部 |

### 推到 W5+ 的其他事
- 端侧 FunASR/ChatTTS 切换（`robot/` 现有代码保留）
- 多租户独立 API Key 配额（先共用服务器 Key）
- 实时语音 VAD（当前客户端负责切帧）

### 需要协作的事
- 阿里云 NLS 凭证（运维/采购）
- 何建峰 robot/QT 客户端接入（周四下午对齐 curl 契约）

---

## 九、LiveKit 常驻架构（W4 落地，见 PR #72 / #73）

W3 voice-proxy 是 HTTP 一问一答，适合桌宠点按麦、批量 TTS、运维探针。**但"常驻唤醒 + 实时打断"的桌宠场景**（用户喊"墨一"唤醒后的连续对话）需要流式管线 — W4 H0（token 端点）+ J1（Agent worker）已落地，**v6.1 owner 互换后由邓晖合并整条线**。

### 9.0 落地状态（2026-04-27）

| 模块 | 状态 | 位置 |
|---|---|---|
| Token 端点 `POST /v1/livekit/token` | ✅ H0 | `apps/moii/api_livekit.py` |
| Agent worker entrypoint | ✅ J1 | `apps/moii/services/voice/livekit_agent.py` |
| 适配桥（STT/TTS/LLM 三窄接口） | ✅ J1 | `apps/moii/services/voice/lk_adapters.py` |
| 5 态状态机（事件镜像） | ✅ J1 | `livekit_agent.py` 把 SDK 事件原样推 DataChannel；`agent_state.py` 仅 review-fix 验证（生产路径 dead code，见 §9.4） |
| barge-in (`allow_interruptions=True`) | ✅ J1 |  |
| docker-compose `livekit` profile | ✅ J1 | `docker-compose.yaml` |
| 容器端到端联调 | ⏳ W5 |  |
| 多参与者（网管旁听 / 多端） | ❌ 不做 | 范围已砍 |

### 9.1 房模型（单 user + agent，不做多参与者）

- **一个客户机一个 room**，名字 `<prefix>-<site_id>-<machine_no>`（默认前缀 `moii`）。
- 同台机多 tab 同时来：identity 拼 8 位 uuid 后缀，避免 LiveKit "same identity 互踢"。
- room 内只有两个人：桌宠 user + Agent。**不做** 网管旁听 / 多端协同 / 用户互连。砍这条范围让 token 端点不需要 ACL，Agent 也不需要广播逻辑。
- room 抽象：与 W4 D1 `/v1/room/{id}/...` HTTP room 是**两个东西**。前者是 LiveKit SFU room（媒体层），后者是 guidance FSM session（业务层）。两者通过 `paper_id + machine_no` 关联。

### 9.2 Token 端点契约（H0）

服务端按 `site_id + machine_no` 强制生成 room，**客户端不得覆盖**：

- 请求体 `extra="forbid"` — 传 `room` / 任何额外字段直接 422
- 部署有 `UPSTREAM_AUTH_USERNAME` 时 site_id 必须一致（防跨店 token）
- TTL 默认 `LIVEKIT_TOKEN_TTL_SEC=3600`，桌宠临过期前重签
- `LIVEKIT_ENABLED=false` 时 503，桌宠回退 HTTP 路径

JWT grants：`room_join` + `can_publish` + `can_subscribe`，绑死单 room 名。

### 9.3 Agent worker 进程模型（J1）

`livekit-agents` 标准 worker：

- `cli.run_app(WorkerOptions(entrypoint_fnc=entrypoint))` 起常驻进程
- LiveKit dispatch 给 worker 一个 room → `entrypoint(ctx)` 执行
- `VoiceAssistant(vad=silero, stt/tts/llm=lk_adapters 子类)` 跑会话
- `chat_once` 走完整 langgraph 链路（dispatcher → router → skill → aggregator → responder），**不裸调 LLM**
- **不做 idle 主动 disconnect**（J1 rc 后已删除）：Agent 与 room / participant 同生同死，散场由客户端 `room.disconnect()` 或 SFU 清房触发

容器（J1 rc 后落定）：LiveKit worker **内嵌在 `langgraph-moii` 进程**（独立 `livekit-agent` 容器已删除）—— `LIVEKIT_ENABLED=true` 且凭证齐全时由 lifespan 在主进程启动 Worker 线程。`docker compose --profile livekit up` 只负责拉 SFU（`livekit-server`）。`apps/moii/agents_runner.py` 保留作 dev 调试 / console 模式入口，不进生产容器。

### 9.4 5 态状态机 + DataChannel mirror（J1）

```
idle → listening → thinking → speaking → (interrupted | idle)
```

转移由 livekit-agents `VoiceAssistant` 事件驱动（`user_started_speaking` / `user_speech_committed` / `agent_started_speaking` / `agent_stopped_speaking`）。每次转移把当前态打成事件：

```json
{ "type": "agent_state", "new": "speaking" }
```

通过 `local_participant.publish_data(reliable=True)` 推给桌宠。

**实现选择（J1 rc 后落定）**：
- 服务端**不做 transition 白名单校验** — `livekit_agent.py` 把 SDK 状态事件原样推 DataChannel，不再调 `AgentStateMachine.transition`。代码注释明确："强行卡 transition 会丢事件、灯不亮，直接把事件原样推给客户端"。
- `apps/moii/services/voice/agent_state.py` 仍在仓里，但**生产路径已是 dead code**，仅留作 review-fix 验证（`test_agent_state.py` 同源）。
- DataChannel payload **只发 `new`**，不发 `old`（避免和客户端镜像状态机不一致时给错误 transition 信号）。桌宠端拿 `msg.old` 必 undefined。

**客户端**据 `new` 亮 5 色灯，自己维护可选的本地状态机镜像（用于 UI 动画），但**不依赖 transition 校验**——服务端不保证连续转移合法。

### 9.5 「常驻」的两种语义

| 方案 | 可行性 | 备注 |
|---|---|---|
| **客户端常驻 LiveKit 连接 + 持续推流**（没唤醒词直上流式） | ❌ 反模式 | 耗电/流量/隐私炸，Alexa/小爱/天猫精灵全不这么做 |
| **服务端 LiveKit Agent worker pool 常驻 + 端侧唤醒词触发入房** | ✅ 标准架构 | 业界 Alexa/Google Assistant 通行做法 |

### 9.6 推荐架构

```mermaid
flowchart LR
    subgraph Client["🖥️ 端侧（桌宠 / 机器人）"]
        direction TB
        WW["唤醒词常驻<br/>(Porcupine)<br/><i>端侧本地，低功耗</i>"]
        Talk["实时对话状态<br/>持续 WebRTC 推流"]
        WW -->|听到「墨一」<br/>join room| Talk
        Talk -->|静默 5s / 说「再见」<br/>leave room| WW
    end

    subgraph Server["☁️ 服务端"]
        direction TB
        Pool["LiveKit Agent pool<br/>常驻 worker<br/><i>空闲 <200MB · 挂 1000 空房无压力</i>"]
        VS["🎯 voice service 层<br/><b>与 HTTP 端点共用</b><br/>transcribe_stream / synthesize_stream / cancel"]
        Pool -->|函数调用<br/><b>❌ 禁止 requests.post('/v1/audio/*')</b>| VS
    end

    Talk ==>|WebRTC 音频流| Pool
    Pool ==>|音频回流<br/>首字 <1s · 支持打断| Talk

    AntiPattern["❌ 反模式：<br/>LiveKit Agent 调 HTTP /v1/audio/*<br/>多一跳 · 延迟 +100~300ms · 两套实现漂移"]
    Pool -.不允许.- AntiPattern

    classDef wake fill:#fef3c7,stroke:#d97706,stroke-width:2px
    classDef active fill:#ede9fe,stroke:#7c3aed
    classDef server fill:#dbeafe,stroke:#2563eb
    classDef service fill:#fef3c7,stroke:#d97706,stroke-width:3px
    classDef anti fill:#fee2e2,stroke:#dc2626,stroke-width:2px
    class WW wake
    class Talk active
    class Pool server
    class VS service
    class AntiPattern anti
```

**关键点：**

1. **唤醒词永远在端侧**。服务器既不接收也不判断唤醒词 — 否则违反隐私 + 流量/电量不可接受
2. **LiveKit Agent 服务端常驻**，空闲 worker 内存 <200MB、CPU 0%，挂 1000 个空房间没压力
3. **LiveKit Agent 直接调 voice service 层，不走 HTTP** —— 绕过 HTTP 端点避免多一跳 +100~300ms 延迟，更避免两套 STT/TTS 实现漂移。W3 的 provider 层和未来的 voice service 层都是 LiveKit 的地基（见 §十一 #1、#2）

### 9.7 HTTP voice-proxy 和 LiveKit 的取舍

| 维度 | HTTP (W3 已交付) | LiveKit (W5+) |
|---|---|---|
| 首字延迟 | 2-5s | <1s |
| 打断支持 | ❌ | ✅ |
| 单轮问答 | 合适 | overkill |
| 多轮长对话 | 体验差 | 明显优势 |
| 服务端资源 | 无状态便宜 | 每 room 占 WebRTC 端口/媒体服务器 |
| 部署复杂度 | Docker + Redis | 还需 LiveKit Server + TURN/STUN |

**结论：两套并存，不是替代关系**。HTTP 给桌宠点按麦（单轮）、后台批量 TTS 预生成、测试/运维探针；LiveKit 给常驻唤醒的机器人/桌宠实时对话。

### 9.8 LiveKit 复用的现成资产

> H0 落地时已抽出 voice service 层（`apps/moii/services/voice/`），HTTP 端点和 LiveKit Agent 共用一套业务逻辑。lk_adapters 直接函数调，**不再走 HTTP** — 这是硬规则 #1。

| 资产 | 用法 |
|---|---|
| `services/voice/*` ✅ 已建 | LiveKit Agent 必须调这里，禁止调 HTTP `/v1/audio/*`（lk_adapters 严格守护） |
| `providers/base.py` / `tts_edge.py` / `stt_*.py` | voice service 底层依赖；LiveKit Agent 不直接 import provider，只通过 service |
| `tools/audio.py::tts_cache_*` | 短句缓存（W5+ 下沉到 `services/voice/`） |
| `nodes/aggregator.py::_compress_for_voice` | 无论哪种传输层，voice 模态压回复都是 Agent 末端做 |
| `state.py::input_modality` | Agent 感知"这轮是语音还是文字"，与传输层无关 |
| `config.py` 语音配置块 | provider 切换、缓存 TTL 等运维常量 |

**可能退役的部分（LiveKit 全面上线后）：**
- `main.py::/v1/audio/*` 两个 HTTP 端点（但预计保留，见 §9.3 "两套并存"）
- `scripts/voice_*_demo.sh` 测试脚本（可改造成 LiveKit 版本）

---

## 十、相关文档

- 客户端接入指南（PC 桌宠/QT/Electron，三场景）：[`docs/api-design/voice_client_integration.md`](../api-design/voice_client_integration.md)
- 桌宠对话页语音接入（面向 #42 何建峰）：[`docs/api-design/desktop_pet_voice.md`](../api-design/desktop_pet_voice.md)
- 桌宠 LiveKit 接入（实时双工，§9 配套）：[`docs/api-design/desktop_pet_livekit.md`](../api-design/desktop_pet_livekit.md)
- STT/TTS 选型决策：[`docs/product-design/stt_tts_现状与决策_2026-04-14.md`](../product-design/stt_tts_现状与决策_2026-04-14.md)
- LiveKit Agents 验证：GitHub issue #41（陈洪印 feiyu9090）
- QT 桌宠客户端：GitHub issue #42（何建峰）

---

## 十一、硬规则（接入必读，违反即打回）

> 这些不是"文档里的建议"，是**代码评审、PR 合并、客户端接入**都必须守住的红线。邓晖 2026-04-16 架构审查明确点名。

### #1 LiveKit Agent 禁止调 HTTP `/v1/audio/*`

- **违规长什么样**：`requests.post(f"{base}/v1/audio/transcribe", data=audio_bytes)` 出现在 LiveKit Agent 代码里
- **为什么不行**：多一跳序列化 + 鉴权 + 限流 + 网络 RTT，实时语音延迟 +100~300ms。本地进程内函数调用是 μs 级，HTTP 是 ms 级
- **正确做法**：`from services.voice import voice_stt_service; async for chunk in voice_stt_service.transcribe_stream(audio_iter): ...`

### #2 STT/TTS/Chat 逻辑只有一套（voice service 层）

- **违规长什么样**：HTTP 端点和 LiveKit Agent 各自写一遍"Redis 查缓存 → miss 调 provider → 写缓存"
- **为什么不行**：两套实现必然漂移（短句判定长度不一致、provider 超时处理不一致、埋点字段不一致），换云厂商要改两处
- **正确做法**：传输层（`main.py::/v1/audio/*` 和 LiveKit Agent）只做协议转换（req/resp 解包、音频帧拼接），业务逻辑全在 `services/voice/`

### #3 唤醒词永远在端侧，服务端不碰唤醒音频

- **违规长什么样**：任何 `wake_word_detect()` / `is_wake_word()` 出现在 langgraph-server
- **为什么不行**：常驻麦流式上传 = 耗电 + 流量 + 隐私三炸。业界 Alexa/小爱/天猫精灵都是端侧唤醒，不是技术问题是设计红线
- **正确做法**：客户端（Porcupine/OpenWakeWord）识别唤醒词后才向服务端发音频；服务端可选接收 `inputs.wake_source="porcupine"` 埋点

### #4 流式 STT 必须支持 partial / final 三态

- **违规长什么样**：LiveKit 场景还在用 `POST /v1/audio/transcribe` 一次性上传整段音频
- **为什么不行**：实时对话用户话说到一半就要有反馈（桌宠表情先动、UI 显示转写中），等 final 再响应体验就崩了
- **正确做法**：`VoiceSTTService.transcribe_stream()` 返回 `AsyncIterator[TranscriptChunk]`，chunk 带 `is_final: bool`。HTTP 端点可降级包一层"等 final 再返回"

### #5 TTS 必须可打断（流式生成 + cancel 协议）

- **违规长什么样**：`synthesize()` 返回完整音频 bytes，播放端拿到再切片播 —— 插话时已经合成完了，浪费
- **为什么不行**：实时对话里"用户插话立即停播"是基本体验。整段合成再播 = 用户说话时 AI 还在说上一句，体验崩
- **正确做法**：`VoiceTTSService.synthesize_stream(text, cancel_token)` 流式产出 audio chunks，`cancel_token.cancel()` 立刻停止生成 + flush buffer

### #6 会话状态机（VoiceSessionState）由客户端/Agent 维护

- **5 态**：`idle / listening / thinking / speaking / interrupted`（详见 §六-b）
- **违规长什么样**：用一堆 `is_listening: bool, is_speaking: bool` 标志位散落各处
- **为什么不行**：打断/恢复/静默退出路径多，标志位组合会出非法态（例如 `is_speaking && is_listening`）
- **正确做法**：显式 `Enum` + 状态转移表，LiveKit Agent 侧实现，状态变化发 room event 让客户端同步 UI

### #7 限流按场景拆，不用单一 IP QPM

- **违规长什么样**：所有端点共用 `RATE_LIMIT_CHAT=30` per IP per minute
- **为什么不行**：语音请求大/聊天请求多/LiveKit 长连接根本不是一个计量单位，混算要么误杀要么放过
- **正确做法**：见 §五 分场景限流表。LiveKit session 用"并发 room 数"而非 QPM

### #8 场景选路径的硬映射

不允许"看心情选"，按以下硬映射：

| 场景 | 路径 |
|---|---|
| 桌宠点按麦（单轮） | **HTTP** `/v1/audio/*` + `/v1/chat-messages` |
| 批量 TTS 预生成（如 FAQ 音频缓存） | **HTTP** `/v1/audio/synthesize` |
| 运维探针 / 自动化测试 | **HTTP**（脚本友好） |
| 桌宠/机器人唤醒后连续实时对话 | **LiveKit** WebRTC session |

新场景接入前在 PR 描述里对照本表说明选哪条，理由是什么。
