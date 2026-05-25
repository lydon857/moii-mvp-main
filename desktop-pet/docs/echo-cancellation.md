# TTS 回声循环问题与解决方案

## 问题描述

用户输入文本或语音后，后端返回文本回复 + TTS 音频。TTS 从扬声器播放时，麦克风拾取扬声器声音，KWS ASR 将其识别为文本，再次当作用户输入发送给后端，形成无限循环。

```
用户说话/打字 → 后端回复 agent_text + agent_audio
                        ↓
              TTS 从扬声器播放
                        ↓
              麦克风拾取扬声器声音
                        ↓
              KWS ASR 识别为文本 → asrTextReady 信号
                        ↓
              Vue 收到 asrText 事件 → sendQuery() → 后端又回复 → 循环
```

## 当前方案（已实现）：TTS 播放期间暂停麦克风

### 原理

TTS 播放时通知 Qt 关闭麦克风，播完后自动恢复。用户可通过点击麦克风按钮打断 TTS 并恢复语音监听。

### 时序

```
麦克风:  [开] ──────── [关] ──────────────── [开] ────────
TTS:                   [>>> 播放中 >>>>>>>>]
用户说话:                                     [可以说了]
                       ↑                     ↑
                   pauseKws()            resumeKws()
```

### 涉及文件与改动

#### 1. `chatmoii/src/components/MoiiChatView.vue`

**pauseKws / resumeKws**（原来 voiceMode=1 时跳过暂停，现在统一暂停）：

```javascript
function pauseKws() {
  // TTS 播放期间暂停 KWS，防止扬声器回声被麦克风拾取产生循环
  sendDataToQt({ type: 4, data: { pause: true } })
}

function resumeKws() {
  if (!isRecording.value || voiceMode.value === 1) {
    sendDataToQt({ type: 4, data: { pause: false } })
  }
}
```

**agentAudio 事件处理**（TTS 播完自动恢复 KWS）：

```javascript
voiceWs.on('agentAudio', (blobUrl) => {
  // ...
  pauseKws()  // 暂停 KWS 防回声，TTS 播完后 resumeKws 自动恢复
  const a = new Audio(blobUrl)
  a.onended = () => {
    currentAudioEl = null
    resumeKws()          // TTS 播完，恢复麦克风
    scheduleAutoClose()
  }
  // ...
})
```

**toggleMic**（点击麦克风按钮可打断 TTS）：

```javascript
function toggleMic() {
  // TTS 正在播放时，点击麦克风 → 打断 TTS + 恢复 KWS 监听
  if (currentAudioEl) {
    stopAllAudio()   // 停止 TTS + resumeKws()
    if (voiceMode.value === 1) {
      isRecording.value = true
      return
    }
  }
  // ... 原有逻辑
}
```

#### 2. `desktop-pet/src/petwidget.cpp`（未改动，已有支持）

Qt 端 `kwsPauseRequested` 信号处理：
- `pause=true` → `stopListening()`：关闭麦克风，`m_dialogueMode` 保持不变
- `pause=false` → `startListening()`：重新打开麦克风，`m_dialogueMode` 仍为 true，ASR 继续在对话模式工作

#### 3. `desktop-pet/src/kwsworker.cpp`（未改动）

- `stopListening()`：只关闭 `QAudioSource`，不影响 `m_dialogueMode`
- `startListening()`：重建 `QAudioSource` + 新建 ASR stream，`m_dialogueMode` 保持原值

### 局限性

- TTS 播放期间用户无法用语音打断，必须点麦克风按钮或打字
- 没有真正的声学回声消除（AEC），靠"播放时关麦"回避问题

---

## 终极方案（待实现）：Qt 原生 AEC

### 目标

TTS 播放期间麦克风保持开启，用户可以随时语音打断。系统级 AEC 自动过滤掉扬声器回声，只保留用户真实语音。

### 架构对比

```
当前：
  QAudioSource (原始 PCM，含回声) → KwsWorker → sherpa-onnx ASR
                                                  ↑ 扬声器回声也被识别

目标：
  平台 AEC 音频采集 (PCM，已去除回声) → KwsWorker → sherpa-onnx ASR
                                                      ↑ 只有用户真实语音
```

