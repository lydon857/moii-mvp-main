#include "wasapi_aec.h"

#ifdef Q_OS_WIN

#include <QDebug>
#include <QMetaObject>
#include <audioclient.h>
#include <mmdeviceapi.h>
#include <functiondiscoverykeys_devpkey.h>

// PKEY_Device_FriendlyName 需要 initguid，但我们只做日志用，直接声明
#include <initguid.h>
#include <devpkey.h>

// ── 常量 ─────────────────────────────────────────────────────
static constexpr UINT32 CAPTURE_POLL_MS    = 10;     // 采集轮询间隔 (ms)
static constexpr UINT32 TARGET_SAMPLE_RATE = 16000;  // 目标采样率

WasapiAecCapture::WasapiAecCapture(QObject *parent)
    : QObject(parent)
{
    m_stopEvent = CreateEventW(nullptr, TRUE, FALSE, nullptr);
}

WasapiAecCapture::~WasapiAecCapture()
{
    stop();
    if (m_stopEvent) {
        CloseHandle(m_stopEvent);
        m_stopEvent = nullptr;
    }
}

bool WasapiAecCapture::start()
{
    if (m_running.load()) return true;

    ResetEvent(m_stopEvent);
    m_thread = std::thread(&WasapiAecCapture::captureLoop, this);
    // captureLoop 内部设置 m_running，这里直接返回 true 表示线程已启动
    return true;
}

void WasapiAecCapture::stop()
{
    if (!m_running.load() && !m_thread.joinable()) return;

    SetEvent(m_stopEvent);
    if (m_thread.joinable())
        m_thread.join();
}

