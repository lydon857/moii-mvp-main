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
    void startDialogue();   // 进入对话模式（唤醒后持续识别）
    void stopDialogue();    // 退出对话模式，回到唤醒词监听

signals:
    void keywordDetected();
    void asrTextReady(const QString &text);  // 对话模式下识别完一句话

private:
    void processAudio(const QByteArray &pcm);

    QString       m_modelDir;
    QString       m_wakeWord;
    QString       m_lastText;
    QAudioSource *m_source  = nullptr;
    QIODevice    *m_device  = nullptr;
    bool          m_running       = false;
    bool          m_dialogueMode  = false;
#ifdef SHERPA_ONNX_ENABLED
    const SherpaOnnxOnlineRecognizer *m_recognizer = nullptr;
    const SherpaOnnxOnlineStream     *m_stream     = nullptr;
#endif
};

#endif // KWSWORKER_H
