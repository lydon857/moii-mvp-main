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
    explicit KwsWorker(const QString &modelDir, const QString &wakeWord = QStringLiteral("小八"), QObject *parent = nullptr);
    ~KwsWorker();

public slots:
    void startListening();   // 开始监听唤醒词
    void stopListening();    // 停止监听（让出麦克风给 Vue）

signals:
    void keywordDetected();  // 检测到"小八"

private:
    void processAudio(const QByteArray &pcm);

    QString       m_modelDir;
    QString       m_wakeWord;
    QAudioSource *m_source  = nullptr;
    QIODevice    *m_device  = nullptr;
    bool          m_running = false;
#ifdef SHERPA_ONNX_ENABLED
    SherpaOnnxKeywordSpotter *m_spotter = nullptr;
    SherpaOnnxOnlineStream   *m_stream  = nullptr;
#endif
};

#endif // KWSWORKER_H
