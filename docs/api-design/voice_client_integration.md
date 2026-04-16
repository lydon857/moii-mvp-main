# PC 客户端语音接入指南

> **⚠️ 2026-04-16 更新**：QQ 机器人语音消息入口（§内出现的 QQ/微信 场景引用）**整体暂缓**（见 memory `project_qq_bot_deferred.md`）。HTTP 语音路径主场景收敛为：桌宠点按麦单轮 / 批量 TTS 预生成 / 运维探针 / 自动化测试。
>
> **受众**：桌宠（QT/Electron）、后台常驻助手、对话 WebApp 等 PC 客户端开发者
> **服务端**：langgraph-server v8，暴露 `/v1/chat-messages` + `/v1/audio/synthesize` + `/v1/audio/transcribe`
> **状态**：W3 已可用（Edge-TTS 已通 / 本地 Whisper dev 环境 / 阿里云 ASR 待凭证）
> **作者**：邓晖  **2026-04-14**

---

## 〇、读前必知

三件事先讲明白，后面不再重复：

1. **唤醒词不走服务器**。你听到的「唤醒」全在客户端本地完成（Porcupine/OpenWakeWord）。服务器只接收"用户已经开始说话"之后的数据。
2. **服务器是无状态的**。每次对话靠 `conversation_id` 串起来，客户端负责生成/保存。
3. **三个端点，各管一件事，可独立使用**：
   - 录音转文字 → `POST /v1/audio/transcribe`
   - 拿业务回复 → `POST /v1/chat-messages`
   - 文字转语音 → `POST /v1/audio/synthesize`
   同一个麦克风按钮能不能用，完全取决于你按什么顺序拼这三个。

---

## 一、三个场景对照表

| 场景 | 触发 | 输入模态 | 回复模态 | 是否长文本 |
|---|---|---|---|---|
| **A. 对话页麦克风**（点按录音） | 用户主动点麦 | 语音 | 文字默认显示，用户点"朗读"再播 | ✅ 完整回复 |
| **B. 后台常驻 + 唤醒词**（「墨一」） | 端侧唤醒词 | 语音 | 语音自动播 | ❌ 压到 ≤80 字 |
| **C. 桌宠麦克风按钮**（点击开麦） | 用户点桌宠麦 | 语音 | 文字 + 可选语音 | ✅ 或 ❌（看 UI） |

**如何告诉服务端"回复要长还是要短"？**
在 `/v1/chat-messages` 的 `inputs.input_modality` 里传：
- `"text"`（默认）或不传 → 完整回复，适合屏幕阅读（场景 A、C）
- `"voice"` → 服务端在 aggregator 末端压到 ≤80 字，取第一句，适合直接朗读（场景 B）

---

## 二、接口契约（速览）

### 2.1 鉴权

所有请求都要带：
```
Authorization: Bearer <LANGGRAPH_API_TOKEN>
```

Token 由运维分发，**不要硬编码进客户端二进制**，走服务器代发或启动时拉。

### 2.2 `/v1/audio/transcribe` — 录音转文字

**请求**
```
POST /v1/audio/transcribe
Content-Type: audio/wav         # 或 audio/pcm / audio/mp3 / audio/m4a
<raw audio bytes>                # 不要用 multipart
```
上限 `AUDIO_MAX_UPLOAD_BYTES`（默认 4MB，约 2 分钟 16kHz 单声道 wav）。

**响应**
```json
{ "text": "充一百送多少钱", "provider": "whisper" }
```
- `501`：provider 未配置（线上阿里云凭证缺失时出现）
- `413`：音频太大
- `504`：STT 超时
- `200` + 空 text：音频里啥都没识别出来（客户端应提示"没听清再说一次"）

### 2.3 `/v1/chat-messages` — 拿业务回复

**请求**
```json
POST /v1/chat-messages
{
  "query": "充100送多少",
  "inputs": {
    "paper_id": "u_12345",
    "site_id": "5009992233",
    "input_modality": "voice"
  },
  "conversation_id": "conv_abc",
  "response_mode": "blocking",
  "user": "u_12345"
}
```

