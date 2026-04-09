#include "agentclient.h"
#include <QNetworkRequest>
#include <QJsonDocument>
#include <QJsonObject>
#include <QJsonArray>
#include <QDebug>

AgentClient::AgentClient(QObject *parent)
    : QObject(parent)
{
    m_nam = new QNetworkAccessManager(this);

    // Default config — override with setEndpoint/setApiKey
    m_endpoint = "http://192.168.1.29/v1";
    m_apiKey = "app-nwLIMXyVyvSVWlzahUQHvSrk";
    m_user = "desktop-pet";
}

void AgentClient::setEndpoint(const QString &url) { m_endpoint = url; }
void AgentClient::setApiKey(const QString &key)   { m_apiKey = key; }
void AgentClient::setUser(const QString &user)     { m_user = user; }

void AgentClient::sendMessage(const QString &query)
{
    if (m_busy) {
        qWarning() << "AgentClient: already busy, ignoring request";
        return;
    }

    if (m_apiKey.isEmpty()) {
        emit errorOccurred("API Key not configured");
        return;
    }

    m_busy = true;
    m_accumulatedReply.clear();
    m_sseBuffer.clear();

    // Build request
    QUrl url(m_endpoint);
    QNetworkRequest req(url);
    req.setHeader(QNetworkRequest::ContentTypeHeader, "application/json");
    req.setRawHeader("Authorization", ("Bearer " + m_apiKey).toUtf8());

    // Build body via QVariantMap to avoid QJsonObject default construction (Qt 6.10+)
    QVariantMap bodyMap;
    bodyMap["inputs"] = QVariantMap{};
    bodyMap["query"] = query;
    bodyMap["response_mode"] = "streaming";
    bodyMap["user"] = m_user;
    if (!m_conversationId.isEmpty()) {
        bodyMap["conversation_id"] = m_conversationId;
    }

    QJsonObject body = QJsonObject::fromVariantMap(bodyMap);
    QByteArray data = QJsonDocument(body).toJson(QJsonDocument::Compact);

    m_reply = m_nam->post(req, data);
    connect(m_reply, &QNetworkReply::readyRead, this, &AgentClient::onReadyRead);
    connect(m_reply, &QNetworkReply::finished, this, &AgentClient::onFinished);
}

void AgentClient::onReadyRead()
{
    if (!m_reply) return;

    m_sseBuffer += m_reply->readAll();

    // Parse SSE: each event is "data: {...}\n\n"
    while (true) {
        int idx = m_sseBuffer.indexOf("\n\n");
        if (idx < 0) {
            // Also try single \n for some servers
            idx = m_sseBuffer.indexOf("\n");
            if (idx < 0) break;
            // Check if next char is also \n or if this line starts with "data:"
            QByteArray line = m_sseBuffer.left(idx).trimmed();
            if (!line.startsWith("data:")) {
                m_sseBuffer = m_sseBuffer.mid(idx + 1);
                continue;
            }
            // Single line event
            m_sseBuffer = m_sseBuffer.mid(idx + 1);

            // Parse "data: {...}"
            QByteArray jsonData = line.mid(5).trimmed(); // skip "data:"
            if (jsonData.isEmpty() || jsonData == "[DONE]") continue;

            QJsonParseError err;
            QJsonDocument doc = QJsonDocument::fromJson(jsonData, &err);
            if (err.error != QJsonParseError::NoError) continue;

            QJsonObject obj = doc.object();
            QString event = obj["event"].toString();

            if (event == "message" || event == "agent_message") {
                QString answer = obj["answer"].toString();
                if (!answer.isEmpty()) {
                    // Dify streams cumulative text, we need the delta
                    if (answer.length() > m_accumulatedReply.length()) {
                        QString delta = answer.mid(m_accumulatedReply.length());
                        m_accumulatedReply = answer;
                        emit tokenReceived(delta);
                    }
                }
                // Save conversation_id
                QString cid = obj["conversation_id"].toString();
                if (!cid.isEmpty()) m_conversationId = cid;
            }
            else if (event == "message_end") {
                QString cid = obj["conversation_id"].toString();
                if (!cid.isEmpty()) m_conversationId = cid;
            }
            else if (event == "error") {
                QString errMsg = obj["message"].toString();
                emit errorOccurred(errMsg.isEmpty() ? "Unknown agent error" : errMsg);
            }
            continue;
        }

        // Double newline found
        QByteArray chunk = m_sseBuffer.left(idx).trimmed();
        m_sseBuffer = m_sseBuffer.mid(idx + 2);

        // Could be multi-line event, process each "data:" line
        for (const QByteArray &line : chunk.split('\n')) {
            QByteArray trimmed = line.trimmed();
            if (!trimmed.startsWith("data:")) continue;

            QByteArray jsonData = trimmed.mid(5).trimmed();
            if (jsonData.isEmpty() || jsonData == "[DONE]") continue;

            QJsonParseError err;
            QJsonDocument doc = QJsonDocument::fromJson(jsonData, &err);
            if (err.error != QJsonParseError::NoError) continue;

            QJsonObject obj = doc.object();
            QString event = obj["event"].toString();

            if (event == "message" || event == "agent_message") {
                QString answer = obj["answer"].toString();
                if (!answer.isEmpty()) {
                    if (answer.length() > m_accumulatedReply.length()) {
                        QString delta = answer.mid(m_accumulatedReply.length());
                        m_accumulatedReply = answer;
                        emit tokenReceived(delta);
                    }
                }
                QString cid = obj["conversation_id"].toString();
                if (!cid.isEmpty()) m_conversationId = cid;
            }
            else if (event == "message_end") {
                QString cid = obj["conversation_id"].toString();
                if (!cid.isEmpty()) m_conversationId = cid;
            }
            else if (event == "error") {
                QString errMsg = obj["message"].toString();
                emit errorOccurred(errMsg.isEmpty() ? "Unknown agent error" : errMsg);
            }
        }
    }
}

void AgentClient::onFinished()
{
    if (!m_reply) return;

    if (m_reply->error() != QNetworkReply::NoError) {
        QString errStr = m_reply->errorString();
        int httpCode = m_reply->attribute(QNetworkRequest::HttpStatusCodeAttribute).toInt();
        if (httpCode > 0) {
            errStr = QString("HTTP %1: %2").arg(httpCode).arg(errStr);
        }
        emit errorOccurred(errStr);
    }

    // Emit final reply
    if (!m_accumulatedReply.isEmpty()) {
        emit replyFinished(m_accumulatedReply);
    }

    m_reply->deleteLater();
    m_reply = nullptr;
    m_busy = false;
}
