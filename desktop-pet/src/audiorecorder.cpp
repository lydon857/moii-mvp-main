#include "audiorecorder.h"

#include <QAudioDevice>
#include <QMediaDevices>
#include <QElapsedTimer>
#include <QtEndian>
#include <QCoreApplication>
#include <QDir>
#include <QFile>
#include <QDateTime>
#include <cmath>
#include <cstring>

// ─── 辅助：写小端 16/32 位整数到字节数组 ──────────────────────────────────
static void writeLE16(QByteArray &ba, quint16 v) {
    char buf[2];
    qToLittleEndian(v, buf);
    ba.append(buf, 2);
}
static void writeLE32(QByteArray &ba, quint32 v) {
    char buf[4];
    qToLittleEndian(v, buf);
    ba.append(buf, 4);
}

// ─────────────────────────────────────────────────────────────────────────────

AudioRecorder *AudioRecorder::instance()
{
    static AudioRecorder s_instance;
    return &s_instance;
}

AudioRecorder::AudioRecorder(QObject *parent)
    : QObject(parent)
{
    // 16 kHz / 单声道 / 16-bit PCM — 适合语音识别 API
    m_format.setSampleRate(16000);
    m_format.setChannelCount(1);
    m_format.setSampleFormat(QAudioFormat::Int16);

    connect(&m_levelTimer, &QTimer::timeout, this, &AudioRecorder::onLevelTimer);
}

AudioRecorder::~AudioRecorder()
{
    if (m_recording) {
        stop();
    }
    delete m_audioSource;
}

bool AudioRecorder::canRecord()
{
    const QAudioDevice inputDevice = QMediaDevices::defaultAudioInput();
    if (inputDevice.isNull()) return false;

    QAudioFormat fmt;
    fmt.setSampleRate(16000);
    fmt.setChannelCount(1);
    fmt.setSampleFormat(QAudioFormat::Int16);
    if (inputDevice.isFormatSupported(fmt)) return true;

    fmt.setSampleFormat(QAudioFormat::Float);
    return inputDevice.isFormatSupported(fmt);
}

void AudioRecorder::start()
{
    if (m_recording) return;

    // 获取默认输入设备
    QAudioDevice inputDevice = QMediaDevices::defaultAudioInput();
    if (inputDevice.isNull()) {
        emit errorOccurred(tr("未找到麦克风设备"));
        return;
    }

    // 检查格式是否受支持，若不支持则使用设备推荐的最近格式
    if (!inputDevice.isFormatSupported(m_format)) {
        // 尝试回退：保持采样率，改用 Float 格式
        m_format.setSampleFormat(QAudioFormat::Float);
        if (!inputDevice.isFormatSupported(m_format)) {
            emit errorOccurred(tr("麦克风不支持所需音频格式"));
            return;
        }
    }

    delete m_audioSource;
    m_audioSource = new QAudioSource(inputDevice, m_format, this);

    // 缓冲区设置：约 100ms，减少延迟
    const int bufferBytes = m_format.bytesForDuration(100 * 1000); // 100ms in µs
    m_audioSource->setBufferSize(bufferBytes);

    m_pcmBuffer.clear();
    m_levelChunk.clear();
    m_recording = true;

    m_audioDevice = m_audioSource->start();
    if (!m_audioDevice) {
        m_recording = false;
        emit errorOccurred(tr("无法启动录音，错误码：%1").arg(static_cast<int>(m_audioSource->error())));
        return;
    }

    connect(m_audioDevice, &QIODevice::readyRead,
            this, &AudioRecorder::onAudioDataReady);

    m_startTimeMs = QDateTime::currentMSecsSinceEpoch();
    m_levelTimer.start(m_levelIntervalMs);

    emit recordingStarted();
}

void AudioRecorder::stop()
{
    if (!m_recording) return;

    m_levelTimer.stop();
    m_recording = false;
    m_durationMs = QDateTime::currentMSecsSinceEpoch() - m_startTimeMs;

    if (m_audioDevice) {
        disconnect(m_audioDevice, &QIODevice::readyRead,
                   this, &AudioRecorder::onAudioDataReady);
    }

    if (m_audioSource) {
        m_audioSource->stop();
    }

    const QByteArray wav = wavData();
    m_lastFilePath = saveWavFile(wav);

    emit recordingFinished(wav, m_durationMs);
}

qint64 AudioRecorder::durationMs() const
{
    if (m_recording) {
        return QDateTime::currentMSecsSinceEpoch() - m_startTimeMs;
    }
    return m_durationMs;
}

void AudioRecorder::setLevelUpdateIntervalMs(int ms)
{
    m_levelIntervalMs = qMax(10, ms);
    if (m_levelTimer.isActive()) {
        m_levelTimer.setInterval(m_levelIntervalMs);
    }
}

