#include "agentclient.h"
#include <QNetworkRequest>
#include <QJsonDocument>
#include <QJsonObject>
#include <QVariantMap>
#include <QDebug>

AgentClient::AgentClient(QObject *parent)
    : QObject(parent)
{
    m_nam = new QNetworkAccessManager(this);
    m_endpoint = "http://192.168.1.29/v1/chat-messages";
    m_apiKey = "app-nwLIMXyVyvSVWlzahUQHvSrk";
    m_user = "desktop-pet";
}

void AgentClient::setEndpoint(const QString &url) { m_endpoint = url; }
void AgentClient::setApiKey(const QString &key)   { m_apiKey = key; }
void AgentClient::setUser(const QString &user)     { m_user = user; }

void AgentClient::sendMessage(const QString &query)
{
    if (m_busy) {
        qWarning() << "[AgentClient] busy, ignoring:" << query;
        return;
    }
    if (m_apiKey.isEmpty()) {
        qWarning() << "[AgentClient] API key is empty!";
        emit errorOccurred("API Key not configured");
        return;
    }

    m_busy = true;
    m_accumulatedReply.clear();
    m_sseBuffer.clear();

    qDebug() << "[AgentClient] POST" << m_endpoint << "query:" << query;

    QUrl url(m_endpoint);
    QNetworkRequest req(url);
    req.setHeader(QNetworkRequest::ContentTypeHeader, "application/json");
    req.setRawHeader("Authorization", ("Bearer " + m_apiKey).toUtf8());
    req.setTransferTimeout(30000); // 30 秒超时

    QVariantMap bodyMap;
    bodyMap["inputs"]           = QVariantMap();
    bodyMap["query"]            = query;
    bodyMap["response_mode"]    = QStringLiteral("streaming");
    bodyMap["conversation_id"]  = m_conversationId; // 首次为 ""，后续为服务端返回的 id
    bodyMap["user"]             = m_user;

    QByteArray bodyData = QJsonDocument(QJsonObject::fromVariantMap(bodyMap))
                              .toJson(QJsonDocument::Compact);
    qDebug() << "[AgentClient] body:" << QString::fromUtf8(bodyData);

    m_reply = m_nam->post(req, bodyData);
    connect(m_reply, &QNetworkReply::readyRead, this, &AgentClient::onReadyRead);
    connect(m_reply, &QNetworkReply::finished,  this, &AgentClient::onFinished);
}

// ─── SSE 解析 ─────────────────────────────────────────────────────────────────
// Dify 流式格式：每行 "data: {...JSON...}"，事件之间用 \n\n 分隔
// message 事件的 answer 字段是增量 delta，不是累积文本

void AgentClient::onReadyRead()
{
    if (!m_reply) return;

    m_sseBuffer += m_reply->readAll();

    // 按行处理，遇到不完整行留在缓冲区等待下次
    while (true) {
        int newline = m_sseBuffer.indexOf('\n');
        if (newline < 0) break;

        QByteArray line = m_sseBuffer.left(newline).trimmed();
        m_sseBuffer = m_sseBuffer.mid(newline + 1);

        // 跳过空行和非 data: 行（SSE 注释、心跳等）
        if (!line.startsWith("data:")) continue;

        QByteArray jsonData = line.mid(5).trimmed();
        if (jsonData.isEmpty() || jsonData == "[DONE]") continue;

        QJsonParseError err;
        QJsonDocument doc = QJsonDocument::fromJson(jsonData, &err);
        if (err.error != QJsonParseError::NoError) {
            qWarning() << "AgentClient: JSON parse error:" << err.errorString();
            continue;
        }

        QJsonObject obj = doc.object();
        QString event = obj["event"].toString();

        // 保存 conversation_id（多轮对话用）
        QString cid = obj["conversation_id"].toString();
        if (!cid.isEmpty()) m_conversationId = cid;

        if (event == "message" || event == "agent_message") {
            // answer 是本次增量 delta，直接 emit
            QString delta = obj["answer"].toString();
            if (!delta.isEmpty()) {
                m_accumulatedReply += delta;
                emit tokenReceived(delta);
            }
        }
        else if (event == "message_end") {
            // 流结束，触发完整回复信号
            emit replyFinished(m_accumulatedReply);
        }
        else if (event == "error") {
            QString msg = obj["message"].toString();
            emit errorOccurred(msg.isEmpty() ? "Unknown agent error" : msg);
        }
    }
}

void AgentClient::onFinished()
{
    if (!m_reply) return;

    int httpCode = m_reply->attribute(QNetworkRequest::HttpStatusCodeAttribute).toInt();
    qDebug() << "[AgentClient] finished, HTTP" << httpCode
             << "error:" << m_reply->error()
             << m_reply->errorString();

    if (m_reply->error() != QNetworkReply::NoError) {
        QString errStr;
        switch (m_reply->error()) {
        case QNetworkReply::ConnectionRefusedError:
            errStr = QStringLiteral("连接被拒绝，请确认服务器是否启动");
            break;
        case QNetworkReply::HostNotFoundError:
            errStr = QStringLiteral("找不到服务器地址，请检查 IP 配置");
            break;
        case QNetworkReply::TimeoutError:
        case QNetworkReply::OperationCanceledError:
            errStr = QStringLiteral("连接超时，请检查网络或服务器状态");
            break;
        case QNetworkReply::AuthenticationRequiredError:
            errStr = QStringLiteral("认证失败，请检查 API Key");
            break;
        default:
            errStr = httpCode > 0
                ? QString("HTTP %1: %2").arg(httpCode).arg(m_reply->errorString())
                : m_reply->errorString();
            break;
        }
        emit errorOccurred(errStr);
    }

    // 如果服务端没有发送 message_end（异常断流），也补发 replyFinished
    if (!m_accumulatedReply.isEmpty()) {
        emit replyFinished(m_accumulatedReply);
        m_accumulatedReply.clear();
    }

    m_reply->deleteLater();
    m_reply = nullptr;
    m_busy = false;
}
