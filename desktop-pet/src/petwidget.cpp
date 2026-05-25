#include "petwidget.h"
#include "webchatwindow.h"
#include "kwsworker.h"

#include <QPainter>
#include <QPainterPath>
#include <QMouseEvent>
#include <QMenu>
#include <QScreen>
#include <QApplication>
#include <QtMath>
#include <QShortcut>
#include <QIcon>
#include <QCoreApplication>
#include <QEvent>
#include <QMoveEvent>
#include <QShowEvent>
#include <QFile>
#include <QDir>
#include <QDateTime>
#include <QJsonDocument>
#include <QJsonObject>
#include <QMessageBox>
#include <QPushButton>
#include <algorithm>

// ── 唤醒词配置（修改这里即可）──────────────────────────
static const QString KWS_WAKE_WORD = QStringLiteral("你好小墨");

#ifdef Q_OS_WIN
#include <windows.h>
#endif

// ── 检测是否有全屏应用（游戏等）在运行 ──────────────────────
// 遍历所有可见顶层窗口，跳过自身窗口，检查是否有覆盖整个屏幕的窗口
#ifdef Q_OS_WIN
struct FullscreenCheckCtx {
    HWND ownHwnds[4];   // 自身窗口句柄列表
    int  ownCount = 0;
    bool found    = false;
};

static BOOL CALLBACK fullscreenEnumProc(HWND hwnd, LPARAM lParam)
{
    auto *ctx = reinterpret_cast<FullscreenCheckCtx *>(lParam);

    if (!IsWindowVisible(hwnd)) return TRUE;
    if (hwnd == GetDesktopWindow() || hwnd == GetShellWindow()) return TRUE;

    // 跳过自身窗口
    for (int i = 0; i < ctx->ownCount; ++i)
        if (hwnd == ctx->ownHwnds[i]) return TRUE;

    RECT rc;
    GetWindowRect(hwnd, &rc);
    HMONITOR mon = MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST);
    MONITORINFO mi = { sizeof(mi) };
    GetMonitorInfo(mon, &mi);

    if (rc.left   <= mi.rcMonitor.left  &&
        rc.top    <= mi.rcMonitor.top   &&
        rc.right  >= mi.rcMonitor.right &&
        rc.bottom >= mi.rcMonitor.bottom) {
        ctx->found = true;
        return FALSE;   // 找到了，停止遍历
    }
    return TRUE;
}
static bool hasFullscreenApp(HWND own1 = nullptr, HWND own2 = nullptr)
{
    FullscreenCheckCtx ctx{};
    if (own1) ctx.ownHwnds[ctx.ownCount++] = own1;
    if (own2) ctx.ownHwnds[ctx.ownCount++] = own2;
    EnumWindows(fullscreenEnumProc, reinterpret_cast<LPARAM>(&ctx));
    return ctx.found;
}
#endif

