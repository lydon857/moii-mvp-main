# AudioRecorder 使用文档

轻量录音工具类，封装 Qt6 `QAudioSource`，提供：
- 系统默认麦克风录音（PCM 16-bit / 16 kHz / 单声道）
- 实时音量回调（RMS，用于驱动波形动画）
- 录音结束后输出原始 PCM 数据 或 标准 WAV 字节

---

## 快速上手

`AudioRecorder` 是全局单例，无需 `new`，任何地方通过 `AudioRecorder::instance()` 拿到同一个实例。

```cpp
#include "audiorecorder.h"

// 在任意模块连接信号（只需连一次，推荐在初始化时）
connect(AudioRecorder::instance(), &AudioRecorder::recordingFinished,
        this, [](const QByteArray &wav, qint64 durationMs) {
    qDebug() << "录音完成，时长" << durationMs << "ms，大小" << wav.size() << "bytes";
    QFile f("output.wav");
    f.open(QIODevice::WriteOnly);
    f.write(wav);
});

// 在任意地方开始 / 停止
AudioRecorder::instance()->start();
QTimer::singleShot(3000, []{ AudioRecorder::instance()->stop(); });
```

---

## API 一览

### 录音控制

| 方法 | 说明 |
|------|------|
| `static instance()` | 获取全局单例指针 |
| `static canRecord()` | 检查是否具备录音条件（有麦克风 + 格式支持） |
| `start()` | 开始录音；重复调用无副作用 |
| `stop()` | 停止录音，触发 `recordingFinished` 信号 |
| `isRecording()` | 当前是否正在录音 |

### 数据获取（`stop()` 后调用）

| 方法 | 说明 |
|------|------|
| `pcmData()` | 原始 PCM 字节（Int16 小端，16kHz，单声道） |
| `wavData()` | 带 44 字节标准 WAV 文件头的完整字节 |
| `durationMs()` | 录音时长（毫秒），录音中也可查询 |

### 配置

| 方法 | 说明 |
|------|------|
| `setLevelUpdateIntervalMs(int ms)` | 设置音量回调间隔，默认 50ms，最小 10ms |
| `setAudioDir(const QString &dir)` | 自定义保存目录（默认：可执行文件同级的 `audio/`） |
| `lastFilePath()` | 返回最近一次录音的完整文件路径，未录音时为空 |

---

## 信号

```cpp
void recordingStarted();
// 麦克风成功打开，录音开始

void recordingFinished(const QByteArray &wavBytes, qint64 durationMs);
// 停止后触发，携带完整 WAV 数据和时长

void audioLevelChanged(float level);
// 每 50ms 触发一次，level 范围 0.0 ~ 1.0（RMS 非线性映射）

void errorOccurred(const QString &message);
// 找不到麦克风或格式不支持时触发
```

---

## 场景示例

### 1. 按住说话（Push-to-Talk）

```cpp
// 按下按钮 → 开始录音
connect(voiceBtn, &QPushButton::pressed, rec, &AudioRecorder::start);

// 松开按钮 → 停止，拿 WAV 上传
connect(voiceBtn, &QPushButton::released, rec, &AudioRecorder::stop);

connect(rec, &AudioRecorder::recordingFinished,
        this, [this](const QByteArray &wav, qint64) {
    uploadToASR(wav);   // 上传到语音识别 API
});
```

### 2. 实时音量驱动波形动画

```cpp
// 每 50ms 拿一次音量，驱动 UI 波形
connect(rec, &AudioRecorder::audioLevelChanged,
        waveformWidget, [waveformWidget](float level) {
    waveformWidget->setLevel(level);   // 0.0 ~ 1.0
    waveformWidget->update();
});

rec->setLevelUpdateIntervalMs(30);  // 加快刷新到 30ms
rec->start();
```

### 3. 上传时直接获取最新路径

```cpp
// 录音结束后，任何模块都可以直接拿路径
connect(AudioRecorder::instance(), &AudioRecorder::recordingFinished,
        this, [](const QByteArray &, qint64) {
    const QString path = AudioRecorder::instance()->lastFilePath();
    qDebug() << "已保存到:" << path;
    // 直接用路径上传
    uploadFile(path);
});
```

也可以在录音结束后的任意时刻主动查询：

```cpp
// 比如点击「发送」按钮时
void onSendClicked() {
    const QString path = AudioRecorder::instance()->lastFilePath();
    if (!path.isEmpty()) {
        uploadFile(path);
    }
}
```

### 4. 自定义保存目录

```cpp
// 改为项目 audio/ 目录（相对路径会以可执行文件为基准）
AudioRecorder::instance()->setAudioDir("/your/custom/path/audio");
AudioRecorder::instance()->start();
```

默认保存路径：`<可执行文件目录>/audio/record_20260408_143022_123.wav`

### 4. 前置检查能否录音

```cpp
// 静态方法，无需实例化，适合在初始化阶段或 UI 渲染前判断
if (!AudioRecorder::canRecord()) {
    voiceBtn->setEnabled(false);
    voiceBtn->setToolTip("未检测到麦克风或不支持录音格式");
    return;
}

AudioRecorder *rec = new AudioRecorder(this);
rec->start();
```

检查逻辑：
1. 是否存在默认输入设备
2. 设备是否支持 16kHz / Int16 格式（不支持则尝试 Float32 回退）

### 5. 错误处理

```cpp
connect(rec, &AudioRecorder::errorOccurred,
        this, [](const QString &msg) {
    QMessageBox::warning(nullptr, "录音失败", msg);
});
```

---

## 音频格式说明

| 参数 | 值 |
|------|----|
| 采样率 | 16000 Hz |
| 声道数 | 1（单声道） |
| 采样位深 | 16-bit PCM（Int16）|
| 字节序 | 小端 |
| WAV 头 | 标准 44 字节 RIFF/WAVE |

> 若设备不支持 Int16，会自动回退到 Float32 格式录音，WAV 头仍按 PCM16 写出。

---

## 注意事项

- `pcmData()` / `wavData()` 只在 `stop()` 调用后有效，录音过程中调用拿到的是不完整数据。
- `durationMs()` 录音中也可实时查询（用墙钟计算）。
- 每次调用 `start()` 都会清空上一次的缓冲，无需手动 reset。
- 需要在 `CMakeLists.txt` 中链接 `Qt6::Multimedia`。
