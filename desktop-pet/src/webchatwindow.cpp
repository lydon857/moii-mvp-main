#include "webchatwindow.h"

#ifdef Q_OS_WIN
#  include <windows.h>
#endif

#include <QPainter>
#include <QPainterPath>
#include <QBitmap>
#include <QJsonDocument>
#include <QJsonObject>
#include <QMessageAuthenticationCode>
#include <QDateTime>
#include <QUuid>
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
        // 暂停/恢复 KWS 监听（TTS 播放防回声）
        bool pause = data.value("pause").toBool(true);
        qDebug() << "[sendData] type=4 KWS" << (pause ? "pause" : "resume");
        emit kwsPauseRequested(pause);
        break;
    }
    case 5: {
        // Vue 请求自动关闭聊天窗口（对话超时）
        qDebug() << "[sendData] type=5 autoClose";
        emit autoCloseRequested();
        break;
    }
    case 6: {
        // 讯飞连接失败，Vue 端请求切换 voiceMode
        int mode = data.value("voiceMode").toInt(1);
        qDebug() << "[sendData] type=6 voiceMode fallback to" << mode;
        emit voiceModeChanged(mode);
        break;
    }
    case 7: {
        // 5 灯 UI 状态变更：grey / blue / yellow / green / red
        QString state = data.value("lightState").toString();
        qDebug() << "[sendData] type=7 lightState:" << state;
        emit lightStateChanged(state);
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

// ── ChatBridge::requestAsrUrl ─────────────────────────────────────────────────
// JS 调用 bridge.requestAsrUrl() → Qt 签名 → pushToJS("asrUrl", url)
void ChatBridge::requestAsrUrl()
{
    qDebug() << "[ChatBridge] requestAsrUrl() called from JS";

    if (m_xfAppId.isEmpty() || m_xfKeyId.isEmpty() || m_xfKeySecret.isEmpty()) {
        qWarning() << "[ChatBridge] xunfei config missing";
        emit pushToJS(QStringLiteral("asrUrl"), QString());
        return;
    }

    // UUID（32 位 hex，无连字符）
    const QString uuid = QUuid::createUuid().toString(QUuid::Id128);

    // UTC 时间，格式：2025-05-14T12:00:00+0800
    const QDateTime now = QDateTime::currentDateTime();
    const QString datePart = now.toString(QStringLiteral("yyyy-MM-ddTHH:mm:ss"));
    // 手动拼接时区偏移（秒→小时分钟，不含冒号）
    int offsetSec = now.offsetFromUtc();
    QChar sign = offsetSec >= 0 ? '+' : '-';
    int absOff = qAbs(offsetSec);
    QString utcFixed = datePart + sign
        + QString::asprintf("%02d%02d", absOff / 3600, (absOff % 3600) / 60);

    // 参数按字典序排序（QMap 自动排序）
    QMap<QString, QString> params;
    params["accessKeyId"]  = m_xfKeyId;
    params["appId"]        = m_xfAppId;
    params["audio_encode"] = QStringLiteral("pcm_s16le");
    params["lang"]         = QStringLiteral("autodialect");
    params["samplerate"]   = QStringLiteral("16000");
    params["utc"]          = utcFixed;
    params["uuid"]         = uuid;

    // 拼接签名基串（URL encode key=value）
    QStringList pairs;
    for (auto it = params.constBegin(); it != params.constEnd(); ++it) {
        pairs << QUrl::toPercentEncoding(it.key())
                 + "=" + QUrl::toPercentEncoding(it.value());
    }
    const QByteArray baseString = pairs.join("&").toUtf8();
    // 不打印 baseString / utcFixed，避免泄露签名参数

    // HMAC-SHA1 签名
    QByteArray signature = QMessageAuthenticationCode::hash(
        baseString, m_xfKeySecret.toUtf8(), QCryptographicHash::Sha1).toBase64();

    // 拼接完整 query（含 signature）
    params["signature"] = QString::fromUtf8(signature);
    QStringList queryParts;
    for (auto it = params.constBegin(); it != params.constEnd(); ++it) {
        queryParts << QUrl::toPercentEncoding(it.key())
                      + "=" + QUrl::toPercentEncoding(it.value());
    }

    const QString wssUrl = QStringLiteral("wss://") + m_xfWsHost + m_xfWsPath
                           + "?" + queryParts.join("&");

    qDebug() << "[ChatBridge] asrUrl generated (len=" << wssUrl.size() << ")";
    emit pushToJS(QStringLiteral("asrUrl"), wssUrl);
}

// ── WebChatWindow ──────────────────────────────────────────────────────────────
WebChatWindow::WebChatWindow(QWidget *anchorWidget, int w, int h, const QString &distHint, const QString &hashRoute, bool transparent, QWidget *parent)
    : QWidget(parent), m_anchorWidget(anchorWidget), m_hashRoute(hashRoute), m_transparent(transparent)
{
    setWindowFlags(Qt::FramelessWindowHint | Qt::Window);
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
    // 允许音频自动播放（TTS mp3 回放）
    m_view->settings()->setAttribute(
        QWebEngineSettings::PlaybackRequiresUserGesture, false);

    // 麦克风权限：全部放行
    connect(m_view->page(), &QWebEnginePage::permissionRequested,
            this, [](QWebEnginePermission permission) {
        permission.grant();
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

    // 关闭 / 最大化 / 自定义操作
    connect(m_bridge, &ChatBridge::actionFromJS, this, [this](const QString &action) {
        if (action == QStringLiteral("close")) { hideWithAnimation(); return; }
        if (action == QStringLiteral("maximize")) { toggleMaximize(); return; }
        emit actionTriggered(action);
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
                QByteArray cfgData = cfgFile.readAll();
                m_httpServer->setApiConfig(cfgData);
                // 解析讯飞配置注入 bridge（密钥不暴露给前端）
                QJsonObject root = QJsonDocument::fromJson(cfgData).object();
                QJsonObject xf = root.value("xunfei").toObject();
                if (!xf.isEmpty())
                    m_bridge->setXunfeiConfig(
                        xf.value("appId").toString(),
                        xf.value("accessKeyId").toString(),
                        xf.value("accessKeySecret").toString(),
                        xf.value("wsHost").toString(),
                        xf.value("wsPath").toString());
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

void WebChatWindow::toggleMaximize()
{
    if (m_maximized) {
        // 还原
        setFixedSize(m_normalGeometry.size());
        move(m_normalGeometry.topLeft());
        m_view->setGeometry(2, 2, m_normalGeometry.width() - 4, m_normalGeometry.height() - 4);

        // 重建圆角遮罩
        int w = m_normalGeometry.width(), h = m_normalGeometry.height();
        QBitmap mask(w, h);
        mask.fill(Qt::color0);
        QPainter mp(&mask);
        mp.setRenderHint(QPainter::Antialiasing);
        mp.setBrush(Qt::color1);
        mp.setPen(Qt::NoPen);
        mp.drawRoundedRect(0, 0, w, h, 15, 15);
        setMask(mask);
    } else {
        // 保存当前几何信息
        m_normalGeometry = geometry();

        // 获取当前屏幕可用区域
        QScreen *screen = QApplication::screenAt(geometry().center());
        if (!screen) screen = QApplication::primaryScreen();
        QRect avail = screen->availableGeometry();

        setFixedSize(avail.size());
        move(avail.topLeft());
        m_view->setGeometry(0, 0, avail.width(), avail.height());
        clearMask();
    }
    m_maximized = !m_maximized;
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
    // 通知前端清理录音/播放状态
    m_bridge->pushToJS(QStringLiteral("windowClose"), QString());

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
