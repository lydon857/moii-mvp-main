#include "kwsworker.h"

#ifndef SHERPA_ONNX_ENABLED
// sherpa-onnx 未接入时，提供空实现，不影响编译
KwsWorker::KwsWorker(const QString &modelDir, QObject *parent) : QObject(parent), m_modelDir(modelDir) {}
KwsWorker::~KwsWorker() {}
void KwsWorker::startListening() { qDebug() << "[KWS] sherpa-onnx 未启用"; }
void KwsWorker::stopListening()  {}
void KwsWorker::processAudio(const QByteArray &) {}
#else

#include <QDebug>
#include <QDir>
#include <QFile>
#include <QMessageBox>
#include <QTimer>
#include <QVector>

KwsWorker::KwsWorker(const QString &modelDir, const QString &wakeWord, QObject *parent)
    : QObject(parent), m_modelDir(modelDir), m_wakeWord(wakeWord)
{}

KwsWorker::~KwsWorker()
{
    stopListening();
    if (m_spotter) {
        SherpaOnnxDestroyKeywordSpotter(m_spotter);
        m_spotter = nullptr;
    }
}

void KwsWorker::startListening()
{
    if (m_running) return;

    // ── 把唤醒词写入 keywords.txt，中文字符间加空格（sherpa-onnx 要求）──
    // "小八" → "小 八"，必须 UTF-8 无 BOM 编码，不能用 Text 模式（会加 \r）
    {
        QString spaced;
        for (const QChar &ch : m_wakeWord) {
            if (!spaced.isEmpty()) spaced += ' ';
            spaced += ch;
        }
        QFile kwsFile(m_modelDir + "/keywords.txt");
        if (kwsFile.open(QIODevice::WriteOnly)) {
            QTextStream ts(&kwsFile);
            ts.setEncoding(QStringConverter::Utf8);
            ts << spaced;
            ts.flush();
            kwsFile.close();
            qDebug() << "[KWS] keywords.txt 写入：" << spaced;
        } else {
            qWarning() << "[KWS] 无法写入 keywords.txt：" << kwsFile.errorString();
        }
    }

    // ── 初始化 sherpa-onnx keyword spotter（首次调用才创建）──────────
    if (!m_spotter) {
        // 扫描 kws/ 目录自动找 encoder / decoder / joiner，优先 int8 版本
        auto findOnnx = [&](const QString &prefix) -> QString {
            QDir dir(m_modelDir);
            // 优先 int8
            QStringList int8s = dir.entryList({prefix + "*.int8.onnx"}, QDir::Files);
            if (!int8s.isEmpty()) return m_modelDir + "/" + int8s.first();
            // 再找普通 float
            QStringList all = dir.entryList({prefix + "*.onnx"}, QDir::Files);
            if (!all.isEmpty()) return m_modelDir + "/" + all.first();
            return {};
        };

        QString enc = findOnnx("encoder");
        QString dec = findOnnx("decoder");
        QString jou = findOnnx("joiner");

        qDebug() << "[KWS] encoder:" << enc;
        qDebug() << "[KWS] decoder:" << dec;
        qDebug() << "[KWS] joiner :" << jou;

        if (enc.isEmpty() || dec.isEmpty() || jou.isEmpty()) {
            QMessageBox::warning(nullptr, "KWS 初始化失败",
                QString("kws/ 目录下找不到模型文件\n目录：%1").arg(m_modelDir));
            return;
        }

        auto encS = enc.toStdString();
        auto decS = dec.toStdString();
        auto jouS = jou.toStdString();
        auto tok  = (m_modelDir + "/tokens.txt").toStdString();
        auto kws  = (m_modelDir + "/keywords.txt").toStdString();

        SherpaOnnxKeywordSpotterConfig cfg = {};
        cfg.model_config.transducer.encoder  = encS.c_str();
        cfg.model_config.transducer.decoder  = decS.c_str();
        cfg.model_config.transducer.joiner   = jouS.c_str();
        cfg.model_config.tokens              = tok.c_str();
        cfg.keywords_file                    = kws.c_str();
        cfg.model_config.num_threads         = 1;
        cfg.max_active_paths                 = 4;
        cfg.keywords_threshold               = 0.25f;
        cfg.keywords_score                   = 1.5f;

        m_spotter = SherpaOnnxCreateKeywordSpotter(&cfg);
        if (!m_spotter) {
            qWarning() << "[KWS] 创建 keyword spotter 失败，检查模型路径:" << m_modelDir;
            return;
        }
        qDebug() << "[KWS] keyword spotter 初始化成功";
    }

    // 每次监听前创建新的 stream
    if (m_stream) {
        SherpaOnnxDestroyOnlineStream(m_stream);
    }
    m_stream = SherpaOnnxCreateKeywordStream(m_spotter);

    // ── 启动麦克风（16kHz / 单声道 / Int16）───────────────────────────
    QAudioFormat fmt;
    fmt.setSampleRate(16000);
    fmt.setChannelCount(1);
    fmt.setSampleFormat(QAudioFormat::Int16);

    m_source = new QAudioSource(fmt, this);
    m_device = m_source->start();

    if (!m_device || m_source->error() != QAudio::NoError) {
        qWarning() << "[KWS] 麦克风启动失败，5s 后重试";
        m_source->deleteLater();
        m_source = nullptr;
        m_device = nullptr;
        // 5 秒后自动重试（应对独占模式冲突或设备切换）
        QTimer::singleShot(5000, this, &KwsWorker::startListening);
        return;
    }

    // 监听麦克风状态变化，设备断开时自动重试
    connect(m_source, &QAudioSource::stateChanged, this, [this](QAudio::State state) {
        if (state == QAudio::StoppedState && m_running && m_source->error() != QAudio::NoError) {
            qWarning() << "[KWS] 麦克风中断，5s 后重试，error=" << m_source->error();
            stopListening();
            QTimer::singleShot(5000, this, &KwsWorker::startListening);
        }
    });

    connect(m_device, &QIODevice::readyRead, this, [this]() {
        if (!m_running) return;
        processAudio(m_device->readAll());
    });

    m_running = true;
    qDebug() << "[KWS] 开始监听唤醒词";
}

void KwsWorker::stopListening()
{
    if (!m_running) return;
    m_running = false;

    if (m_source) {
        m_source->stop();
        delete m_source;
        m_source = nullptr;
        m_device = nullptr;
    }

    qDebug() << "[KWS] 停止监听，麦克风已释放";
}

void KwsWorker::processAudio(const QByteArray &pcm)
{
    if (!m_spotter || !m_stream || pcm.isEmpty()) return;

    const auto *samples = reinterpret_cast<const int16_t *>(pcm.constData());
    int count = pcm.size() / 2;

    // sherpa-onnx 只接受 float，int16 转换后传入
    QVector<float> floatSamples(count);
    for (int i = 0; i < count; ++i)
        floatSamples[i] = samples[i] / 32768.0f;

    SherpaOnnxOnlineStreamAcceptWaveform(m_stream, 16000, floatSamples.data(), count);
    SherpaOnnxDecodeKeywordStream(m_spotter, m_stream);

    const auto *result = SherpaOnnxGetKeywordResult(m_spotter, m_stream);
    bool hit = result && result->keyword && strlen(result->keyword) > 0;
    SherpaOnnxDestroyKeywordResult(result);

    if (hit) {
        qDebug() << "[KWS] 检测到唤醒词：小八";
        stopListening();   // 立即释放麦克风
        emit keywordDetected();
    }
}

#endif // SHERPA_ONNX_ENABLED
