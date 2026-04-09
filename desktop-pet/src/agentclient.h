#ifndef AGENTCLIENT_H
#define AGENTCLIENT_H

#include <QObject>
#include <QNetworkAccessManager>
#include <QNetworkReply>
#include <QString>

// ============================================================
//  AgentClient — Dify Chat API 流式请求客户端
//  通过 SSE（Server-Sent Events）与 Dify 后端通信
//  支持多轮对话（自动维护 conversation_id）
//
//  典型用法：
//    client->sendMessage("查余额");
//    connect(client, &AgentClient::tokenReceived, ...);  // 接收流式 token
//    connect(client, &AgentClient::replyFinished, ...);  // 回复完整结束
// ============================================================

class AgentClient : public QObject
{
    Q_OBJECT

public:
    explicit AgentClient(QObject *parent = nullptr);

    // 设置 Dify 接口地址，例如 "http://server/v1/chat-messages"
    void setEndpoint(const QString &url);

    // 设置 API 鉴权密钥，例如 "app-xxxxxxxxxxxx"
    void setApiKey(const QString &key);

    // 设置用户标识符，例如 "desktop-pet-user"
    void setUser(const QString &user);

    // 向 Agent 发送一条消息，以 SSE 流式方式接收回复
    void sendMessage(const QString &query);

    // 当前是否有请求正在进行中
    bool isBusy() const { return m_busy; }

    // 获取当前多轮对话 ID（用于保持上下文连续性）
    QString conversationId() const { return m_conversationId; }

    // 重置对话，清空 conversation_id，下次发送从新对话开始
    void resetConversation() { m_conversationId.clear(); }

signals:
    // 每收到一个流式 token 片段时触发
    void tokenReceived(const QString &token);

    // 整条回复接收完毕时触发，携带完整文字
    void replyFinished(const QString &fullReply);

    // 请求出错时触发，携带错误描述
    void errorOccurred(const QString &error);

private slots:
    // 网络数据就绪回调，解析 SSE 数据行并提取 token
    void onReadyRead();

    // 请求结束回调，处理错误或收尾逻辑
    void onFinished();

private:
    QNetworkAccessManager *m_nam;
    QNetworkReply *m_reply = nullptr;

    QString m_endpoint;
    QString m_apiKey;
    QString m_user;
    QString m_conversationId;     // 多轮对话 ID，由服务端返回后保存

    QString m_accumulatedReply;   // 累积的完整回复文字
    QByteArray m_sseBuffer;       // SSE 数据缓冲区（处理半包问题）
    bool m_busy = false;
};

#endif // AGENTCLIENT_H
