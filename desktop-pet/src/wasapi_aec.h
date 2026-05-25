#ifndef WASAPI_AEC_H
#define WASAPI_AEC_H

#include <QtGlobal>    // Q_OS_WIN 宏定义在此头文件中

#ifdef Q_OS_WIN

#include <QObject>
#include <QByteArray>
#include <atomic>
#include <thread>

#include <windows.h>
#include <mmdeviceapi.h>
#include <audioclient.h>

// ── WASAPI 通信模式音频采集 ────────────────────────────────────
// 使用 AudioCategory_Communications 让 Windows 音频引擎启用系统级 AEC、
// 降噪和自动增益，采集到的 PCM 已去除扬声器回声。
// 输出格式：16 kHz / mono / int16，与 QAudioSource 保持一致。
class WasapiAecCapture : public QObject
{
    Q_OBJECT
public:
    explicit WasapiAecCapture(QObject *parent = nullptr);
    ~WasapiAecCapture();

    bool start();   // 启动采集线程
    void stop();    // 停止采集线程（同步等待退出）
    bool isRunning() const { return m_running.load(); }

signals:
    void audioDataReady(const QByteArray &pcm);   // 16 kHz mono int16
    void captureError();                           // 初始化/采集失败

private:
    void captureLoop();

    std::thread       m_thread;
    HANDLE            m_stopEvent = nullptr;
    std::atomic<bool> m_running{false};
};

#endif // Q_OS_WIN
#endif // WASAPI_AEC_H
