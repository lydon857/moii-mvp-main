#ifndef AUDIORECORDER_H
#define AUDIORECORDER_H

#include <QObject>
#include <QAudioFormat>
#include <QAudioSource>
#include <QBuffer>
#include <QByteArray>
#include <QTimer>
#include <QIODevice>

/**
 * AudioRecorder — 轻量录音工具类（单例）
 *
 * 功能：
 *   - 使用系统默认麦克风录音（PCM 16-bit, 16kHz, 单声道）
 *   - 实时音量级别回调（用于 VU 动画）
 *   - 录音结束后提供原始 PCM 数据 + 标准 WAV 文件字节
 *
 * 典型用法：
 *   AudioRecorder::instance()->start();
 *   connect(AudioRecorder::instance(), &AudioRecorder::recordingFinished, ...);
 *   AudioRecorder::instance()->stop();
 */
class AudioRecorder : public QObject
{
    Q_OBJECT
public:
    // 获取全局单例
    static AudioRecorder *instance();

    // 禁止拷贝
    AudioRecorder(const AudioRecorder &) = delete;
    AudioRecorder &operator=(const AudioRecorder &) = delete;

    // 检查是否可以录音（有麦克风且格式受支持）
    static bool canRecord();

    // 开始录音；如果已在录音则忽略
    void start();

    // 停止录音，触发 recordingFinished 信号
    void stop();

    bool isRecording() const { return m_recording; }

    // 最近一次录音的原始 PCM 数据（stop 后有效）
    QByteArray pcmData() const { return m_pcmBuffer; }

    // 最近一次录音封装为标准 WAV 字节（stop 后有效）
    QByteArray wavData() const;

    // 录音时长（毫秒），录音中或结束后均可查询
    qint64 durationMs() const;

    // 设置音量检测间隔（默认 50ms）
    void setLevelUpdateIntervalMs(int ms);

    // 最近一次保存的录音文件完整路径（stop 后有效，未录音时为空）
    QString lastFilePath() const { return m_lastFilePath; }

    // 自定义保存目录（默认：应用目录下的 audio/）
    void setAudioDir(const QString &dir);

signals:
    // 录音正式开始
    void recordingStarted();

    // 录音结束，携带完整 WAV 字节和时长
    void recordingFinished(const QByteArray &wavBytes, qint64 durationMs);

    // 实时音量（0.0 ~ 1.0），用于驱动波形动画
    void audioLevelChanged(float level);

    // 发生错误
    void errorOccurred(const QString &message);

private:
    explicit AudioRecorder(QObject *parent = nullptr);
    ~AudioRecorder();

private slots:
    void onAudioDataReady();
    void onLevelTimer();

private:
    QByteArray buildWavHeader(int pcmSize) const;
    float calcRmsLevel(const char *data, int len) const;
    QString saveWavFile(const QByteArray &wav) const;

    QAudioFormat   m_format;
    QAudioSource  *m_audioSource = nullptr;
    QIODevice     *m_audioDevice = nullptr;   // QAudioSource 返回的内部设备
    QByteArray     m_pcmBuffer;

    QTimer         m_levelTimer;
    int            m_levelIntervalMs = 50;

    bool           m_recording = false;
    qint64         m_startTimeMs = 0;
    qint64         m_durationMs  = 0;

    // 用于 RMS 计算的最新音频片段
    QByteArray     m_levelChunk;

    QString        m_audioDir;       // 录音保存目录
    QString        m_lastFilePath;   // 最近一次保存的文件路径
};

#endif // AUDIORECORDER_H