### 平台实现方案

#### macOS：AudioUnit VoiceProcessingIO

使用 `kAudioUnitSubType_VoiceProcessingIO`，系统自带 AEC + 降噪。

```
关键步骤：
1. 创建 AudioComponentDescription:
   - componentType = kAudioUnitType_Output
   - componentSubType = kAudioUnitSubType_VoiceProcessingIO
2. 设置输入回调 (kAudioUnitScope_Input)，采集格式为 16kHz mono Int16
3. 在回调中将 PCM 数据传给 KwsWorker::processAudio()
4. 启动 AudioUnit，替代现有 QAudioSource
```

#### Windows：WASAPI 通信模式

使用 `IAudioClient` 的通信模式，系统自带 AEC。

```
关键步骤：
1. 使用 MMDeviceEnumerator 获取通信设备 (eCommunications)
2. IAudioClient::Initialize() 时传入 AUDCLNT_STREAMFLAGS_AUTOCONVERTPCM
3. 或使用 Windows.Media.Effects.AudioEffectType.AcousticEchoCancellation
4. 采集线程中将 PCM 传给 KwsWorker::processAudio()
```

### 改动范围

| 文件 | 改动 |
|------|------|
| `kwsworker.h/cpp` | 新增 `initAecCapture()` / `stopAecCapture()`，替代 `QAudioSource` |
| `kwsworker.cpp` | `startListening()` 中用平台 AEC API 替代 `new QAudioSource(...)` |
| `CMakeLists.txt` | macOS 链接 `AudioToolbox.framework`，Windows 链接 `Ole32.lib` |
| `MoiiChatView.vue` | `pauseKws()` 恢复 voiceMode=1 时不暂停的逻辑（AEC 已处理回声） |
| `petwidget.cpp` | `kwsPauseRequested` 中 voiceMode=1 不再 stop/start，改为设置静音标记（可选） |

### 实现步骤

1. **先做 macOS**（开发环境在 mac）
   - 在 `kwsworker.cpp` 中用 `#ifdef Q_OS_MAC` 包裹 AudioUnit 代码
   - 创建 VoiceProcessingIO AudioUnit，设置 16kHz mono Int16 格式
   - 输入回调中调用 `processAudio(pcmData)`
   - `startListening()` 启动 AudioUnit，`stopListening()` 停止
   - 验证：TTS 播放时说话，确认 ASR 只识别用户语音

2. **再做 Windows**
   - `#ifdef Q_OS_WIN` 包裹 WASAPI 通信模式代码
   - 验证同上

3. **Vue 端恢复**
   - `pauseKws()` 中 voiceMode=1 时不再暂停 KWS
   - 用户可在 TTS 播放时直接语音打断

### 回退兜底

如果 AEC 在某些设备上效果不好（外放音量大、无独立麦克风等），保留 config.json 配置项：

```json
{
  "aecEnabled": true
}
```

`aecEnabled=false` 时回退到"播放时关麦"方案。

---

## 两种 voiceMode 的 AEC 路径分析

项目有两条完全独立的音频采集路径，AEC 方案各不相同：

### 架构总览

```
voiceMode=1（本地模型）:
  Qt QAudioSource (麦克风) → KwsWorker → sherpa-onnx ASR → asrTextReady 信号 → Vue
  音频采集在 Qt/C++ 层，浏览器不参与录音

voiceMode=2（讯飞）:
  JS getUserMedia (麦克风) → AudioContext/ScriptProcessor → PCM → 讯飞 WebSocket
  音频采集在 Qt WebEngine（Chromium）的 JS 层，Qt/C++ 不参与录音
```

### 各路径 AEC 现状与方案

| | voiceMode=1 本地模型 | voiceMode=2 讯飞 |
|--|---------------------|------------------|
| **录音位置** | Qt `QAudioSource`（C++ 原生） | JS `getUserMedia`（Qt WebEngine 内） |
| **TTS 播放位置** | JS `new Audio(blobUrl)`（WebEngine 内） | 同左 |
| **回声路径** | 扬声器 → 麦克风 → QAudioSource → ASR | 扬声器 → 麦克风 → getUserMedia → 讯飞 |
| **AEC 方案** | Qt 层平台原生 AEC | 浏览器 `echoCancellation: true` |
| **当前状态** | 待实现 | 代码已写，但 Qt WebEngine 下可能不生效 |

