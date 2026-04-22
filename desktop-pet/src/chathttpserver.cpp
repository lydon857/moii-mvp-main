#include "chathttpserver.h"

#include <QFile>
#include <QFileInfo>
#include <QDir>
#include <QUrl>
#include <QMap>
#include <QDebug>

ChatHttpServer::ChatHttpServer(QObject *parent)
    : QObject(parent)
{}

bool ChatHttpServer::start(const QString &distDir, quint16 port)
{
    m_distDir = distDir;
    m_port    = port;

    m_server = new QTcpServer(this);
    connect(m_server, &QTcpServer::newConnection,
            this,     &ChatHttpServer::onNewConnection);

    if (!m_server->listen(QHostAddress::LocalHost, m_port)) {
        qWarning() << "[ChatHttpServer] listen failed on port" << m_port
                   << ":" << m_server->errorString();
        return false;
    }

    qDebug() << "[ChatHttpServer] serving" << m_distDir
             << "at" << url();
    return true;
}

void ChatHttpServer::stop()
{
    if (m_server) m_server->close();
}

// ── 新连接到来 ──────────────────────────────────────────────
void ChatHttpServer::onNewConnection()
{
    QTcpSocket *socket = m_server->nextPendingConnection();

    connect(socket, &QTcpSocket::readyRead, this, [this, socket]() {
        QByteArray data = socket->readAll();

        // 只需解析第一行：GET /path HTTP/1.1
        int lineEnd = data.indexOf("\r\n");
        QByteArray firstLine = (lineEnd > 0) ? data.left(lineEnd) : data;
        QList<QByteArray> parts = firstLine.split(' ');

        QString urlPath = "/";
        if (parts.size() >= 2) {
            urlPath = QString::fromUtf8(parts[1]);
            // 去掉 query string
            int q = urlPath.indexOf('?');
            if (q >= 0) urlPath = urlPath.left(q);
        }

        socket->write(buildResponse(urlPath));
        socket->flush();
        socket->disconnectFromHost();
    });

    connect(socket, &QTcpSocket::disconnected,
            socket, &QTcpSocket::deleteLater);
}

// ── 构建 HTTP 响应 ───────────────────────────────────────────
QByteArray ChatHttpServer::buildResponse(const QString &urlPath)
{
    // 虚拟端点：/api/config — 返回运行时注入的 API 配置（不走文件系统）
    if (urlPath == QLatin1String("/api/config")) {
        const QByteArray body = m_apiConfig.isEmpty()
            ? QByteArray("{\"apiBaseUrl\":\"\",\"apiToken\":\"\"}")
            : m_apiConfig;
        return "HTTP/1.1 200 OK\r\n"
               "Content-Type: application/json\r\n"
               "Content-Length: " + QByteArray::number(body.size()) + "\r\n"
               "Cache-Control: no-store\r\n"
               "Connection: close\r\n\r\n" + body;
    }

    // 取 distDir 的规范路径作为安全基准（解析符号链接 / 多余的 ..）
    const QString canonicalDist = QFileInfo(m_distDir).canonicalFilePath();

    // Guard: canonicalFilePath() 在路径不存在时返回空字符串。
    // 若为空，"".startsWith("/") 恒为 true，后续穿越检查会失效，直接返回 503。
    if (canonicalDist.isEmpty()) {
        QByteArray body = "503 Service Unavailable";
        return "HTTP/1.1 503 Service Unavailable\r\n"
               "Content-Length: " + QByteArray::number(body.size()) + "\r\n"
               "Connection: close\r\n\r\n" + body;
    }

    // URL decode（防止 %2e%2e 等绕过），然后用 cleanPath 折叠 .. / .
    const QString decoded = QUrl::fromPercentEncoding(urlPath.toUtf8());
    const QString cleaned = QDir::cleanPath(canonicalDist + "/" + decoded);

    // 路径穿越检查：解析后的路径必须在 distDir 内
    if (!cleaned.startsWith(canonicalDist + "/") && cleaned != canonicalDist) {
        QByteArray body = "403 Forbidden";
        return "HTTP/1.1 403 Forbidden\r\n"
               "Content-Length: " + QByteArray::number(body.size()) + "\r\n"
               "Connection: close\r\n\r\n" + body;
    }

    // 根路径 → index.html
    QString filePath = (urlPath == "/" || urlPath.endsWith("/"))
                       ? canonicalDist + "/index.html"
                       : cleaned;

    QFile file(filePath);

    // 文件不存在 → Vue SPA 兜底，返回 index.html
    if (!file.exists()) {
        filePath = canonicalDist + "/index.html";
        file.setFileName(filePath);
    }

    if (!file.open(QIODevice::ReadOnly)) {
        QByteArray body = "404 Not Found";
        return "HTTP/1.1 404 Not Found\r\n"
               "Content-Length: " + QByteArray::number(body.size()) + "\r\n"
               "Connection: close\r\n\r\n" + body;
    }

    QByteArray body = file.readAll();
    QByteArray mime = mimeType(filePath).toUtf8();

    QByteArray header =
        "HTTP/1.1 200 OK\r\n"
        "Content-Type: "   + mime                           + "\r\n"
        "Content-Length: " + QByteArray::number(body.size()) + "\r\n"
        "Cache-Control: no-cache\r\n"
        "Access-Control-Allow-Origin: *\r\n"
        "Connection: close\r\n\r\n";

    return header + body;
}

// ── MIME 类型 ────────────────────────────────────────────────
QString ChatHttpServer::mimeType(const QString &filePath)
{
    static const QMap<QString, QString> table = {
        { "html",  "text/html; charset=utf-8"  },
        { "js",    "application/javascript"     },
        { "mjs",   "application/javascript"     },
        { "css",   "text/css"                   },
        { "json",  "application/json"           },
        { "png",   "image/png"                  },
        { "jpg",   "image/jpeg"                 },
        { "jpeg",  "image/jpeg"                 },
        { "gif",   "image/gif"                  },
        { "svg",   "image/svg+xml"              },
        { "ico",   "image/x-icon"               },
        { "woff",  "font/woff"                  },
        { "woff2", "font/woff2"                 },
        { "ttf",   "font/ttf"                   },
        { "mp3",   "audio/mpeg"                 },
        { "wav",   "audio/wav"                  },
    };
    QString ext = QFileInfo(filePath).suffix().toLower();
    return table.value(ext, "application/octet-stream");
}