PetWidget::PetWidget(QWidget *parent)
    : QWidget(parent)
{
    setWindowFlags(Qt::FramelessWindowHint | Qt::WindowStaysOnTopHint | Qt::Tool);
    setAttribute(Qt::WA_TranslucentBackground);
    setAttribute(Qt::WA_MacAlwaysShowToolWindow);
    setFixedSize(130, 130);
    setCursor(Qt::PointingHandCursor);

    // 加载 5 套颜色帧
    for (int i = 0; i < 6; ++i) {
        QString num = QStringLiteral("%1").arg(i, 3, 10, QChar('0'));
        m_framesBlue[i]   = QPixmap(QStringLiteral(":/sprites/blink_%1.png").arg(num));
        m_framesGrey[i]   = QPixmap(QStringLiteral(":/sprites/grey/blink_%1.png").arg(num));
        m_framesYellow[i] = QPixmap(QStringLiteral(":/sprites/yellow/blink_%1.png").arg(num));
        m_framesGreen[i]  = QPixmap(QStringLiteral(":/sprites/green/blink_%1.png").arg(num));
        m_framesRed[i]    = QPixmap(QStringLiteral(":/sprites/red/blink_%1.png").arg(num));
    }
    // 默认使用 grey 帧
    std::copy(std::begin(m_framesGrey), std::end(m_framesGrey), std::begin(m_frames));

    // 动画定时器：50ms 刷一次（光圈平滑 + 眨眼）
    connect(&m_frameTimer, &QTimer::timeout, this, [this]() {
        m_ringPhase += 0.08;   // 约 2.5s 一个呼吸周期
        if (m_ringPhase > 2 * M_PI) m_ringPhase -= 2 * M_PI;
        // 眨眼帧每 150ms 推进一帧（每 3 tick）
        static int tick = 0;
        if (++tick >= 3) { tick = 0; m_frameIdx = (m_frameIdx + 1) % 6; }
        update();
    });
    m_frameTimer.start(50);

    // ── 系统托盘图标（右键退出）──────────────────────────────
    m_tray = new QSystemTrayIcon(QIcon(QStringLiteral(":/moii_logo.png")), this);
    auto *trayMenu = new QMenu(this);
    trayMenu->addAction(QStringLiteral("退出"), qApp, &QApplication::quit);
    m_tray->setContextMenu(trayMenu);
    m_tray->setToolTip(QStringLiteral("小墨"));
    m_tray->show();

    // 托盘图标点击 → 显示 logo
    connect(m_tray, &QSystemTrayIcon::activated, this, [this](QSystemTrayIcon::ActivationReason reason) {
        if (reason == QSystemTrayIcon::Trigger || reason == QSystemTrayIcon::DoubleClick) {
            showPet();
        }
    });

    // 初始位置：右下角
    QRect sg = QApplication::primaryScreen()->availableGeometry();
    const int margin = 24;
    move(sg.right() - width() - margin, sg.bottom() - height() - margin);

    // ── 隐藏按钮（logo 左侧，始终显示）──────────────────────────
    m_hideBtn = new QWidget(nullptr);
    m_hideBtn->setWindowFlags(Qt::FramelessWindowHint | Qt::WindowStaysOnTopHint | Qt::Tool);
    m_hideBtn->setAttribute(Qt::WA_MacAlwaysShowToolWindow);
    m_hideBtn->setAttribute(Qt::WA_TranslucentBackground);
    m_hideBtn->setFixedSize(24, 24);
    m_hideBtn->setCursor(Qt::PointingHandCursor);
    m_hideBtn->setStyleSheet(
        "background: rgba(108, 63, 200, 180);"
        "border-radius: 12px;"
    );
    m_hideBtn->setToolTip(QStringLiteral("隐藏小墨"));
    m_hideBtn->installEventFilter(this);
    m_hideBtn->show();

    // ── 显示按钮（屏幕边缘小条，隐藏后出现）──────────────────────
    m_showBtn = new QWidget(nullptr);
    m_showBtn->setWindowFlags(Qt::FramelessWindowHint | Qt::WindowStaysOnTopHint | Qt::Tool);
    m_showBtn->setAttribute(Qt::WA_TranslucentBackground);
    m_showBtn->setFixedSize(20, 60);
    m_showBtn->setCursor(Qt::PointingHandCursor);
    m_showBtn->setStyleSheet(
        "background: qlineargradient(x1:0,y1:0,x2:1,y2:0,"
        "stop:0 rgba(140,90,230,180), stop:1 rgba(108,63,200,120));"
        "border-radius: 4px;"
    );
    m_showBtn->setToolTip(QStringLiteral("显示小墨"));
    m_showBtn->hide();
    m_showBtn->installEventFilter(this);

    // ── 聊天窗口（chatweb，加载 #/chat 路由）──────────────────
    int chatH = sg.height() * 2 / 3;
    m_chat = new WebChatWindow(this, 800, chatH);
    connect(m_chat, &WebChatWindow::dialogClosed, this, [this]() {
        m_chatVisible = false;
        m_lightState = QStringLiteral("grey");
        std::copy(std::begin(m_framesGrey), std::end(m_framesGrey), std::begin(m_frames));
        update();  // 光圈 + logo 恢复灰色
        // 退出对话模式，重新启动唤醒词监听（Vue 关窗前会 stopListening，需要恢复）
        QMetaObject::invokeMethod(m_kwsWorker, "stopDialogue", Qt::QueuedConnection);
        QMetaObject::invokeMethod(m_kwsWorker, "startListening", Qt::QueuedConnection);
        qDebug() << "[PetWidget] 聊天窗口关闭，KWS 回到唤醒词监听";
    });
    connect(m_chat, &WebChatWindow::actionTriggered, this, [this](const QString &action) {
        if (action == QStringLiteral("quit")) { QApplication::quit(); return; }
    });

    // Vue 请求自动关闭（对话超时，由 Vue 端 setTimeout 管理）
    connect(m_chat->bridge(), &ChatBridge::autoCloseRequested, this, [this]() {
        qDebug() << "[PetWidget] Vue 请求自动关闭聊天窗口";
        if (m_chatVisible && m_chat && !m_manualOpen) {
            m_chat->hideWithAnimation();
            m_chatVisible = false;
        }
    });

    // 启动时不展示聊天窗口，点击 logo 后再弹出

#ifdef Q_OS_WIN
    // 定时维护窗口层级
    auto *topmostTimer = new QTimer(this);
    connect(topmostTimer, &QTimer::timeout, this, [this]() {
        // 用户主动隐藏时（showBtn 可见）不强制拉出
        if (!isVisible() && !m_showBtn->isVisible()) show();
        HWND myHwnd = reinterpret_cast<HWND>(winId());

        // Logo 始终置顶
        SetWindowPos(myHwnd, HWND_TOPMOST,
                     0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE);

        // 聊天窗口：有全屏应用时降级，否则置顶
        HWND chatHwnd = (m_chatVisible && m_chat)
                        ? reinterpret_cast<HWND>(m_chat->winId()) : nullptr;
        if (chatHwnd) {
            HWND insertAfter = hasFullscreenApp(myHwnd, chatHwnd)
                               ? HWND_NOTOPMOST : HWND_TOPMOST;
            SetWindowPos(chatHwnd, insertAfter,
                         0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE);
        }
    });
    topmostTimer->start(1000);
#endif

    // ESC 全局快捷键：关闭聊天窗口
    auto *escShortcut = new QShortcut(Qt::Key_Escape, this);
    escShortcut->setContext(Qt::ApplicationShortcut);
    connect(escShortcut, &QShortcut::activated, this, [this]() {
        if (m_chatVisible && m_chat) {
            m_chat->hideWithAnimation();
            m_chatVisible = false;
        }
    });

    // ── 读取 voiceMode 配置（首次启动弹窗选择）─────────────────
    {
        QStringList cfgPaths;
        cfgPaths << QCoreApplication::applicationDirPath() + QStringLiteral("/config.json")
                 << QCoreApplication::applicationDirPath() + QStringLiteral("/../Resources/config.json");
        QString cfgPath;
        QJsonObject obj = {};
        for (const QString &p : cfgPaths) {
            QFile f(p);
            if (f.open(QIODevice::ReadOnly)) {
                obj = QJsonDocument::fromJson(f.readAll()).object();
                cfgPath = p;
                break;
            }
        }

        if (!cfgPath.isEmpty() && !obj.value("voiceModeSelected").toBool(false)) {
            // 首次启动：弹窗让用户选择语音模式
            QMessageBox msgBox;
            msgBox.setWindowTitle(QStringLiteral("语音模式选择"));
            msgBox.setText(QStringLiteral("请选择语音识别模式："));
            msgBox.setIcon(QMessageBox::Question);
            QPushButton *localBtn  = msgBox.addButton(QStringLiteral("本地模型"), QMessageBox::AcceptRole);
            QPushButton *xunfeiBtn = msgBox.addButton(QStringLiteral("讯飞模型"), QMessageBox::AcceptRole);
            msgBox.exec();

            if (msgBox.clickedButton() == xunfeiBtn) {
                m_voiceMode = 2;
            } else {
                m_voiceMode = 1;
            }

            // 写回 config.json
            obj["voiceMode"] = m_voiceMode;
            obj["voiceModeSelected"] = true;
            QFile out(cfgPath);
            if (out.open(QIODevice::WriteOnly | QIODevice::Truncate)) {
                out.write(QJsonDocument(obj).toJson(QJsonDocument::Indented));
                out.close();
            }
            qDebug() << "[PetWidget] 用户选择 voiceMode =" << m_voiceMode;
        } else {
            m_voiceMode = obj.value("voiceMode").toInt(1);
            qDebug() << "[PetWidget] voiceMode =" << m_voiceMode << "from" << cfgPath;
        }
    }

    // ── 唤醒词监听（sherpa-onnx，后台线程）─────────────────────────
    // kwsModel: 1=kws（14M小模型）, 2=kws2（中模型）, 3=kws3（xlarge大模型）
    int kwsModel = 1;
    {
        QStringList cfgPaths;
        cfgPaths << QCoreApplication::applicationDirPath() + QStringLiteral("/config.json")
                 << QCoreApplication::applicationDirPath() + QStringLiteral("/../Resources/config.json");
        for (const QString &p : cfgPaths) {
            QFile f(p);
            if (f.open(QIODevice::ReadOnly)) {
                QJsonObject obj = QJsonDocument::fromJson(f.readAll()).object();
                kwsModel = obj.value("kwsModel").toInt(1);
                break;
            }
        }
    }
    QString kwsSuffix = kwsModel == 3 ? QStringLiteral("/kws3")
                      : kwsModel == 2 ? QStringLiteral("/kws2")
                      : QStringLiteral("/kws");
    QString modelDir = QCoreApplication::applicationDirPath() + kwsSuffix;
    qDebug() << "[PetWidget] kwsModel =" << kwsModel << "modelDir =" << modelDir;
    m_kwsWorker = new KwsWorker(modelDir, KWS_WAKE_WORD);

    // 读取 aecEnabled 配置（默认 false，仅 Windows 生效）
    {
        QStringList cfgPaths;
        cfgPaths << QCoreApplication::applicationDirPath() + QStringLiteral("/config.json")
                 << QCoreApplication::applicationDirPath() + QStringLiteral("/../Resources/config.json");
        for (const QString &p : cfgPaths) {
            QFile f(p);
            if (f.open(QIODevice::ReadOnly)) {
                QJsonObject obj = QJsonDocument::fromJson(f.readAll()).object();
                m_aecEnabled = obj.value("aecEnabled").toBool(false);
                m_kwsWorker->setAecEnabled(m_aecEnabled);
                break;
            }
        }
    }

    m_kwsThread = new QThread(this);
    m_kwsWorker->moveToThread(m_kwsThread);

    // 线程启动 → 始终开始唤醒词监听（两种 voiceMode 都需要检测"小墨"）
    connect(m_kwsThread, &QThread::started, m_kwsWorker, &KwsWorker::startListening);

    // 检测到唤醒词 → 弹出聊天窗口
    connect(m_kwsWorker, &KwsWorker::keywordDetected, this, [this]() {
        qDebug() << "[PetWidget] 唤醒词触发 (voiceMode=" << m_voiceMode << ")";
        m_manualOpen = false;
        if (!m_chatVisible) {
            QRect sg = QApplication::primaryScreen()->availableGeometry();
            int chatX = sg.left() + (sg.width()  - m_chat->width())  / 2;
            int chatY = sg.top()  + (sg.height() - m_chat->height()) / 2;
            m_chat->showAt(QPoint(chatX, chatY));
            m_chatVisible = true;
        }
        m_chat->bridge()->pushToJS(QStringLiteral("wakeUp"), KWS_WAKE_WORD);
        // voiceMode=1：唤醒后进入对话模式（唤醒词文本已发给服务端，先不超时，等回复播完后再计时）
        if (m_voiceMode == 1) {
            QMetaObject::invokeMethod(m_kwsWorker, "startDialogue",
                                      Qt::QueuedConnection, Q_ARG(bool, false));
        }
        // voiceMode=2：不启动 KWS 对话超时，由 Vue 端 setTimeout 管理
    });

    // 对话模式下检测到用户开始说话 → 推送给 Vue（触发蓝灯）
    connect(m_kwsWorker, &KwsWorker::speechStarted, this, [this]() {
        qDebug() << "[PetWidget] 用户开始说话";
        if (m_chatVisible) {
            m_chat->bridge()->pushToJS(QStringLiteral("speechStarted"), QString());
        }
    });

    // 对话模式下识别完一句话 → 仅在聊天窗口打开时推送给 Vue
    connect(m_kwsWorker, &KwsWorker::asrTextReady, this, [this](const QString &text) {
        qDebug() << "[PetWidget] ASR 文本 →" << text;
        if (m_chatVisible) {
            m_chat->bridge()->pushToJS(QStringLiteral("asrText"), text);
        } else {
            qDebug() << "[PetWidget] 聊天窗口未打开，忽略 ASR 文本";
        }
    });

    // Vue 录音结束（type:3）→ 仅唤醒词模式才会触发
    connect(m_chat->bridge(), &ChatBridge::recordingEnded, this, [this]() {
        qDebug() << "[PetWidget] 对话结束，回到唤醒词监听";
        QMetaObject::invokeMethod(m_kwsWorker, "stopDialogue", Qt::QueuedConnection);
    });

    // Vue 请求暂停/恢复 KWS（type:4）
    connect(m_chat->bridge(), &ChatBridge::kwsPauseRequested, this, [this](bool pause) {
        // AEC 启用时（voiceMode=1），TTS 播放期间无需关麦，系统 AEC 已处理回声
        if (m_aecEnabled && m_voiceMode == 1) {
            if (!pause) {
                // TTS 播完，重启对话超时（等待用户下一句话）
                qDebug() << "[PetWidget] AEC 模式：TTS 播完，重启对话超时";
                QMetaObject::invokeMethod(m_kwsWorker, "startDialogue",
                                          Qt::QueuedConnection, Q_ARG(bool, true));
            } else {
                // TTS 开始播放，停止对话超时计时器（防止播放中途触发关闭）
                qDebug() << "[PetWidget] AEC 模式：TTS 播放中，暂停对话超时";
                QMetaObject::invokeMethod(m_kwsWorker, "startDialogue",
                                          Qt::QueuedConnection, Q_ARG(bool, false));
            }
            return;
        }

        if (m_voiceMode == 1) {
            // 本地模型模式（AEC 未启用）：暂停/恢复监听防 TTS 回声
            if (pause) {
                qDebug() << "[PetWidget] voiceMode=1: 暂停 KWS 监听";
                QMetaObject::invokeMethod(m_kwsWorker, "stopListening", Qt::QueuedConnection);
            } else {
                qDebug() << "[PetWidget] voiceMode=1: 恢复 KWS 监听 + 重启对话超时";
                QMetaObject::invokeMethod(m_kwsWorker, "startListening", Qt::QueuedConnection);
                QMetaObject::invokeMethod(m_kwsWorker, "startDialogue",
                                          Qt::QueuedConnection, Q_ARG(bool, true));
            }
        } else {
            // 讯飞模式：仅用于 TTS 播放防回声（暂停/恢复唤醒词监听）
            if (pause) {
                qDebug() << "[PetWidget] voiceMode=2: 暂停 KWS";
                QMetaObject::invokeMethod(m_kwsWorker, "stopListening", Qt::QueuedConnection);
            } else {
                qDebug() << "[PetWidget] voiceMode=2: 恢复 KWS";
                QMetaObject::invokeMethod(m_kwsWorker, "startListening", Qt::QueuedConnection);
            }
        }
    });

    // 讯飞连接失败 → Vue 通知切换 voiceMode，回退到本地模型
    connect(m_chat->bridge(), &ChatBridge::voiceModeChanged, this, [this](int mode) {
        qDebug() << "[PetWidget] voiceMode 切换:" << m_voiceMode << "→" << mode;
        m_voiceMode = mode;
        if (mode == 1 && m_chatVisible) {
            // 回退到本地模型：视为语音会话，允许自动关闭
            m_manualOpen = false;
            // 先恢复麦克风监听，再进入对话模式
            // （之前 voiceMode=2 点击麦克风时已 stopListening，m_running=false，
            //   必须先 startListening 才能让 startDialogue 生效）
            QMetaObject::invokeMethod(m_kwsWorker, "startListening", Qt::QueuedConnection);
            QMetaObject::invokeMethod(m_kwsWorker, "startDialogue",
                                      Qt::QueuedConnection, Q_ARG(bool, true));
        }
    });

    // 5 灯 UI 状态变更 → 切换桌宠光圈颜色 + logo 颜色
    connect(m_chat->bridge(), &ChatBridge::lightStateChanged, this, [this](const QString &state) {
        qDebug() << "[PetWidget] lightState:" << state;
        m_lightState = state;
        // 切换帧集
        const QPixmap *src = m_framesGrey;
        if (state == QLatin1String("blue"))        src = m_framesBlue;
        else if (state == QLatin1String("yellow")) src = m_framesYellow;
        else if (state == QLatin1String("green"))  src = m_framesGreen;
        else if (state == QLatin1String("red"))    src = m_framesRed;
        std::copy(src, src + 6, std::begin(m_frames));
        update();
    });

    // 对话模式超时无语音 → 关闭聊天窗口，回到唤醒词监听
    connect(m_kwsWorker, &KwsWorker::dialogueTimeout, this, [this]() {
        qDebug() << "[PetWidget] 对话超时，自动关闭聊天窗口";
        if (m_chatVisible && m_chat) {
            m_chat->hideWithAnimation();
            m_chatVisible = false;
        }
    });

    m_kwsThread->start();
}

