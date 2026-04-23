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

signals:
    void keywordDetected();
    void textRecognized(const QString &text);

private:
    void processAudio(const QByteArray &pcm);

    QString       m_modelDir;
    QString       m_wakeWord;
    QAudioSource *m_source  = nullptr;
    QIODevice    *m_device  = nullptr;
    bool          m_running = false;
#ifdef SHERPA_ONNX_ENABLED
    const SherpaOnnxOnlineRecognizer *m_recognizer = nullptr;
    const SherpaOnnxOnlineStream     *m_stream     = nullptr;
#endif
};

#endif // KWSWORKER_H
