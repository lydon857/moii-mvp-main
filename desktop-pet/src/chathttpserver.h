#ifndef CHATHTTPSERVER_H
#define CHATHTTPSERVER_H

#include <QObject>
#include <QTcpServer>
#include <QTcpSocket>

// ============================================================
//  ChatHttpServer — 轻量静态文件 HTTP 服务器
//  用 QTcpServer 在 127.0.0.1 上托管 Vue dist/ 目录，
//  WebEngineView 直接加载 http://127.0.0.1:PORT/ 即可。
//
//  特性：
//    · 自动伺服 dist/ 下的所有静态文件
//    · Vue Router history 模式兜底：找不到文件时返回 index.html
//    · CORS 头全部放行，方便调用 Dify API
// ============================================================

class ChatHttpServer : public QObject
{
    Q_OBJECT
public:
    explicit ChatHttpServer(QObject *parent = nullptr);

    // 启动服务器，distDir 为 dist/ 的绝对路径
    bool start(const QString &distDir, quint16 port = 19527);

    // 停止服务器
    void stop();

    bool isRunning() const { return m_server && m_server->isListening(); }
    quint16 port()   const { return m_port; }
    QString url()    const { return QString("http://127.0.0.1:%1/").arg(m_port); }

    // 注入运行时 API 配置，前端通过 GET /api/config 获取
    void setApiConfig(const QByteArray &configJson) { m_apiConfig = configJson; }

private slots:
    void onNewConnection();

private:
    QByteArray buildResponse(const QString &urlPath);
    static QString mimeType(const QString &filePath);

    QTcpServer *m_server  = nullptr;
    QString     m_distDir;
    quint16     m_port    = 19527;
    QByteArray  m_apiConfig;
};

#endif // CHATHTTPSERVER_H