void PetWidget::paintEvent(QPaintEvent *)
{
    QPainter p(this);
    p.setRenderHint(QPainter::Antialiasing);
    p.setRenderHint(QPainter::SmoothPixmapTransform);

    const int cx = width()  / 2;
    const int cy = height() / 2;

    // ── 白圆半径 ─────────────────────
    const int circleR = cx - 15;   // 130px widget → 白圆直径 100px

    // ── 5 灯光圈颜色 ──────────────────────────────────────
    // grey=灰(默认紫), blue=蓝, yellow=黄, green=绿, red=红
    QColor ringOuter, ringMid, ringCore;
    if (m_lightState == QLatin1String("blue")) {
        ringOuter = QColor(59, 130, 246);   // #3b82f6
        ringMid   = QColor(96, 165, 250);
        ringCore  = QColor(147, 197, 253);
    } else if (m_lightState == QLatin1String("yellow")) {
        ringOuter = QColor(234, 179, 8);    // #eab308
        ringMid   = QColor(250, 204, 21);
        ringCore  = QColor(253, 224, 71);
    } else if (m_lightState == QLatin1String("green")) {
        ringOuter = QColor(34, 197, 94);    // #22c55e
        ringMid   = QColor(74, 222, 128);
        ringCore  = QColor(134, 239, 172);
    } else if (m_lightState == QLatin1String("red")) {
        ringOuter = QColor(239, 68, 68);    // #ef4444
        ringMid   = QColor(248, 113, 113);
        ringCore  = QColor(252, 165, 165);
    } else {
        // grey / 默认：灰色
        ringOuter = QColor(120, 120, 120);
        ringMid   = QColor(150, 150, 150);
        ringCore  = QColor(180, 180, 180);
    }

    const qreal breathe = qSin(m_ringPhase);              // -1 ~ 1
    const qreal ringBase = circleR + 5 + breathe * 3;    // 基础半径随呼吸脉动

    p.setBrush(Qt::NoBrush);

    // 最外层：最淡、最宽（营造大范围光晕）
    ringOuter.setAlpha(int(25 + breathe * 15));
    p.setPen(QPen(ringOuter, 10));
    p.drawEllipse(QPointF(cx, cy), ringBase + 5, ringBase + 5);

    // 中间层
    ringMid.setAlpha(int(70 + breathe * 40));
    p.setPen(QPen(ringMid, 5));
    p.drawEllipse(QPointF(cx, cy), ringBase + 2, ringBase + 2);

    // 核心光圈：最亮、最细
    ringCore.setAlpha(int(200 + breathe * 55));
    p.setPen(QPen(ringCore, 2));
    p.drawEllipse(QPointF(cx, cy), ringBase, ringBase);
    p.setPen(Qt::NoPen);
    p.setBrush(Qt::white);
    p.drawEllipse(QPointF(cx, cy), circleR, circleR);

    // ── Logo 眨眼帧（裁切到白圆内，四角不溢出）────────────
    const QPixmap &frame = m_frames[m_frameIdx];
    if (!frame.isNull()) {
        QPainterPath clipPath;
        clipPath.addEllipse(QPointF(cx, cy), circleR, circleR);
        p.setClipPath(clipPath);

        const int logoSize = circleR * 2 * 70 / 100;
        QPixmap scaled = frame.scaled(logoSize, logoSize,
                                      Qt::KeepAspectRatio, Qt::SmoothTransformation);
        p.drawPixmap(cx - scaled.width() / 2, cy - scaled.height() / 2, scaled);

        p.setClipping(false);
    }
}

