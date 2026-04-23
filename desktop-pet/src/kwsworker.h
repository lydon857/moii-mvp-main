#ifndef KWSWORKER_H
#define KWSWORKER_H

#include <QObject>
#include <QAudioSource>
#include <QIODevice>

#ifdef SHERPA_ONNX_ENABLED
#include "sherpa-onnx/c-api/c-api.h"
#endif

class KwsWorker : public QObject
{
    Q_OBJECT
public:
    explicit KwsWorker(const QString &modelDir,
                       const QString &wakeWord = QStringLiteral("小八"),
                       QObject *parent = nullptr);
    ~KwsWorker();

public slots:
    void startListening();
    void stopListening();
    void recognizeAudio(const QByteArray &pcm);     // 一次性识别完整录音

signals:
    void keywordDetected();
    void textRecognized(const QString &text);        // KWS 最终结果（endpoint 触发）
    void partialTextRecognized(const QString &text); // KWS 中间结果（实时）
    void audioRecognized(const QString &text);       // 一次性识别结果

private:
    void processAudio(const QByteArray &pcm);

    QString       m_modelDir;
    QString       m_wakeWord;
    QString       m_lastText;   // 去重：上次识别文本
    QAudioSource *m_source  = nullptr;
    QIODevice    *m_device  = nullptr;
    bool          m_running = false;
#ifdef SHERPA_ONNX_ENABLED
    const SherpaOnnxOnlineRecognizer *m_recognizer = nullptr;
    const SherpaOnnxOnlineStream     *m_stream     = nullptr;
#endif
};

#endif // KWSWORKER_H
