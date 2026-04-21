#include "webchatwindow.h"

#ifdef Q_OS_WIN
#  include <windows.h>
#endif

#include <QPainter>
#include <QPainterPath>
#include <QBitmap>
#include <QJsonDocument>
#include <QJsonObject>
#include <QScreen>
#include <QApplication>
#include <QCoreApplication>
#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QUrl>
#include <QEasingCurve>
#include <QTimer>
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

    QJsonDocument doc = QJsonDocument::fromJson(jsonStr.toUtf8());
    if (!doc.isObject()) return;
    QJsonObject obj = doc.object();

    int type = obj.value("type").toInt(-1);
    QJsonObject data = obj.value("data").toObject();

    switch (type) {
    case 1: {
        // 打开 App
        QString appName = data.value("app").toString();
        qDebug() << "[sendData] type=1 open app:" << appName;
        emit openApp(appName);
        break;
    }
    case 2: {
        // 语音 / 键盘切换
        QString status = data.value("status").toString();
        int height = data.value("height").toInt(0);
        qDebug() << "[sendData] type=2 switch:" << status << "height:" << height;
        emit modeSwitched(status, height);
        break;
    }
    case 3: {
        // 录音结束：通知 WebChatWindow reset 麦克风权限
        qDebug() << "[sendData] type=3 recording ended";
        emit recordingEnded();
        break;
    }
    case 4: {
        // 用户主动点击录音：开启一次性授权窗口
        qDebug() << "[sendData] type=4 recording starting, opening permission window";
        emit recordingStarting();
        break;
    }
    default:
        qDebug() << "[sendData] unknown type:" << type;
        break;
    }
}

// ── ChatBridge::getComputerName ───────────────────────────────────────────────
// JS 端调用：bridge.getComputerName()  → 返回电脑名称字符串
QString ChatBridge::getComputerName()
{
    qDebug() << "[ChatBridge] getComputerName() called from JS";
#ifdef Q_OS_WIN
    // 优先级 1：GetComputerNameExW（原始大小写 DNS 主机名）
    wchar_t dnsBuffer[MAX_PATH];
    DWORD dnsSize = MAX_PATH;
    if (GetComputerNameExW(ComputerNamePhysicalDnsHostname, dnsBuffer, &dnsSize)) {
        QString name = QString::fromWCharArray(dnsBuffer);
        qDebug() << "[ChatBridge] getComputerName result (DNS):" << name;
        if (!name.isEmpty()) return name;
    }

    // 优先级 2：从注册表 Tcpip\Parameters 读 Hostname
    HKEY hKey = nullptr;
    LPCWSTR subKey = L"SYSTEM\\CurrentControlSet\\Services\\Tcpip\\Parameters";
    if (RegOpenKeyExW(HKEY_LOCAL_MACHINE, subKey, 0, KEY_READ, &hKey) == ERROR_SUCCESS) {
        wchar_t rawName[MAX_PATH];
        DWORD size = sizeof(rawName);
        DWORD type = REG_SZ;
        LONG res = RegQueryValueExW(hKey, L"Hostname", NULL, &type,
                                    reinterpret_cast<LPBYTE>(rawName), &size);
        RegCloseKey(hKey);
        if (res == ERROR_SUCCESS && type == REG_SZ) {
            QString name = QString::fromWCharArray(rawName);
            if (!name.isEmpty()) return name;
        }
    }

    // 优先级 3：GetComputerNameW 兜底
    wchar_t backupBuffer[MAX_COMPUTERNAME_LENGTH + 1];
    DWORD backupSize = MAX_COMPUTERNAME_LENGTH + 1;
    if (GetComputerNameW(backupBuffer, &backupSize)) {
        return QString::fromWCharArray(backupBuffer);
    }
    return QString();
#else
    return QSysInfo::machineHostName();
#endif
}

