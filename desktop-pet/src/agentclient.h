#ifndef AGENTCLIENT_H
#define AGENTCLIENT_H

#include <QObject>
#include <QNetworkAccessManager>
#include <QNetworkReply>
#include <QString>

// ============================================================
//  AgentClient — connects to Dify Chat API with SSE streaming
//
//  Usage:
//    client->sendMessage("查余额");
//    connect(client, &AgentClient::tokenReceived, ...);  // streaming tokens
//    connect(client, &AgentClient::replyFinished, ...);   // full reply done
// ============================================================

class AgentClient : public QObject
{
    Q_OBJECT

public:
    explicit AgentClient(QObject *parent = nullptr);

    // Configure the Dify endpoint
    void setEndpoint(const QString &url);   // e.g. "http://server/v1/chat-messages"
    void setApiKey(const QString &key);      // e.g. "app-xxxxxxxxxxxx"
    void setUser(const QString &user);       // e.g. "desktop-pet-user"

    // Send a message to the agent (streaming SSE)
    void sendMessage(const QString &query);

    // Check if a request is in progress
    bool isBusy() const { return m_busy; }

    // Get current conversation ID (for multi-turn)
    QString conversationId() const { return m_conversationId; }

    // Reset conversation (start fresh)
    void resetConversation() { m_conversationId.clear(); }

signals:
    // Emitted for each streaming token chunk
    void tokenReceived(const QString &token);

    // Emitted when the full reply is complete
    void replyFinished(const QString &fullReply);

    // Emitted on error
    void errorOccurred(const QString &error);

private slots:
    void onReadyRead();
    void onFinished();

private:
    QNetworkAccessManager *m_nam;
    QNetworkReply *m_reply = nullptr;

    QString m_endpoint;
    QString m_apiKey;
    QString m_user;
    QString m_conversationId;

    QString m_accumulatedReply;
    QByteArray m_sseBuffer;
    bool m_busy = false;
};

#endif // AGENTCLIENT_H