**字段说明**
- `paper_id`：用户身份（网吧会员卡号 / 桌宠绑定 ID），memory 系统靠这个存取画像
- `site_id`：门店 ID（决定菜单、套餐、会员等级）
- `input_modality`：见 §1 表
- `conversation_id`：同一次对话串联用，客户端生成/保存（UUID 或 `client_kind + paper_id + 时间戳`）
- `response_mode`：`blocking`（一次性拿完整结果）或 `streaming`（SSE 流）

**响应**
```json
{
  "event": "message",
  "conversation_id": "conv_abc",
  "answer": "目前没有可用的套餐哦…",
  "metadata": { "intent": "billing", "trace_id": "..." }
}
```

### 2.4 `/v1/audio/synthesize` — 文字转语音

**请求**
```json
POST /v1/audio/synthesize
{ "text": "你好，欢迎光临", "voice": "zh-CN-XiaoyiNeural", "rate": "+0%" }
```
`voice` / `rate` 可省略（走服务端默认）。

**响应**
- 二进制音频流
- `Content-Type: audio/mpeg`（Edge-TTS 固定 MP3）
- `X-TTS-Cache: hit | miss`（同文本 7 天内复用缓存，7000+ 字以下都缓存）

---

## 三、场景 A：对话页麦克风（点按录音）

### 3.1 交互时序

```
用户点"🎤"按钮
    ↓  开始录（16kHz 单声道 wav 或 pcm）
用户再点一次 或 VAD 检测到静默 >1.5s
    ↓  停止录音
POST /v1/audio/transcribe  → { text: "…" }
    ↓  UI 把识别文本放进输入框，用户可改
用户点"发送" 或 自动发送
    ↓
POST /v1/chat-messages (input_modality="text")  → answer
    ↓  气泡显示文字回复
（可选）用户点回复气泡旁的"🔊"
    ↓
POST /v1/audio/synthesize (text=answer) → MP3 → 播放
```

### 3.2 Python 参考实现（可直接跑）

```python
import requests, uuid, io

API = "http://localhost:8100"
TOKEN = "<LANGGRAPH_API_TOKEN>"
HEAD = {"Authorization": f"Bearer {TOKEN}"}
CONV = f"scene_a_{uuid.uuid4().hex[:8]}"

def transcribe(wav_bytes: bytes) -> str:
    r = requests.post(f"{API}/v1/audio/transcribe",
        headers={**HEAD, "Content-Type": "audio/wav"},
        data=wav_bytes, timeout=20)
    r.raise_for_status()
    return r.json()["text"]

def chat(text: str, paper_id: str, site_id: str) -> str:
    r = requests.post(f"{API}/v1/chat-messages",
        headers={**HEAD, "Content-Type": "application/json"},
        json={
            "query": text,
            "inputs": {"paper_id": paper_id, "site_id": site_id,
                       "input_modality": "text"},    # A 场景要完整回复
            "conversation_id": CONV,
            "response_mode": "blocking",
            "user": paper_id,
        }, timeout=15)
    return r.json()["answer"]

def tts(text: str) -> bytes:
    r = requests.post(f"{API}/v1/audio/synthesize",
        headers={**HEAD, "Content-Type": "application/json"},
        json={"text": text}, timeout=10)
    return r.content
```

### 3.3 QT/C++ 要点提示（不贴完整代码）

- 录音用 `QAudioSource`，设 `QAudioFormat`：sampleRate=16000、channelCount=1、sampleFormat=Int16
- 录出来是 PCM，Content-Type 填 `audio/pcm`（whisper 不认时客户端自己封 wav 头）
- HTTP 用 `QNetworkAccessManager`，body 二进制直接用 `setRawHeader` + `QByteArray`
- 播放 MP3 用 `QMediaPlayer` + `QBuffer`

---

## 四、场景 B：后台常驻 + 唤醒词（「墨一」）

这是最难的场景，讲仔细点。

### 4.1 完整状态机

