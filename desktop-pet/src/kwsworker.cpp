#include "kwsworker.h"

#ifndef SHERPA_ONNX_ENABLED
KwsWorker::KwsWorker(const QString &modelDir, const QString &wakeWord, QObject *parent)
    : QObject(parent), m_modelDir(modelDir), m_wakeWord(wakeWord) {}
KwsWorker::~KwsWorker() {}
void KwsWorker::startListening() { qDebug() << "[KWS] sherpa-onnx 未启用"; }
void KwsWorker::stopListening()  {}
void KwsWorker::processAudio(const QByteArray &) {}
void KwsWorker::recognizeAudio(const QByteArray &) {}
#else

#include <QDebug>
#include <QDir>
#include <QMessageBox>
#include <QTimer>
#include <QVector>

KwsWorker::KwsWorker(const QString &modelDir, const QString &wakeWord, QObject *parent)
    : QObject(parent), m_modelDir(modelDir), m_wakeWord(wakeWord)
{}

KwsWorker::~KwsWorker()
{
    stopListening();
    if (m_recognizer) {
        SherpaOnnxDestroyOnlineRecognizer(m_recognizer);
        m_recognizer = nullptr;
    }
}

void KwsWorker::startListening()
{
    if (m_running) return;

    // ── 初始化流式 ASR（首次调用才创建）─────────────────────────────
    if (!m_recognizer) {
        auto findOnnx = [&](const QString &prefix) -> QString {
            QDir dir(m_modelDir);
            QStringList int8s = dir.entryList({prefix + "*.int8.onnx"}, QDir::Files);
            if (!int8s.isEmpty()) return m_modelDir + "/" + int8s.first();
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
        auto tokS = (m_modelDir + "/tokens.txt").toStdString();

        // BPE 模型（如果存在则启用，解码后直接输出汉字）
        QString bpePath = m_modelDir + "/bpe.model";
        auto bpeS = bpePath.toStdString();
        bool hasBpe = QFile::exists(bpePath);

        SherpaOnnxOnlineRecognizerConfig cfg = {};
        cfg.model_config.transducer.encoder = encS.c_str();
        cfg.model_config.transducer.decoder = decS.c_str();
        cfg.model_config.transducer.joiner  = jouS.c_str();
        cfg.model_config.tokens             = tokS.c_str();
        if (hasBpe) {
            cfg.model_config.bpe_vocab     = bpeS.c_str();
            cfg.model_config.modeling_unit = "bpe";
        }
        cfg.model_config.num_threads        = 1;
        cfg.decoding_method                 = "greedy_search";
        cfg.enable_endpoint                 = 1;
        cfg.rule1_min_trailing_silence      = 2.4f;
        cfg.rule2_min_trailing_silence      = 1.2f;
        cfg.rule3_min_utterance_length      = 20.0f;

        m_recognizer = SherpaOnnxCreateOnlineRecognizer(&cfg);
        if (!m_recognizer) {
            QMessageBox::warning(nullptr, "KWS 初始化失败", "创建 ASR 识别器失败");
            return;
        }
        qDebug() << "[KWS] 流式 ASR 初始化成功，监听唤醒词：" << m_wakeWord;
    }

    // 每次开始监听都创建新的 stream
    if (m_stream) {
        SherpaOnnxDestroyOnlineStream(m_stream);
    }
    m_stream = SherpaOnnxCreateOnlineStream(m_recognizer);

    // ── 启动麦克风 ───────────────────────────────────────────────────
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
        QTimer::singleShot(5000, this, &KwsWorker::startListening);
        return;
    }

    connect(m_source, &QAudioSource::stateChanged, this, [this](QAudio::State state) {
        if (state == QAudio::StoppedState && m_running && m_source->error() != QAudio::NoError) {
            qWarning() << "[KWS] 麦克风中断，5s 后重试";
            stopListening();
            QTimer::singleShot(5000, this, &KwsWorker::startListening);
        }
    });

    connect(m_device, &QIODevice::readyRead, this, [this]() {
        if (!m_running) return;
        processAudio(m_device->readAll());
    });

    m_running = true;
    qDebug() << "[KWS] 开始监听";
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
    if (!m_recognizer || !m_stream || pcm.isEmpty()) return;

    const auto *samples = reinterpret_cast<const int16_t *>(pcm.constData());
    int count = pcm.size() / 2;

    QVector<float> floatSamples(count);
    for (int i = 0; i < count; ++i)
        floatSamples[i] = samples[i] / 32768.0f;

    SherpaOnnxOnlineStreamAcceptWaveform(m_stream, 16000, floatSamples.data(), count);

    while (SherpaOnnxIsOnlineStreamReady(m_recognizer, m_stream)) {
        SherpaOnnxDecodeOnlineStream(m_recognizer, m_stream);
    }

    const auto *result = SherpaOnnxGetOnlineStreamResult(m_recognizer, m_stream);
    if (result && result->text) {
        QString text = QString::fromUtf8(result->text).trimmed();

        // ── 唤醒词检测（用中间结果，保持实时性）───────────────
        if (!text.isEmpty() && text.contains(m_wakeWord)) {
            qDebug() << "[KWS] 检测到唤醒词：" << text;
            SherpaOnnxDestroyOnlineRecognizerResult(result);
            stopListening();
            emit keywordDetected();
            return;
        }

        // ── 中间结果去重：文本变化时才发 partialTextRecognized ──
        if (!text.isEmpty() && text != m_lastText) {
            m_lastText = text;
            qDebug() << "[KWS] 识别中：" << text;
            emit partialTextRecognized(text);
        }
    }
    if (result) SherpaOnnxDestroyOnlineRecognizerResult(result);

    // ── endpoint 触发 → 一句话说完，发最终结果给后台 ────────────
    if (SherpaOnnxOnlineStreamIsEndpoint(m_recognizer, m_stream)) {
        if (!m_lastText.isEmpty()) {
            qDebug() << "[KWS] 最终识别：" << m_lastText;
            emit textRecognized(m_lastText);
            m_lastText.clear();
        }
        SherpaOnnxOnlineStreamReset(m_recognizer, m_stream);
    }
}

