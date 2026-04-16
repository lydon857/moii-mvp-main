#include "webchatwindow.h"

#include <QPainter>
#include <QPainterPath>
#include <QScreen>
#include <QApplication>
#include <QCoreApplication>
#include <QDir>
#include <QUrl>
#include <QEasingCurve>
#include <QWebEnginePage>
#include <QWebEnginePermission>
#include <QWebEngineSettings>
#include <QDebug>
#include "applauncher.h"

// ── ChatBridge::sendData ──────────────────────────────────────────────────────
// Vue 侧调用：bridge.sendData(JSON.stringify({ key: value, ... }))
// Qt 侧解析 JSON 字符串并 emit dataFromJS(QJsonObject)
void ChatBridge::sendData(const QString &jsonStr)
{
    qDebug() << "[ChatBridge] sendData:" << jsonStr;

    // TODO: 测试用，收到任意消息就打开飞书，验证 AppLauncher 正常工作后删除
    bool ok = AppLauncher::launchByName("飞书");
    qDebug() << "[ChatBridge] launchByName(飞书) result:" << ok;
}

// ── WebChatWindow ──────────────────────────────────────────────────────────────
WebChatWindow::WebChatWindow(QWidget *anchorWidget, QWidget *parent)
    : QWidget(parent), m_anchorWidget(anchorWidget)
{
    setWindowFlags(Qt::FramelessWindowHint | Qt::WindowStaysOnTopHint | Qt::Tool);
    setAttribute(Qt::WA_MacAlwaysShowToolWindow);
    setFixedSize(480, 720);
    setWindowOpacity(0.0);

    // ---- WebEngineView ----
    m_view = new QWebEngineView(this);
    m_view->setGeometry(0, 0, 480, 720);

    // 允许页面访问远端接口
    m_view->settings()->setAttribute(
        QWebEngineSettings::LocalContentCanAccessRemoteUrls, true);

    // 麦克风权限自动授权（Qt 6.8+ 新 API）
    connect(m_view->page(), &QWebEnginePage::permissionRequested,
            this, [](QWebEnginePermission permission) {
        qDebug() << "[Permission] type=" << (int)permission.permissionType()
                 << "origin=" << permission.origin().toString();
        if (permission.permissionType() == QWebEnginePermission::PermissionType::MediaAudioCapture ||
            permission.permissionType() == QWebEnginePermission::PermissionType::MediaAudioVideoCapture) {
            qDebug() << "[Permission] granting audio capture";
            permission.grant();
        } else {
            qDebug() << "[Permission] not audio, ignoring";
        }
    });

    // ---- QWebChannel ----
    m_bridge  = new ChatBridge(this);
    m_channel = new QWebChannel(this);
    m_channel->registerObject(QStringLiteral("bridge"), m_bridge);
    m_view->page()->setWebChannel(m_channel);

    // 捕获 JS console 输出
    connect(m_view->page(), &QWebEnginePage::loadFinished, this, [](bool ok) {
        qDebug() << "[WebChatWindow] page loadFinished, ok=" << ok;
    });
    connect(m_view->page(), &QWebEnginePage::javaScriptConsoleMessage,
            this, [](QWebEnginePage::JavaScriptConsoleMessageLevel level,
                     const QString &message, int lineNumber, const QString &sourceID) {
        Q_UNUSED(lineNumber); Q_UNUSED(sourceID);
        const char *tag = (level == QWebEnginePage::ErrorMessageLevel)   ? "[JS][E]" :
                          (level == QWebEnginePage::WarningMessageLevel) ? "[JS][W]" : "[JS][I]";
        qDebug() << tag << message;
    });

    // 关闭 / 自定义操作
    connect(m_bridge, &ChatBridge::actionFromJS, this, [this](const QString &action) {
        if (action == QStringLiteral("close")) { hideWithAnimation(); return; }
        emit actionTriggered(action);
    });

    // ---- 查找 dist/ 并启动 HTTP 服务器 ----
    QStringList candidates = {
        QCoreApplication::applicationDirPath() + QStringLiteral("/../Resources/dist"),
        QCoreApplication::applicationDirPath() + QStringLiteral("/dist"),
#ifdef DIST_SOURCE_DIR
        QStringLiteral(DIST_SOURCE_DIR),
#endif
    };
    QString distDir;
    for (const QString &c : candidates) {
        if (QDir(c).exists(QStringLiteral("index.html"))) { distDir = c; break; }
        qDebug() << "[WebChatWindow] not found:" << c;
    }

    m_httpServer = new ChatHttpServer(this);
    if (!distDir.isEmpty() && m_httpServer->start(distDir)) {
        qDebug() << "[WebChatWindow] serving at" << m_httpServer->url();
        m_view->load(QUrl(m_httpServer->url()));
    } else {
        qWarning() << "[WebChatWindow] HTTP server failed, distDir:" << distDir;
    }

    // ---- 弹出动画 ----
    m_popupAnim = new QPropertyAnimation(this, "popupProgress", this);
    m_popupAnim->setDuration(200);
    m_popupAnim->setEasingCurve(QEasingCurve::OutCubic);
    connect(m_popupAnim, &QPropertyAnimation::finished, this, [this]() {
        if (m_popupProgress < 0.01) { hide(); emit dialogClosed(); }
    });
}

void WebChatWindow::showAt(const QPoint &anchorPos)
{
    QRect sg = QApplication::primaryScreen()->availableGeometry();
    int x = anchorPos.x() - width() - 12;
    int y = anchorPos.y() + m_anchorWidget->height() - height();
    x = qBound(sg.left(), x, sg.right()  - width());
    y = qBound(sg.top(),  y, sg.bottom() - height());
    move(x, y);

    setWindowOpacity(0.0);
    show();
    raise();
    m_popupAnim->stop();
    m_popupAnim->setStartValue(0.0);
    m_popupAnim->setEndValue(1.0);
    m_popupAnim->start();
}

void WebChatWindow::hideWithAnimation()
{
    m_popupAnim->stop();
    m_popupAnim->setStartValue(m_popupProgress);
    m_popupAnim->setEndValue(0.0);
    m_popupAnim->start();
}

void WebChatWindow::setPopupProgress(qreal p)
{
    m_popupProgress = p;
    setWindowOpacity(p);
}

void WebChatWindow::paintEvent(QPaintEvent *)
{
    QPainter painter(this);
    painter.setRenderHint(QPainter::Antialiasing);
    QPainterPath path;
    path.addRoundedRect(rect(), 14, 14);
    painter.setPen(QPen(QColor(0, 0, 0, 30), 1));
    painter.setBrush(QColor(245, 246, 250));
    painter.drawPath(path);
}
