# 语音代理端点设计（voice-proxy）

> **状态**：✅ V1-V2 + V4-V6 已落地（W3 2026-04-14），V3 阿里云 ASR 待凭证
> **分支**：`feature/voice-proxy`
> **决策依据**：`docs/product-design/stt_tts_现状与决策_2026-04-14.md`
> **作者**：邓晖

---

## 一、为什么做这个

客户端（机器人/QT 桌宠）需要 STT + TTS，但直连云 API 有三个问题：
1. **API Key 下发到客户端不安全**，被盗刷没兜底
2. **没法做短句缓存**，每次都走付费/外网调用
3. **换 provider 要挨个升客户端**（阿里云涨价想切腾讯？所有机器重装）

所以服务器加两个代理端点，客户端只认 `/v1/audio/*`，provider 是谁在 langgraph-server 里切一下就行。

### 完整语音交互链路

```
① 唤醒词检测（客户端本地、常驻低功耗）
      ↓ 命中「墨一」「小墨」等唤醒词
② 开始录音 + VAD 切段（客户端）
      ↓ 拿到用户这句话的 wav/pcm
③ POST /v1/audio/transcribe  → text
      ↓
④ POST /v1/chat-messages (inputs.input_modality="voice")  → answer
      ↓
⑤ POST /v1/audio/synthesize  → audio/mpeg
      ↓
⑥ 客户端播放
```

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

```
客户端                         langgraph-server                     外部/缓存
  │                                  │
  │ POST /v1/audio/synthesize        │
  │ {text}                           │
  ├─────────────────────────────────►│  ① Redis 命中短句 → 直接回
  │                                  │
  │                                  │  ② miss → provider.synthesize()
  │                                  ├──► Edge-TTS（微软匿名 public endpoint）
  │                                  │    或  AliyunTTS（凭证可切）
  │                                  │
  │◄────────────── audio/mpeg ──────┤  ③ 写 Redis（TTL 7天）
  │
  │ POST /v1/audio/transcribe        │
  │ Content-Type: audio/wav          │
  ├─────────────────────────────────►│  provider.transcribe(audio)
  │                                  ├──► AliyunSTT（待凭证）
  │                                  │    或  TencentSTT（备选）
  │◄────────────── {text} ──────────┤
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
STT_PROVIDER=tencent     # aliyun | tencent
TTS_PROVIDER=aliyun      # edge  | aliyun

# 加新 provider：3 步
# 1. providers/<name>.py 实现 STTProvider/TTSProvider
# 2. tools/audio.py::_build_stt/_build_tts 加一个分支
# 3. config.py 读对应环境变量
```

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

两个端点都走现有的 `auth_and_rate_limit_middleware`：
- **鉴权**：`Authorization: Bearer <LANGGRAPH_API_TOKEN>`
- **限流**：每 IP `RATE_LIMIT_MAX` 次/分钟（默认 30）

**限流够用吗？**
- 单店典型负载：10 个机器人 × 10 问/分钟 = 100 QPM
- 但语音请求命中缓存比例应该 > 70%（短句"好的""稍等"反复用），真打到 provider 的 < 30 QPM
- 如果一个 IP 触顶，大概率是机器人脚本疯了，限流是合理的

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
- 同一轮对话可能同时服务 QQ 文字 + 桌宠语音（未来），只在 aggregator 做一次压缩，不动 Agent/skill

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

### 推到 W5+ 的事
- 端侧 FunASR/ChatTTS 切换（`robot/` 现有代码保留）
- WebSocket 流式 ASR（先用 HTTP 一次性）
- 多租户独立 API Key 配额（先共用服务器 Key）
- 实时语音 VAD（当前客户端负责切帧）

### 需要协作的事
- 阿里云 NLS 凭证（运维/采购）
- 何建峰 robot/QT 客户端接入（周四下午对齐 curl 契约）

---

## 九、LiveKit 常驻架构演进（W5+，见 issue #41）

W3 voice-proxy 是 HTTP 一问一答，适合 QQ 文字、桌宠点按麦。**但"常驻唤醒 + 实时打断"的桌宠/机器人场景**（用户喊"墨一"唤醒后的连续对话）需要流式管线 — 这就是飞宇 #41 的 LiveKit Agents。

### 9.1 「常驻」的两种语义

| 方案 | 可行性 | 备注 |
|---|---|---|
| **客户端常驻 LiveKit 连接 + 持续推流**（没唤醒词直上流式） | ❌ 反模式 | 耗电/流量/隐私炸，Alexa/小爱/天猫精灵全不这么做 |
| **服务端 LiveKit Agent worker pool 常驻 + 端侧唤醒词触发入房** | ✅ 标准架构 | 业界 Alexa/Google Assistant 通行做法 |

### 9.2 推荐架构

```
客户端                                 服务端
┌──────────────┐                   ┌──────────────┐
│ 唤醒词常驻    │ ◄──── 端侧本地 ──── │              │
│ (Porcupine)   │                   │ LiveKit       │
└──────┬───────┘                   │ Agent pool    │
       │ 听到「墨一」                 │ (常驻等待)     │
       │ join room                  │              │
       ▼                           │              │
┌──────────────┐ ── WebRTC stream ►│              │
│ 实时对话      │                  │ STT/LLM/TTS   │
└──────┬───────┘ ◄── 音频回流 ───  │ (调本文档的   │
       │ 静默 5s / "再见"            │  provider 层) │
       │ leave room                │              │
       ▼                           └──────────────┘
回到唤醒词常驻（端侧低功耗）
```

**关键点：**

1. **唤醒词永远在端侧**。服务器既不接收也不判断唤醒词 — 否则违反隐私 + 流量/电量不可接受
2. **LiveKit Agent 服务端常驻**，空闲 worker 内存 <200MB、CPU 0%，挂 1000 个空房间没压力
3. **LiveKit Agent 底层仍调 voice-proxy 的 providers/**（Edge-TTS / 阿里云 STT / Whisper），**本轮 W3 的 provider 层不是白做，是 LiveKit 的地基**

### 9.3 HTTP voice-proxy 和 LiveKit 的取舍

| 维度 | HTTP (W3 已交付) | LiveKit (W5+) |
|---|---|---|
| 首字延迟 | 2-5s | <1s |
| 打断支持 | ❌ | ✅ |
| 单轮问答 | 合适 | overkill |
| 多轮长对话 | 体验差 | 明显优势 |
| 服务端资源 | 无状态便宜 | 每 room 占 WebRTC 端口/媒体服务器 |
| 部署复杂度 | Docker + Redis | 还需 LiveKit Server + TURN/STUN |

**结论：两套并存，不是替代关系**。HTTP 给 QQ 文字、桌宠点按麦、后台批量 TTS 预生成、测试/运维探针；LiveKit 给常驻唤醒的机器人/桌宠实时对话。

### 9.4 接 LiveKit 时 voice-proxy 能复用的东西

| 资产 | 用法 |
|---|---|
| `providers/base.py` / `tts_edge.py` / `stt_*.py` | LiveKit Agent 的自定义 STT/TTS 插件直接包一层 |
| `tools/audio.py::tts_cache_*` | 短句缓存（"好的""稍等"）LiveKit 不做，业务侧留着 |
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
- STT/TTS 选型决策：[`docs/product-design/stt_tts_现状与决策_2026-04-14.md`](../product-design/stt_tts_现状与决策_2026-04-14.md)
- LiveKit Agents 验证：GitHub issue #41（飞宇 feiyu9090）
- QT 桌宠客户端：GitHub issue #42（何建峰）