void KwsWorker::recognizeAudio(const QByteArray &pcm)
{
    if (!m_recognizer || pcm.isEmpty()) {
        emit audioRecognized(QString());
        return;
    }

    qDebug() << "[KWS] 开始一次性识别，PCM 大小：" << pcm.size() << "bytes";

    // 创建临时 stream，不影响 KWS 的持续监听
    const SherpaOnnxOnlineStream *tmpStream = SherpaOnnxCreateOnlineStream(m_recognizer);
    if (!tmpStream) {
        emit audioRecognized(QString());
        return;
    }

    // PCM Int16 → float32
    const auto *samples = reinterpret_cast<const int16_t *>(pcm.constData());
    int count = pcm.size() / 2;

    QVector<float> floatSamples(count);
    for (int i = 0; i < count; ++i)
        floatSamples[i] = samples[i] / 32768.0f;

    // 喂入音频并解码
    SherpaOnnxOnlineStreamAcceptWaveform(tmpStream, 16000, floatSamples.data(), count);
    SherpaOnnxOnlineStreamInputFinished(tmpStream);

    while (SherpaOnnxIsOnlineStreamReady(m_recognizer, tmpStream)) {
        SherpaOnnxDecodeOnlineStream(m_recognizer, tmpStream);
    }

    const auto *result = SherpaOnnxGetOnlineStreamResult(m_recognizer, tmpStream);
    QString text;
    if (result && result->text) {
        text = QString::fromUtf8(result->text).trimmed();
    }
    if (result) SherpaOnnxDestroyOnlineRecognizerResult(result);
    SherpaOnnxDestroyOnlineStream(tmpStream);

    qDebug() << "[KWS] 一次性识别结果：" << text;
    emit audioRecognized(text);
}

#endif // SHERPA_ONNX_ENABLED