void PetWidget::mousePressEvent(QMouseEvent *event)
{
    if (event->button() == Qt::LeftButton) {
        m_dragging   = true;
        m_wasDragged = false;
        m_dragOffset = event->pos();
    }
}

void PetWidget::mouseMoveEvent(QMouseEvent *event)
{
    if (m_dragging) {
        QPoint newPos = event->globalPosition().toPoint() - m_dragOffset;
        QRect sg = QApplication::primaryScreen()->availableGeometry();
        newPos.setX(qBound(sg.left(), newPos.x(), sg.right()  - width()));
        newPos.setY(qBound(sg.top(),  newPos.y(), sg.bottom() - height()));
        move(newPos);
        m_wasDragged = true;
    }
}

void PetWidget::mouseReleaseEvent(QMouseEvent *event)
{
    if (event->button() == Qt::LeftButton) {
        m_dragging = false;
        if (!m_wasDragged) {
            toggleChat();
        }
    }
}

void PetWidget::contextMenuEvent(QContextMenuEvent *event)
{
    event->ignore();
}

void PetWidget::toggleChat()
{
    if (m_chatVisible && m_chat) {
        m_chat->hideWithAnimation();
        m_chatVisible = false;
        return;
    }

    // 聊天窗口居中展示
    QRect sg = QApplication::primaryScreen()->availableGeometry();
    int chatX = sg.left() + (sg.width()  - m_chat->width())  / 2;
    int chatY = sg.top()  + (sg.height() - m_chat->height()) / 2;
    m_chat->showAt(QPoint(chatX, chatY));
    m_chatVisible = true;
    m_manualOpen  = true;
    // 手动打开，通知 Vue
    m_chat->bridge()->pushToJS(QStringLiteral("wakeUp"), QStringLiteral("click"));
    // voiceMode=1 需要进入对话模式（不设超时）
    if (m_voiceMode == 1) {
        QMetaObject::invokeMethod(m_kwsWorker, "startDialogue",
                                  Qt::QueuedConnection, Q_ARG(bool, false));
    }
}

