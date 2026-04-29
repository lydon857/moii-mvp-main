#include "kwsworker.h"

#ifndef SHERPA_ONNX_ENABLED
KwsWorker::KwsWorker(const QString &modelDir, const QString &wakeWord, QObject *parent)
    : QObject(parent), m_modelDir(modelDir), m_wakeWord(wakeWord) {}
KwsWorker::~KwsWorker() {}
void KwsWorker::startListening() { qDebug() << "[KWS] sherpa-onnx 未启用"; }
void KwsWorker::stopListening()  {}
void KwsWorker::startDialogue(bool)  {}
void KwsWorker::stopDialogue()   {}
void KwsWorker::processAudio(const QByteArray &) {}
bool KwsWorker::matchWakeWord(const QString &) const { return false; }
#else

// ── ASR 配置参数（修改这里即可）──────────────────────────
constexpr float KWS_RULE1_TRAILING_SILENCE = 2.4f;   // 说完一句后静默多少秒触发 endpoint
constexpr float KWS_RULE2_TRAILING_SILENCE = 1.2f;   // 已有较长文本时，静默多少秒触发
constexpr float KWS_RULE3_MIN_UTTERANCE    = 20.0f;  // 连续说话超过多少秒强制触发
constexpr int   DIALOGUE_TIMEOUT_MS        = 6000;    // 唤醒后无语音超时（ms）

// ── 唤醒词模糊匹配变体（同音字 / ASR 常见错误输出）──────────
static const QStringList WAKE_VARIANTS = {
    QStringLiteral("小墨"), QStringLiteral("小莫"), QStringLiteral("小摩"),
    QStringLiteral("小磨"), QStringLiteral("小陌"), QStringLiteral("小末"),
    QStringLiteral("小默"), QStringLiteral("小沫"),
    QStringLiteral("肖墨"), QStringLiteral("肖莫"),
    QStringLiteral("晓墨"), QStringLiteral("晓莫"),
    QStringLiteral("笑墨"), QStringLiteral("笑莫"),
};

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
        cfg.rule1_min_trailing_silence      = KWS_RULE1_TRAILING_SILENCE;
        cfg.rule2_min_trailing_silence      = KWS_RULE2_TRAILING_SILENCE;
        cfg.rule3_min_utterance_length      = KWS_RULE3_MIN_UTTERANCE;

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

void KwsWorker::startDialogue(bool withTimeout)
{
    if (!m_running) return;
    m_dialogueMode = true;
    m_lastText.clear();
    // 重置 stream，清掉唤醒词残余
    if (m_recognizer && m_stream)
        SherpaOnnxOnlineStreamReset(m_recognizer, m_stream);

    // 启动超时计时器：如果 DIALOGUE_TIMEOUT_MS 内没有语音，自动退出
    if (!m_dialogueTimer) {
        m_dialogueTimer = new QTimer(this);
        m_dialogueTimer->setSingleShot(true);
        connect(m_dialogueTimer, &QTimer::timeout, this, [this]() {
            if (m_dialogueMode) {
                qDebug() << "[KWS] 对话超时，无语音输入，自动关闭";
                m_dialogueMode = false;
                m_lastText.clear();
                if (m_recognizer && m_stream)
                    SherpaOnnxOnlineStreamReset(m_recognizer, m_stream);
                emit dialogueTimeout();
            }
        });
    }
    if (withTimeout) {
        m_dialogueTimer->start(DIALOGUE_TIMEOUT_MS);
        qDebug() << "[KWS] 进入对话模式，" << DIALOGUE_TIMEOUT_MS << "ms 超时";
    } else {
        m_dialogueTimer->stop();
        qDebug() << "[KWS] 进入对话模式，无超时（手动打开）";
    }
}

void KwsWorker::stopDialogue()
{
    m_dialogueMode = false;
    m_lastText.clear();
    if (m_dialogueTimer) m_dialogueTimer->stop();
    if (m_recognizer && m_stream)
        SherpaOnnxOnlineStreamReset(m_recognizer, m_stream);
    qDebug() << "[KWS] 退出对话模式，回到唤醒词监听";
}

bool KwsWorker::matchWakeWord(const QString &text) const
{
    // 去掉所有空格再匹配（ASR 可能输出 "小 墨"）
    QString normalized = text;
    normalized.remove(' ');
    for (const QString &variant : WAKE_VARIANTS) {
        if (normalized.contains(variant))
            return true;
    }
    return false;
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

        if (m_dialogueMode) {
            // ── 对话模式：endpoint 触发时把整句发给 web ──
            if (!text.isEmpty() && text != m_lastText) {
                m_lastText = text;
                // 有语音输入，取消超时计时器
                if (m_dialogueTimer) m_dialogueTimer->stop();
                qDebug() << "[KWS][对话] 识别中：" << text;
            }
        } else {
            // ── 唤醒词模式（模糊匹配）──
            if (!text.isEmpty() && matchWakeWord(text)) {
                qDebug() << "[KWS] 检测到唤醒词：" << text;
                SherpaOnnxDestroyOnlineRecognizerResult(result);
                emit keywordDetected();
                // 立即切换到对话模式
                startDialogue();
                return;
            }
            if (text.isEmpty()) {
                m_lastText.clear();
            } else if (text != m_lastText) {
                m_lastText = text;
                qDebug() << "[KWS] 识别：" << text;
            }
        }
    }
    if (result) SherpaOnnxDestroyOnlineRecognizerResult(result);

    // endpoint 触发
    if (SherpaOnnxOnlineStreamIsEndpoint(m_recognizer, m_stream)) {
        if (m_dialogueMode && !m_lastText.isEmpty()) {
            qDebug() << "[KWS][对话] 一句话结束：" << m_lastText;
            emit asrTextReady(m_lastText);
        }
        m_lastText.clear();
        SherpaOnnxOnlineStreamReset(m_recognizer, m_stream);
    }
}

#endif // SHERPA_ONNX_ENABLED
