# 桌宠对话页语音接入指南

> **受众**：桌宠客户端开发（QT / Electron / Tauri），何建峰 issue #42
> **范围**：只讲"对话页里的麦克风按钮怎么接服务器语音"，不涉及桌宠窗口形态/动画/唤醒词
> **服务端**：langgraph-server v8 @ `http://<server>:8100`
> **作者**：邓晖  **2026-04-14**

---

## 一、交互契约（就一条主路径）

```
┌────────────────────────┐
│ 对话气泡 + 麦克风按钮 🎤 │
└──────────┬─────────────┘
           │ 用户点击（或按住）
           ▼
     ①【录音中】
       按钮高亮，显示波形或倒计时
       结束条件（任选）:
         - 用户再点一次
         - 按住模式松开
         - 静默 1.5s 自动停（VAD）
         - 最长 15s 硬截
           │
           ▼
     ②【识别中】
       按钮变 loading，禁用
       POST /v1/audio/transcribe
           │
     识别成功
           ▼
     ③【显示识别文本】
       填入输入框（可编辑）或直接上屏气泡
       用户确认 / 自动发送
           │
           ▼
     ④【思考中】
       POST /v1/chat-messages  (input_modality="voice")
           │
           ▼
     ⑤【显示 AI 回复气泡】
       同时：POST /v1/audio/synthesize
           │
           ▼
     ⑥【播放语音】
       回到空闲
```

**关键：** 桌宠默认**自动播语音**（`input_modality="voice"`，回复压短 ≤80 字），用户在气泡旁边有个"🔊"按钮重播，有个"🔇"按钮本轮静音。

---

## 二、三个 HTTP 端点（速查）

| 端点 | 方法 | Content-Type | 说明 |
|---|---|---|---|
| `/v1/audio/transcribe` | POST | `audio/wav` | body = 原始音频字节，返回 `{"text": "..."}` |
| `/v1/chat-messages` | POST | `application/json` | 业务对话，返回 `{"answer": "..."}` |
| `/v1/audio/synthesize` | POST | `application/json` | 返回 MP3 二进制流 |

**所有请求都带** `Authorization: Bearer <LANGGRAPH_API_TOKEN>`。
Token 由服务端下发，**不要硬编码进客户端二进制**。

---

## 三、录音规格

- **采样率**：16000 Hz（whisper/阿里云都最优）
- **声道**：单声道（mono）
- **位深**：16-bit PCM
- **封装**：WAV（带 44 字节 RIFF 头，Content-Type `audio/wav`）或裸 PCM（Content-Type `audio/pcm`）
- **时长**：1s ≤ 时长 ≤ 15s，短于 1s 服务端识别率差
- **体积上限**：4MB（服务端 `AUDIO_MAX_UPLOAD_BYTES`）

**QT 代码片段：**

```cpp
QAudioFormat fmt;
fmt.setSampleRate(16000);
fmt.setChannelCount(1);
fmt.setSampleFormat(QAudioFormat::Int16);

QAudioSource *src = new QAudioSource(fmt, this);
QIODevice *io = src->start();
// io->readAll() 拿到 PCM bytes，自己加 WAV 头
```

---

## 四、完整调用样例（Python，可改成 QT/C++）

```python
import requests, uuid

API = "http://localhost:8100"
TOKEN = load_token_from_server()  # 每次启动时拉，不要硬编码
HEAD = {"Authorization": f"Bearer {TOKEN}"}
CONV = f"pet_{device_id}_{uuid.uuid4().hex[:8]}"  # 整个会话一个 ID

# 录音 wav_bytes 由桌宠本地录制

# ① 识别
r = requests.post(f"{API}/v1/audio/transcribe",
    headers={**HEAD, "Content-Type": "audio/wav"},
    data=wav_bytes, timeout=20)
text = r.json().get("text", "").strip()
if not text:
    show_toast("没听清，再说一次")
    return

# ② 业务对话
r = requests.post(f"{API}/v1/chat-messages",
    headers={**HEAD, "Content-Type": "application/json"},
    json={
        "query": text,
        "inputs": {
            "paper_id": current_user_id,    # 桌宠绑定的用户 ID
            "site_id": current_site_id,      # 所属门店
            "input_modality": "voice",       # 告诉服务端这是语音场景
        },
        "conversation_id": CONV,
        "response_mode": "blocking",
        "user": current_user_id,
    }, timeout=15)
answer = r.json()["answer"]          # ≤80 字的短回复
show_bubble(answer)                   # 先上屏文字

# ③ TTS + 播放
r = requests.post(f"{API}/v1/audio/synthesize",
    headers={**HEAD, "Content-Type": "application/json"},
    json={"text": answer}, timeout=10)
play_mp3(r.content)
```

---

## 五、错误处理清单

| 情况 | HTTP | 桌宠表现 |
|---|---|---|
| 识别空 text | 200 | "没听清，再说一次" toast，麦克风图标抖动 |
| 识别超时 | 504 | "网络慢了，重试一下？"，提供重试按钮 |
| STT provider 未配置 | 501 | 降级：输入框允许手打字（阿里云凭证没到位时） |
| chat 5xx | 5xx | 重试 1 次（500ms 后），仍失败则气泡显示"系统开小差了，你去前台问一下吧" |
| TTS 失败 | * | **不阻断** — 气泡文字照常显示，仅不播声 |
| 音频太大 | 413 | "录太长了，最多 15 秒哦" |
| 网络断开 | - | 按钮置灰 + 顶部 banner"已离线" |

---

## 六、状态切换（按钮四态）

| 状态 | 图标 | 禁用 | 触发 |
|---|---|---|---|
| 空闲 | 🎤（灰色） | 否 | 页面就绪 |
| 录音中 | 🎤（红色脉动） | 否（再点即停） | 用户点击或按住 |
| 处理中 | ⏳ | 是 | 录音结束 → 等 chat 回复 |
| 播放中 | 🔊（蓝色动画） | 否（点击中断） | TTS 播放期间 |

---

## 七、两个容易踩的坑

1. **`conversation_id` 必须持久化跨轮**
   不要每次点麦克风都重新生成，否则对话记忆断档。建议：同一次打开对话页用一个 ID，退出面板清空。

2. **`paper_id` 必须传**
   这是用户画像/记忆系统的主键。如果桌宠还没绑定用户，传一个稳定的设备 ID（如 `device_<mac-hash>`），不要每次随机。

---

## 八、联系人

- 服务端：邓晖
- 本文档配套的"完整客户端指南"（含唤醒词、后台常驻）：`docs/api-design/voice_client_integration.md`
- 桌宠窗口/动画/生命周期等客户端实现：何建峰 issue #42 自行决定