// ── 隐藏按钮位置同步（贴在 logo 左侧）──────────────────────
static void syncHideBtnPos(QWidget *pet, QWidget *hideBtn)
{
    if (!hideBtn) return;
    // 隐藏按钮在 logo 左边 8px，垂直居中
    int x = pet->x() - hideBtn->width() - 8;
    int y = pet->y() + (pet->height() - hideBtn->height()) / 2;
    hideBtn->move(x, y);
}

void PetWidget::moveEvent(QMoveEvent *event)
{
    QWidget::moveEvent(event);
    syncHideBtnPos(this, m_hideBtn);
}

void PetWidget::showEvent(QShowEvent *event)
{
    QWidget::showEvent(event);
    syncHideBtnPos(this, m_hideBtn);
    if (m_hideBtn) m_hideBtn->show();
}

// ── 隐藏 Logo：记住位置，隐藏自身和隐藏按钮，在屏幕右边缘显示小条 ──
void PetWidget::hidePet()
{
    m_savedPos = pos();
    hide();
    if (m_hideBtn) m_hideBtn->hide();

    // 显示按钮放在屏幕右边缘中间
    QRect sg = QApplication::primaryScreen()->availableGeometry();
    m_showBtn->move(sg.right() - m_showBtn->width(), sg.top() + sg.height() / 2 - m_showBtn->height() / 2);
    m_showBtn->show();
    m_showBtn->raise();

    qDebug() << "[PetWidget] 已隐藏，位置保存:" << m_savedPos;
}

// ── 显示 Logo：恢复到原位置，隐藏小条 ──────────────────────
void PetWidget::showPet()
{
    m_showBtn->hide();

    if (!m_savedPos.isNull()) {
        move(m_savedPos);
    }
    show();
    raise();
    // hideBtn 会在 showEvent 中自动显示和同步位置

    qDebug() << "[PetWidget] 已显示，恢复位置:" << m_savedPos;
}

// ── 事件过滤器：处理隐藏/显示按钮的点击 ────────────────────
bool PetWidget::eventFilter(QObject *obj, QEvent *event)
{
    if (obj == m_hideBtn && event->type() == QEvent::MouseButtonRelease) {
        hidePet();
        return true;
    }
    if (obj == m_showBtn && event->type() == QEvent::MouseButtonRelease) {
        showPet();
        return true;
    }
    return QWidget::eventFilter(obj, event);
}