```
     ┌──────────────┐
     │ 休眠（只跑唤醒词） │◄──────────────────┐
     └──────┬───────┘                     │
            │ 听到"墨一"/"小墨"           │ 静默 5s 或说"再见"
            ▼                             │
     ┌──────────────┐                     │
     │ 播提示音 叮   │                     │
     └──────┬───────┘                     │
            │                             │
            ▼                             │
     ┌──────────────┐                     │
     │ 开麦录音 + VAD │                   │
     └──────┬───────┘                     │
            │ VAD 检测到说话结束（静默 1.2s）│
            ▼                             │
     ┌──────────────┐                     │
     │  STT 识别     │                    │
     └──────┬───────┘                     │
            │                             │
       ┌────┴────┐                        │
       │识别非空 │                        │
       └────┬────┘                        │
            │ 否 → 回休眠                 │
            │ 是                           │
            ▼                             │
     ┌──────────────┐                     │
     │  chat (voice)  │                   │
     └──────┬───────┘                     │
            │                             │
            ▼                             │
     ┌──────────────┐                     │
     │  TTS 播放     │───────────────────┘
     └──────────────┘
```

### 4.2 唤醒词选型（客户端本地）

| 库 | 许可证 | 中文自定义词 | Mac | Win | 延迟 |
|---|---|---|---|---|---|
| **Porcupine**（picovoice） | 商业（个人免费，机器人量产需谈） | ✅ console 训练 | ✅ | ✅ | <100ms |
| OpenWakeWord | Apache 2.0 | ❌ 需自训模型 | ✅ | ✅ | ~200ms |
| Snowboy | abandoned | ✅ 但不维护 | — | — | — |

