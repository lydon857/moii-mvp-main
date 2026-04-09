#include "webchatwindow.h"
#include "agentclient.h"

#include <QPainter>
#include <QPainterPath>
#include <QScreen>
#include <QApplication>
#include <QCoreApplication>
#include <QDir>
#include <QUrl>
#include <QEasingCurve>
#include <QWebEnginePage>
#include <QWebEngineSettings>
#include <QDebug>

// ============================================================
//  WebChatWindow
// ============================================================

WebChatWindow::WebChatWindow(QWidget *anchorWidget, QWidget *parent)
    : QWidget(parent), m_anchorWidget(anchorWidget)
{
    setWindowFlags(Qt::FramelessWindowHint | Qt::WindowStaysOnTopHint | Qt::Tool);
    setAttribute(Qt::WA_MacAlwaysShowToolWindow);
    setFixedSize(480, 720);
    setWindowOpacity(0.0);

    // ---- WebEngineView（填满整个窗口）----
    m_view = new QWebEngineView(this);
    m_view->setGeometry(0, 0, 480, 720);

    // ---- 允许本地 file:// 页面加载同源的 JS/CSS 资源 ----
    // Vue dist 里的 index.html 需要访问 assets/ 下的 JS/CSS，
    // 不开这两项 WebEngine 默认会拦截，页面一片空白。
    auto *ws = m_view->settings();
    ws->setAttribute(QWebEngineSettings::LocalContentCanAccessLocalUrls, true);
    ws->setAttribute(QWebEngineSettings::LocalContentCanAccessRemoteUrls, true);

    // ---- 麦克风权限：Vue 页面请求录音时自动授权 ----
    connect(m_view->page(), &QWebEnginePage::featurePermissionRequested,
            this, [this](const QUrl &url, QWebEnginePage::Feature feature) {
        if (feature == QWebEnginePage::MediaAudioCapture ||
            feature == QWebEnginePage::MediaAudioVideoCapture) {
            m_view->page()->setFeaturePermission(
                url, feature, QWebEnginePage::PermissionGrantedByUser);
        }
    });

    // ---- QWebChannel：将 ChatBridge 对象暴露给 JS ----
    m_bridge  = new ChatBridge(this);
    m_channel = new QWebChannel(this);
    m_channel->registerObject(QStringLiteral("bridge"), m_bridge);
    m_view->page()->setWebChannel(m_channel);

    // ---- Agent 客户端 ----
    m_agent = new AgentClient(this);

    // JS → Agent
    connect(m_bridge, &ChatBridge::messageFromJS, this, [this](const QString &text) {
        emit messageSent(text);
        m_agent->sendMessage(text);
    });

    // 关闭 / 快捷操作
    connect(m_bridge, &ChatBridge::actionFromJS, this, [this](const QString &action) {
        if (action == QStringLiteral("close")) {
            hideWithAnimation();
            return;
        }
        emit actionTriggered(action);
    });

    // Agent → JS
    connect(m_agent, &AgentClient::tokenReceived, m_bridge, &ChatBridge::tokenToJS);
    connect(m_agent, &AgentClient::replyFinished,  m_bridge, &ChatBridge::replyDoneToJS);
    connect(m_agent, &AgentClient::errorOccurred,  m_bridge, &ChatBridge::errorToJS);

    // ---- 加载 Vue dist/index.html ----
    // 优先级：
    //   1. macOS bundle：Contents/Resources/dist/index.html
    //   2. 可执行文件同级 dist/index.html（开发构建目录）
    //   3. 源码目录 dist/index.html（由编译期宏注入）
    QStringList candidates = {
        QCoreApplication::applicationDirPath() + QStringLiteral("/../Resources/dist/index.html"),
        QCoreApplication::applicationDirPath() + QStringLiteral("/dist/index.html"),
#ifdef DIST_SOURCE_DIR
        QStringLiteral(DIST_SOURCE_DIR) + QStringLiteral("/index.html"),
#endif
    };
    QString htmlPath;
    for (const QString &c : candidates) {
        qDebug() << "[WebChatWindow] checking:" << c;
        if (QDir().exists(c)) { htmlPath = c; break; }
    }
    if (htmlPath.isEmpty()) {
        qWarning() << "[WebChatWindow] dist/index.html not found, checked:" << candidates;
    } else {
        qDebug() << "[WebChatWindow] loading:" << htmlPath;
    }
    m_view->load(QUrl::fromLocalFile(htmlPath));

    // ---- 弹出动画（透明度 0→1 / 1→0）----
    m_popupAnim = new QPropertyAnimation(this, "popupProgress", this);
    m_popupAnim->setDuration(200);
    m_popupAnim->setEasingCurve(QEasingCurve::OutCubic);

    connect(m_popupAnim, &QPropertyAnimation::finished, this, [this]() {
        if (m_popupProgress < 0.01) {
            hide();
            emit dialogClosed();
        }
    });
}

void WebChatWindow::showAt(const QPoint &anchorPos)
{
    // 定位：锚点左侧，确保不超出屏幕
    QScreen *screen = QApplication::primaryScreen();
    QRect sg = screen->availableGeometry();

    int x = anchorPos.x() - width() - 12;
    int y = anchorPos.y() + m_anchorWidget->height() - height();

    if (x < sg.left())  x = sg.left() + 8;
    if (y < sg.top())   y = sg.top()  + 8;
    if (x + width()  > sg.right())  x = sg.right()  - width()  - 8;
    if (y + height() > sg.bottom()) y = sg.bottom()  - height() - 8;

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
    // 轻薄圆角卡片背景 + 细边框
    QPainter painter(this);
    painter.setRenderHint(QPainter::Antialiasing);

    QPainterPath path;
    path.addRoundedRect(rect(), 14, 14);

    painter.setPen(QPen(QColor(0, 0, 0, 30), 1));
    painter.setBrush(QColor(245, 246, 250));
    painter.drawPath(path);
}