void AudioRecorder::setAudioDir(const QString &dir)
{
    m_audioDir = dir;
}

// ─── 音频数据就绪 ─────────────────────────────────────────────────────────────

void AudioRecorder::onAudioDataReady()
{
    if (!m_audioDevice || !m_recording) return;

    const QByteArray chunk = m_audioDevice->readAll();
    if (chunk.isEmpty()) return;

    m_pcmBuffer.append(chunk);
    m_levelChunk.append(chunk);   // 累积，供下一个 levelTimer tick 计算
}

// ─── 定时计算音量 ─────────────────────────────────────────────────────────────

void AudioRecorder::onLevelTimer()
{
    if (m_levelChunk.isEmpty()) {
        emit audioLevelChanged(0.0f);
        return;
    }

    const float level = calcRmsLevel(m_levelChunk.constData(),
                                     m_levelChunk.size());
    m_levelChunk.clear();
    emit audioLevelChanged(level);
}

// ─── 保存 WAV 到 audio/ 目录 ──────────────────────────────────────────────────

QString AudioRecorder::saveWavFile(const QByteArray &wav) const
{
    // 优先使用自定义目录，否则默认用可执行文件同级的 audio/ 目录
    const QString dir = m_audioDir.isEmpty()
        ? QCoreApplication::applicationDirPath() + "/audio"
        : m_audioDir;

    QDir().mkpath(dir);  // 目录不存在时自动创建

    const QString fileName = QDateTime::currentDateTime()
                                 .toString("yyyyMMdd_HHmmss_zzz") + ".wav";
    const QString filePath = dir + "/" + fileName;

    QFile file(filePath);
    if (!file.open(QIODevice::WriteOnly)) {
        qWarning() << "AudioRecorder: 无法写入文件" << filePath;
        return {};
    }
    file.write(wav);
    return filePath;
}

// ─── 构建 WAV 文件头 ──────────────────────────────────────────────────────────

QByteArray AudioRecorder::wavData() const
{
    QByteArray wav;
    wav.reserve(44 + m_pcmBuffer.size());
    wav.append(buildWavHeader(m_pcmBuffer.size()));
    wav.append(m_pcmBuffer);
    return wav;
}

QByteArray AudioRecorder::buildWavHeader(int pcmSize) const
{
    const int sampleRate   = m_format.sampleRate();
    const int channels     = m_format.channelCount();
    // 统一按 16-bit 写头（Float 格式也转为 PCM16 字节数计算）
    const int bitsPerSample = 16;
    const int byteRate     = sampleRate * channels * bitsPerSample / 8;
    const int blockAlign   = channels * bitsPerSample / 8;

    QByteArray header;
    header.reserve(44);

    // RIFF chunk
    header.append("RIFF", 4);
    writeLE32(header, static_cast<quint32>(36 + pcmSize)); // ChunkSize
    header.append("WAVE", 4);

    // fmt sub-chunk
    header.append("fmt ", 4);
    writeLE32(header, 16);                              // Subchunk1Size
    writeLE16(header, 1);                               // AudioFormat = PCM
    writeLE16(header, static_cast<quint16>(channels));
    writeLE32(header, static_cast<quint32>(sampleRate));
    writeLE32(header, static_cast<quint32>(byteRate));
    writeLE16(header, static_cast<quint16>(blockAlign));
    writeLE16(header, static_cast<quint16>(bitsPerSample));

    // data sub-chunk
    header.append("data", 4);
    writeLE32(header, static_cast<quint32>(pcmSize));

    return header;
}

// ─── 计算 RMS 音量 (归一化到 0~1) ────────────────────────────────────────────

float AudioRecorder::calcRmsLevel(const char *data, int len) const
{
    if (len < 2) return 0.0f;

    double sum = 0.0;
    int samples = 0;

    if (m_format.sampleFormat() == QAudioFormat::Int16) {
        const qint16 *p = reinterpret_cast<const qint16 *>(data);
        const int n = len / 2;
        for (int i = 0; i < n; ++i) {
            const double v = p[i] / 32768.0;
            sum += v * v;
        }
        samples = n;
    } else {
        // Float 格式
        const float *p = reinterpret_cast<const float *>(data);
        const int n = len / 4;
        for (int i = 0; i < n; ++i) {
            sum += static_cast<double>(p[i]) * p[i];
        }
        samples = n;
    }

    if (samples == 0) return 0.0f;

    const float rms = static_cast<float>(std::sqrt(sum / samples));
    // 非线性映射，使低音量也可见
    return qMin(1.0f, rms * 4.0f);
}