**推荐 Porcupine**。开发阶段免费 AccessKey，去 [console.picovoice.ai](https://console.picovoice.ai) 训练「墨一」「小墨」两个中文词，下载 `.ppn` 文件，客户端 SDK 直接加载。

### 4.3 「是不是在对墨一说话」的判定（重要）

假设你在网吧，旁边桌客人大声说话，碰巧被唤醒词误触发了，你不能让机器人真的应答——这会吓到客人且浪费 token。业界的组合拳：

1. **冷启动门限（最简单，必须做）**
   - 唤醒后开麦 3 秒内若 VAD 未检出任何人声 → 回休眠，不调 STT
   - 成本几乎为零，能挡住大部分假唤醒

2. **识别后文本过滤**
   - STT 出文本长度 < 2 个汉字 → 丢弃
   - 文本匹配噪声词表（"啊""嗯""哦""额"单字）→ 丢弃
   - 文本与已知常见误触发词（店内 BGM 歌词等）相似度高 → 丢弃

3. **RMS 音量门限**
   - 录制到的音频 RMS 低于阈值（例如 -35dBFS）→ 认为是背景噪声，不送 STT

4. **二级唤醒**（可选，体验更好但实现复杂）
   - 主唤醒词「墨一」后，要求 1 秒内出现业务关键词（"充值""菜单""多少钱"等）才响应
   - 否则回休眠

5. **方向检测**（只有麦克风阵列硬件才能做，机器人上能做，单麦 PC 做不了）

**起步只做 1+2+3 就够**，覆盖 >90% 误触发。二级唤醒 M2 再考虑。

### 4.4 Python 伪代码骨架（pvporcupine + sounddevice + webrtcvad）

```python
import pvporcupine, sounddevice as sd, webrtcvad
import numpy as np, requests

porcupine = pvporcupine.create(
    access_key="<YOUR_PICOVOICE_KEY>",
    keyword_paths=["./moii_zh.ppn"],  # 自己训的
)
vad = webrtcvad.Vad(2)                # 0-3 敏感度，2 够了

def wake_loop():
    with sd.InputStream(samplerate=porcupine.sample_rate,
                        channels=1, dtype="int16",
                        blocksize=porcupine.frame_length) as stream:
        while True:
            frame, _ = stream.read(porcupine.frame_length)
            if porcupine.process(frame.flatten()) >= 0:
                play("./ding.wav")
                wav = record_with_vad(max_sec=8, silence_sec=1.2)
                if not has_speech(wav):     # 判定 1
                    continue
                text = http_transcribe(wav)
                if len(text) < 2 or text in NOISE_WORDS:  # 判定 2
                    continue
                answer = http_chat(text, modality="voice")
                mp3 = http_tts(answer)
                play_bytes(mp3)
```

### 4.5 能耗与常驻

- Porcupine 常驻占 CPU ~1-2%、内存 <30MB，对 PC 无压力
- **只有唤醒词引擎跑 100% 时间**，STT/chat/TTS 只在命中后打一次网络
- 网络流量：一天假设被唤醒 200 次 × 平均 50KB 音频 + 5KB 回复 ≈ 10MB/天

---

## 五、场景 C：桌宠点击麦克风

技术上是场景 A 的子集。区别只在 UI：

- 桌宠头顶/旁边一个麦克风 icon，按下开始、松开结束（类似微信"按住说话"）
- 或按一下进入"聆听"状态 2 秒内必须说话，否则自动取消
- 回复默认气泡文字，桌宠自带 TTS 播放 icon 让用户点

**推荐**：`input_modality="voice"`（桌宠空间有限，用户更愿听不愿读）+ 回复气泡显示完整文字 + 自动播放压缩后的短句。
→ 做法：`input_modality=voice` 拿压缩短句用于 TTS，同时如果业务需要看完整文字，分两次请求（一次 `text` 一次 `voice`）成本高，不建议。**让压缩短句就是展示内容**，够用。

---

## 六、错误处理与重试

| 错误 | 处理 |
|---|---|
| `/transcribe` 返回 `501` | 提示"当前语音识别未配置"，降级为输入框文字输入 |
| `/transcribe` 返回空 text | 提示"没听清，再说一次" |
| `/chat-messages` 5xx | 自动重试 1 次（指数退避 500ms），仍失败播放"系统开小差了" |
| `/synthesize` 504 超时 | 不阻断 UI，文字照常显示，仅 TTS 失败时静默降级 |
| 网络断开 | 所有按钮 disable + 顶部 banner "已离线"，不要闪退 |

---

## 七、延迟预算（当前实测，典型 4G 网络）

| 步骤 | 延迟 |
|---|---|
| 录音 4 秒 | 4s（用户实际说话时长） |
| `/transcribe`（whisper base CPU） | 1.5–2.5s |
| `/chat-messages`（单 Agent 命中缓存） | 0.3–0.8s |
| `/chat-messages`（多 Agent LLM 融合） | 1.5–3s |
| `/synthesize`（缓存命中） | <50ms |
| `/synthesize`（缓存未命中 Edge-TTS） | 0.6–1.2s |
| MP3 播放 | 音频本身时长 |

**场景 B（唤醒 → 听到机器人回复）总耗时：约 3–6 秒**。W5+ 若切 LiveKit 实时流，能压到 1.5 秒内。

---

## 八、安全与隐私

- 客户端不要保存用户语音超过单次会话，别本地存档案
- `paper_id` 客户端自己维护，服务端不知道人脸/姓名/身份证
- 唤醒词在端侧处理，用户说的所有话在"没触发唤醒词"时不离开客户端
- `conversation_id` 建议按"店 + 用户 + 会话起始时间"拼，便于排查问题时查 Langfuse trace

---

## 九、下一步（W4+，告知而已，你现在不用操心）

- **LiveKit Agents 实时流**（见 GitHub issue #41）：WebRTC 替代 HTTP，支持打断、VAD 云端化、<1s 首字
- **阿里云 NLS 上线**：`STT_PROVIDER=aliyun` 切回云端生产，客户端零改动
- **多模态画像**：`paper_id` 绑定 QQ/微信/人脸，跨设备同步对话

---

## 十、对接联系人

- **服务端**：邓晖（本文档作者）
- **机器人/QT 客户端**：何建峰（issue #42）
- **LiveKit 实时语音**：陈洪印（issue #41）

有问题先看 `docs/architecture/voice_proxy_design.md`（服务端内部设计），再找人。