### voiceMode=1：Qt 原生 AEC（待实现）

见上方"终极方案"章节。用平台 API 替代 `QAudioSource`：
- macOS: `kAudioUnitSubType_VoiceProcessingIO`
- Windows: WASAPI 通信模式

**确定可行**，改动在 `kwsworker.cpp`。

### voiceMode=2：JS 层 AEC（需验证）

#### 现状

`useXunfeiAsr.js` 第 106-113 行已配置浏览器 AEC：

```javascript
mediaStream = await navigator.mediaDevices.getUserMedia({
  audio: {
    echoCancellation: true,     // 浏览器原生回声消除
    noiseSuppression: true,     // 降噪
    autoGainControl: true,      // 自动增益
  }
})
```

#### 风险：Qt WebEngine 的 AEC 可能不生效

`echoCancellation: true` 依赖 Chromium 的 WebRTC AudioProcessing 模块。
Qt WebEngine 基于 Chromium，但：
- Qt 编译 WebEngine 时可能未启用 WebRTC 音频处理模块
- 即使启用了，AEC 需要知道"参考信号"（扬声器输出），Qt WebEngine 内部音频管线可能没有正确连接

**普通 Chrome 浏览器**里 `echoCancellation: true` 基本可靠；
**Qt WebEngine** 里是否生效需要实测。

#### 验证方法

1. 打开聊天窗口，切换到讯飞模式（voiceMode=2）
2. 点击麦克风开始录音
3. 同时播放一段 TTS 音频（或任意音频）
4. 观察讯飞返回的 ASR 结果：
   - **没有识别出 TTS 内容** → AEC 生效，讯飞模式无需额外处理
   - **识别出了 TTS 内容** → AEC 未生效，讯飞模式继续使用"播放时关麦"方案

#### 如果 Qt WebEngine AEC 不生效的备选方案

**方案 A：继续使用"播放时关麦"（当前已实现，零成本）**

讯飞模式下 TTS 播放时 `pauseKws()` 已经会暂停 KWS 唤醒词监听，
讯飞录音本身是用户手动点击麦克风触发的，TTS 播放时不会自动录音，
所以讯飞模式的回声问题实际上比 voiceMode=1 轻很多——
只在用户手动点麦克风且 TTS 同时播放的极端情况下才会出现。

**方案 B：录音前先停 TTS**

在 `toggleMic()` 开始录音前，如果 TTS 正在播放则先 `stopAllAudio()`：

```javascript
// toggleMic() 中，开始录音之前
if (currentAudioEl) {
  stopAllAudio()  // 先停 TTS，再开麦克风
}
```

这样讯飞录音时不会有 TTS 声音从扬声器出来，从源头消除回声。

**方案 C：将讯飞录音也移到 Qt 层**

把 `getUserMedia` 录音替换为 Qt `QAudioSource` 采集，PCM 数据通过 bridge 传给 JS 再发讯飞 WebSocket。
这样讯飞录音也能共享 Qt 层的平台 AEC。
但改动较大，且跨 bridge 传大量 PCM 有性能开销，优先级低。

### 总结与建议

```
                    当前（播放时关麦）     AEC 升级路径
                    ──────────────      ─────────────
voiceMode=1 本地    已实现，可用          Qt 原生 AEC（确定可行）
voiceMode=2 讯飞    已实现，可用          先验证 WebEngine AEC 是否生效
                                        → 生效则无需改动
                                        → 不生效则用方案 B（录音前停 TTS）
```

建议优先级：
1. 先上线当前"播放时关麦"方案（两种模式都安全）
2. 实现 voiceMode=1 的 Qt 原生 AEC（macOS 先行）
3. 验证 voiceMode=2 的 WebEngine AEC 是否生效，按结果决定是否需要额外处理