// ── 采集线程主体 ─────────────────────────────────────────────
void WasapiAecCapture::captureLoop()
{
    HRESULT hr = CoInitializeEx(nullptr, COINIT_MULTITHREADED);
    if (FAILED(hr)) {
        qWarning() << "[WASAPI-AEC] CoInitializeEx 失败:" << Qt::hex << hr;
        QMetaObject::invokeMethod(this, [this]() { emit captureError(); }, Qt::QueuedConnection);
        return;
    }

    IMMDeviceEnumerator *enumerator  = nullptr;
    IMMDevice           *device      = nullptr;
    IAudioClient        *audioClient = nullptr;
    IAudioCaptureClient *capClient   = nullptr;
    bool                 started     = false;

    // 1. 获取默认通信采集设备
    hr = CoCreateInstance(__uuidof(MMDeviceEnumerator), nullptr, CLSCTX_ALL,
                          __uuidof(IMMDeviceEnumerator), reinterpret_cast<void **>(&enumerator));
    if (FAILED(hr)) {
        qWarning() << "[WASAPI-AEC] 创建 MMDeviceEnumerator 失败:" << Qt::hex << hr;
        goto cleanup;
    }

    hr = enumerator->GetDefaultAudioEndpoint(eCapture, eCommunications, &device);
    if (FAILED(hr)) {
        qWarning() << "[WASAPI-AEC] 获取通信麦克风失败:" << Qt::hex << hr;
        goto cleanup;
    }

    // 打印设备名称（调试用）
    {
        IPropertyStore *props = nullptr;
        if (SUCCEEDED(device->OpenPropertyStore(STGM_READ, &props))) {
            PROPVARIANT varName;
            PropVariantInit(&varName);
            if (SUCCEEDED(props->GetValue(PKEY_Device_FriendlyName, &varName))) {
                qDebug() << "[WASAPI-AEC] 使用通信设备:" << QString::fromWCharArray(varName.pwszVal);
                PropVariantClear(&varName);
            }
            props->Release();
        }
    }

    // 2. 激活 IAudioClient
    hr = device->Activate(__uuidof(IAudioClient), CLSCTX_ALL, nullptr,
                          reinterpret_cast<void **>(&audioClient));
    if (FAILED(hr)) {
        qWarning() << "[WASAPI-AEC] Activate IAudioClient 失败:" << Qt::hex << hr;
        goto cleanup;
    }

    // 3. 设置 AudioCategory_Communications（启用系统 AEC + 降噪）
    {
        IAudioClient2 *ac2 = nullptr;
        hr = audioClient->QueryInterface(__uuidof(IAudioClient2), reinterpret_cast<void **>(&ac2));
        if (SUCCEEDED(hr) && ac2) {
            AudioClientProperties acp = {};
            acp.cbSize    = sizeof(AudioClientProperties);
            acp.bIsOffload = FALSE;
            acp.eCategory  = AudioCategory_Communications;
            hr = ac2->SetClientProperties(&acp);
            if (FAILED(hr)) {
                qWarning() << "[WASAPI-AEC] SetClientProperties 失败:" << Qt::hex << hr
                           << "（将继续，但 AEC 可能不生效）";
            } else {
                qDebug() << "[WASAPI-AEC] AudioCategory_Communications 已设置，系统 AEC 已启用";
            }
            ac2->Release();
        } else {
            qWarning() << "[WASAPI-AEC] 无法获取 IAudioClient2，AEC 可能不生效";
        }
    }

    // 4. 初始化音频流：16 kHz / mono / int16
    {
        WAVEFORMATEX fmt = {};
        fmt.wFormatTag      = WAVE_FORMAT_PCM;
        fmt.nChannels       = 1;
        fmt.nSamplesPerSec  = TARGET_SAMPLE_RATE;
        fmt.wBitsPerSample  = 16;
        fmt.nBlockAlign     = fmt.nChannels * fmt.wBitsPerSample / 8;
        fmt.nAvgBytesPerSec = fmt.nSamplesPerSec * fmt.nBlockAlign;

        // AUTOCONVERTPCM 让音频引擎自动将设备原生格式转为我们要的 16kHz/mono/int16
        hr = audioClient->Initialize(
            AUDCLNT_SHAREMODE_SHARED,
            AUDCLNT_STREAMFLAGS_AUTOCONVERTPCM | AUDCLNT_STREAMFLAGS_SRC_DEFAULT_QUALITY,
            200000,   // 20 ms buffer (100ns 为单位)
            0,        // 共享模式 periodicity = 0
            &fmt,
            nullptr); // session GUID

        if (FAILED(hr)) {
            qWarning() << "[WASAPI-AEC] Initialize 失败:" << Qt::hex << hr;
            goto cleanup;
        }
    }

    // 5. 获取采集客户端
    hr = audioClient->GetService(__uuidof(IAudioCaptureClient),
                                 reinterpret_cast<void **>(&capClient));
    if (FAILED(hr)) {
        qWarning() << "[WASAPI-AEC] GetService IAudioCaptureClient 失败:" << Qt::hex << hr;
        goto cleanup;
    }

    // 6. 开始采集
    hr = audioClient->Start();
    if (FAILED(hr)) {
        qWarning() << "[WASAPI-AEC] Start 失败:" << Qt::hex << hr;
        goto cleanup;
    }
    started = true;
    m_running.store(true);
    qDebug() << "[WASAPI-AEC] 采集已启动 (16kHz/mono/int16, 系统 AEC)";

    // 7. 采集循环
    while (WaitForSingleObject(m_stopEvent, CAPTURE_POLL_MS) == WAIT_TIMEOUT) {
        UINT32 packetLen = 0;
        hr = capClient->GetNextPacketSize(&packetLen);
        if (FAILED(hr)) {
            qWarning() << "[WASAPI-AEC] GetNextPacketSize 失败:" << Qt::hex << hr;
            break;
        }

        while (packetLen > 0) {
            BYTE   *data      = nullptr;
            UINT32  numFrames = 0;
            DWORD   flags     = 0;

            hr = capClient->GetBuffer(&data, &numFrames, &flags, nullptr, nullptr);
            if (FAILED(hr)) break;

            if (numFrames > 0) {
                if (flags & AUDCLNT_BUFFERFLAGS_SILENT) {
                    // 静音帧：生成全零数据，仍然传给 ASR（endpoint 需要静音帧来判断说完）
                    QByteArray silence(static_cast<int>(numFrames * 2), '\0');
                    QMetaObject::invokeMethod(this, [this, silence]() {
                        emit audioDataReady(silence);
                    }, Qt::QueuedConnection);
                } else {
                    QByteArray pcm(reinterpret_cast<const char *>(data),
                                   static_cast<int>(numFrames * 2));  // int16 = 2 bytes/frame
                    QMetaObject::invokeMethod(this, [this, pcm]() {
                        emit audioDataReady(pcm);
                    }, Qt::QueuedConnection);
                }
            }

            capClient->ReleaseBuffer(numFrames);

            hr = capClient->GetNextPacketSize(&packetLen);
            if (FAILED(hr)) break;
        }
    }

cleanup:
    if (started) audioClient->Stop();
    m_running.store(false);

    if (capClient)   capClient->Release();
    if (audioClient) audioClient->Release();
    if (device)      device->Release();
    if (enumerator)  enumerator->Release();

    CoUninitialize();

    if (!started) {
        qWarning() << "[WASAPI-AEC] 采集启动失败，将回退到 QAudioSource";
        QMetaObject::invokeMethod(this, [this]() { emit captureError(); }, Qt::QueuedConnection);
    } else {
        qDebug() << "[WASAPI-AEC] 采集已停止";
    }
}

#endif // Q_OS_WIN
