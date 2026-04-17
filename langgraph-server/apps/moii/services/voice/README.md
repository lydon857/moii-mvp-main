# services/voice/ —— 语音 service 层（W5+ 待建）

> **目的**：HTTP 端点 (`/v1/audio/*`) 和 LiveKit Agent **共用一套** STT/TTS/Chat 业务逻辑。
>
> **状态**：占位目录。W3 当前逻辑在 `tools/audio.py`（仅同步、无流式、无 cancel）；W5+ 接 LiveKit 前必须迁移到这里并补流式 / 可打断能力。
>
> **硬规则**：见 [`docs/architecture/voice_proxy_design.md` §十一](../../../docs/architecture/voice_proxy_design.md)。

---

## 为什么要单独建这一层

LiveKit Agent 和 HTTP 端点都要做 STT/TTS。如果各自实现一遍：
- 换 provider 要改两处
- 短句缓存、压缩、埋点字段会漂移
- LiveKit 调 HTTP 会多一跳 +100~300ms 延迟

所以业务逻辑**只能有一份**，放 service 层，上面挂两种传输层壳子。

---

## 层次约定

```
传输层 (HTTP main.py  /  LiveKit Agent)
   ↓ 函数调用（绝不 HTTP 自调自）
services/voice/        ← 你在这里
   ↓
providers/  (tts_edge, stt_aliyun, ...)
```

**voice service 层职责**
- 流式 STT：`transcribe_stream(audio_iter, cancel_token) -> AsyncIterator[TranscriptChunk]`（partial / final）
- 一次性 STT：`transcribe(audio_bytes, content_type) -> str`（HTTP 单轮路径专用，内部可复用 stream 再聚合）
- 流式 TTS：`synthesize_stream(text, voice, rate, cancel_token) -> AsyncIterator[AudioChunk]`（可中途 abort）
- 一次性 TTS：`synthesize(text, voice, rate) -> TTSResult`（HTTP 单轮 + 短句缓存命中场景）
- 短句缓存：Redis `voice:tts:<prov>:<voice>:<rate>:<sha1-16>`，TTL 7天，≤120 字才缓存

**voice service 层不负责**
- 鉴权 / 限流 —— 传输层各自做（见硬规则 §十一 #7）
- 会话状态机 —— 由客户端 / LiveKit Agent 维护（硬规则 #6）
- 唤醒词检测 —— 端侧（硬规则 #3）
- 协议解析（multipart / WebRTC 帧）—— 传输层

---

## 迁移路径（V9 任务）

1. `services/voice/__init__.py` 暴露 `voice_stt_service` / `voice_tts_service` / `voice_chat_service` 三个单例
2. 把 `tools/audio.py::get_stt/get_tts/tts_cache_*` 搬进来，改名为方法，保留工厂语义
3. 扩展 `providers/base.py::STTProvider` 加 `transcribe_stream()` 抽象方法（HTTP 路径用一次性包装器降级）
4. 扩展 `providers/base.py::TTSProvider` 加 `synthesize_stream(cancel_token)` 抽象方法
5. `main.py::/v1/audio/*` 改为调 `services.voice.*`（HTTP 路径简单壳子：接收 bytes / 返回 bytes）
6. `tools/audio.py` 保留一段时间作兼容层，直接 re-export `services.voice.*`，避免大面积改动

详见 `docs/architecture/voice_proxy_design.md` §八 V9 子任务 和 §9.4 复用清单。

---

## 禁止事项

- ❌ LiveKit Agent 调 `requests.post("/v1/audio/...")`
- ❌ 在 LiveKit Agent / `main.py` 里直接 import `providers/*`（必须经过 service 层）
- ❌ 把"短句缓存"拷一份到 LiveKit Agent（LiveKit 场景虽然通常不命中缓存，但缓存逻辑也不能出现两份代码）
- ❌ 在 service 层里写 FastAPI 依赖（`Depends`, `Request` 等）—— 这层必须与传输层解耦