// ── WebChatWindow ──────────────────────────────────────────────────────────────
WebChatWindow::WebChatWindow(QWidget *anchorWidget, int w, int h, const QString &distHint, const QString &hashRoute, bool transparent, QWidget *parent)
    : QWidget(parent), m_anchorWidget(anchorWidget), m_hashRoute(hashRoute), m_transparent(transparent)
{
    setWindowFlags(Qt::FramelessWindowHint | Qt::WindowStaysOnTopHint | Qt::Tool);
    setAttribute(Qt::WA_MacAlwaysShowToolWindow);
    if (m_transparent)
        setAttribute(Qt::WA_TranslucentBackground);
    setFixedSize(w, h);
    setWindowOpacity(0.0);

    // 圆角裁切
    QBitmap mask(w, h);
    mask.fill(Qt::color0);
    {
        QPainter mp(&mask);
        mp.setRenderHint(QPainter::Antialiasing);
        mp.setBrush(Qt::color1);
        mp.setPen(Qt::NoPen);
        mp.drawRoundedRect(0, 0, w, h, 15, 15);
    }
    setMask(mask);

    // ---- WebEngineView ----（内缩 2px 让 Qt 边框可见）
    m_view = new QWebEngineView(this);
    m_view->setPage(new ChatWebPage(m_view));
    m_view->page()->setBackgroundColor(m_transparent ? Qt::transparent : QColor(0x0F, 0x0E, 0x14));
    m_view->setGeometry(2, 2, w - 4, h - 4);

    // 允许页面访问远端接口
    m_view->settings()->setAttribute(
        QWebEngineSettings::LocalContentCanAccessRemoteUrls, true);

    // 麦克风权限：仅对本地 HTTP 服务器 origin 授权（Qt 6.8+ 新 API）
    connect(m_view->page(), &QWebEnginePage::permissionRequested,
            this, [this](QWebEnginePermission permission) {
        const QUrl origin = permission.origin();
        const bool isAudioPerm =
            permission.permissionType() == QWebEnginePermission::PermissionType::MediaAudioCapture ||
            permission.permissionType() == QWebEnginePermission::PermissionType::MediaAudioVideoCapture;
        const bool fromLocalServer =
            m_httpServer && m_httpServer->isRunning() &&
            origin.scheme() == QLatin1String("http") &&
            origin.host()   == QLatin1String("127.0.0.1") &&
            origin.port()   == static_cast<int>(m_httpServer->port());

        qDebug() << "[Permission] type=" << (int)permission.permissionType()
                 << "origin=" << origin.toString()
                 << "fromLocalServer=" << fromLocalServer;

        if (isAudioPerm && fromLocalServer && m_recordingActive) {
            qDebug() << "[Permission] granting audio capture (one-time)";
            permission.grant();
            m_audioPermission = permission;  // 暂存，录音结束后 reset
            // 标志消费：授权后清除，防止重复授权
            m_recordingActive = false;
        } else {
            qDebug() << "[Permission] denied: isAudio=" << isAudioPerm
                     << "fromLocal=" << fromLocalServer
                     << "recordingActive=" << m_recordingActive;
            permission.deny();
        }
    });

    // ---- QWebChannel ----
    m_bridge  = new ChatBridge(this);
    m_channel = new QWebChannel(this);
    m_channel->registerObject(QStringLiteral("bridge"), m_bridge);
    m_view->page()->setWebChannel(m_channel);

    // 捕获 page 加载结果，延迟推送初始数据（等 QWebChannel JS 侧初始化完毕）
    connect(m_view->page(), &QWebEnginePage::loadFinished, this, [this](bool ok) {
        qDebug() << "[WebChatWindow] page loadFinished, ok=" << ok;
        if (!ok) return;
        QTimer::singleShot(300, this, [this]() {
            emit m_bridge->pushToJS(QStringLiteral("computerName"), m_bridge->getComputerName());
            qDebug() << "[WebChatWindow] pushed computerName:" << m_bridge->getComputerName();
        });
    });
    // JS console 输出由 ChatWebPage::javaScriptConsoleMessage 处理

    // 关闭 / 自定义操作
    connect(m_bridge, &ChatBridge::actionFromJS, this, [this](const QString &action) {
        if (action == QStringLiteral("close")) { hideWithAnimation(); return; }
        emit actionTriggered(action);
    });

    // P2：录音结束后 reset 麦克风权限（下次录音重新触发 permissionRequested）
    connect(m_bridge, &ChatBridge::recordingEnded, this, [this]() {
        qDebug() << "[WebChatWindow] recordingEnded: resetting audio permission";
        m_recordingActive = false;
        if (m_audioPermission.isValid()) {
            m_audioPermission.reset();
            m_audioPermission = QWebEnginePermission();
        }
    });

    // P2：用户主动发起录音 → 开启一次性授权窗口
    connect(m_bridge, &ChatBridge::recordingStarting, this, [this]() {
        qDebug() << "[WebChatWindow] recordingStarting: permission window opened";
        m_recordingActive = true;
    });

    // ---- 查找 dist/ 并启动 HTTP 服务器 ----
    QStringList candidates;
    if (!distHint.isEmpty()) candidates << distHint;
    candidates << QCoreApplication::applicationDirPath() + QStringLiteral("/../Resources/dist")
               << QCoreApplication::applicationDirPath() + QStringLiteral("/dist");
#ifdef DIST_SOURCE_DIR
    candidates << QStringLiteral(DIST_SOURCE_DIR);
#endif
    QString distDir;
    for (const QString &c : candidates) {
        if (QDir(c).exists(QStringLiteral("index.html"))) { distDir = c; break; }
        qDebug() << "[WebChatWindow] not found:" << c;
    }

    m_httpServer = new ChatHttpServer(this);

    // ── 加载运行时 API 配置（P1）────────────────────────────────
    // 查找 config.json：优先 dist 同级目录，再找 binary 旁，最后 macOS 束 Resources/
    {
        QStringList cfgCandidates;
        if (!distDir.isEmpty())
            cfgCandidates << QFileInfo(distDir).dir().absolutePath() + QStringLiteral("/config.json");
        cfgCandidates << QCoreApplication::applicationDirPath() + QStringLiteral("/config.json")
                      << QCoreApplication::applicationDirPath() + QStringLiteral("/../Resources/config.json");
        for (const QString &cfgPath : cfgCandidates) {
            QFile cfgFile(cfgPath);
            if (cfgFile.open(QIODevice::ReadOnly)) {
                m_httpServer->setApiConfig(cfgFile.readAll());
                qDebug() << "[WebChatWindow] loaded api config from" << cfgPath;
                break;
            }
        }
    }

    if (!distDir.isEmpty() && m_httpServer->start(distDir)) {
        QString loadUrl = m_httpServer->url();
        if (!m_hashRoute.isEmpty()) loadUrl += m_hashRoute;
        qDebug() << "[WebChatWindow] serving at" << loadUrl;
        m_view->load(QUrl(loadUrl));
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

QString WebChatWindow::serverUrl() const
{
    return m_httpServer ? m_httpServer->url() : QString();
}

void WebChatWindow::loadDirectUrl(const QString &url)
{
    m_view->load(QUrl(url));
}

void WebChatWindow::resizeHeight(int h)
{
    int w = width();
    setFixedSize(w, h);
    m_view->setGeometry(2, 2, w - 4, h - 4);

    QBitmap mask(w, h);
    mask.fill(Qt::color0);
    QPainter mp(&mask);
    mp.setRenderHint(QPainter::Antialiasing);
    mp.setBrush(Qt::color1);
    mp.setPen(Qt::NoPen);
    mp.drawRoundedRect(0, 0, w, h, 15, 15);
    setMask(mask);
}

void WebChatWindow::showAt(const QPoint &pos)
{
    move(pos);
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

    if (m_transparent) {
        // 透明模式：清空背景，圆角由 setMask 保证
        painter.setCompositionMode(QPainter::CompositionMode_Clear);
        painter.fillRect(rect(), Qt::transparent);
        painter.setCompositionMode(QPainter::CompositionMode_SourceOver);
    } else {
        // 不透明模式：填充深色背景
        painter.fillRect(rect(), QColor(0x0F, 0x0E, 0x14));
    }

    if (!m_transparent) {
        // 紫色边框（仅此处需要抗锯齿）
        painter.setRenderHint(QPainter::Antialiasing);
        QPainterPath borderPath;
        borderPath.addRoundedRect(QRectF(rect()).adjusted(0.75, 0.75, -0.75, -0.75), 15, 15);
        painter.setPen(QPen(QColor(108, 99, 255, 140), 1.5));
        painter.setBrush(Qt::NoBrush);
        painter.drawPath(borderPath);
    }
}
