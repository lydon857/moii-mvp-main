#include "petwidget.h"
#include "webchatwindow.h"
#include "kwsworker.h"

#include <QPainter>
#include <QPainterPath>
#include <QMouseEvent>
#include <QContextMenuEvent>
#include <QScreen>
#include <QApplication>
#include <QtMath>
#include <QShortcut>
#include <QCoreApplication>

#ifdef Q_OS_WIN
#include <windows.h>
#endif

PetWidget::PetWidget(QWidget *parent)
    : QWidget(parent)
{
    setWindowFlags(Qt::FramelessWindowHint | Qt::WindowStaysOnTopHint | Qt::Tool);
    setAttribute(Qt::WA_TranslucentBackground);
    setAttribute(Qt::WA_MacAlwaysShowToolWindow);
    setFixedSize(240, 240);
    setCursor(Qt::PointingHandCursor);

    for (int i = 0; i < 6; ++i)
        m_frames[i] = QPixmap(QStringLiteral(":/sprites/blink_%1.png").arg(i, 3, 10, QChar('0')));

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

    // 右键菜单
    m_menu = new QMenu(this);
    m_menu->addAction(QStringLiteral("退出"), qApp, &QApplication::quit);

    // 初始位置：logo 在 web 窗口上方 20px，右侧对齐
    // web: 240×480，右下角留 24px margin
    QRect sg = QApplication::primaryScreen()->availableGeometry();
    const int margin = 24;
    const int webW = 240, webH = 300;
    int webX = sg.right()  - webW - margin;
    int webY = sg.bottom() - webH - margin;
    move(webX, webY - height() - 20);

    // ── 语音窗口（主窗口，logo 下方，默认展示）── 240×300
    m_chat = new WebChatWindow(this, 240, 300, QString(), QString(), true);
    connect(m_chat, &WebChatWindow::dialogClosed, this, [this]() {
        m_chatVisible = false;
    });
    connect(m_chat, &WebChatWindow::actionTriggered, this, [this](const QString &action) {
        if (action == QStringLiteral("quit")) { QApplication::quit(); return; }
    });
    connect(m_chat->bridge(), &ChatBridge::modeSwitched, this, [this](const QString &status, int height) {
        if (status == QStringLiteral("keyboard")) {
            if (height > 0) m_textChat->resizeHeight(height);
            toggleTextChat();
        }
    });

    // 启动时直接展示语音窗口
    {
        QRect sg2 = QApplication::primaryScreen()->availableGeometry();
        int webX2 = sg2.right()  - m_chat->width()  - 24;
        int webY2 = sg2.bottom() - m_chat->height() - 24;
        m_chat->showAt(QPoint(webX2, webY2));
        m_chatVisible = true;
    }

    // ── 文字输入窗口（键盘按钮弹出）──────────────────────────
    // 文字窗口不需要自己起 server，直接加载语音 server 的 /#/chat 路由
    m_textChat = new WebChatWindow(this, 800, QApplication::primaryScreen()->availableGeometry().height() * 2 / 3);
    m_textChat->loadDirectUrl(m_chat->serverUrl() + QStringLiteral("#/chat"));
    connect(m_textChat, &WebChatWindow::dialogClosed, this, [this]() {
        m_textChatVisible = false;
    });

#ifdef Q_OS_WIN
    // 定时重置 HWND_TOPMOST，并在窗口被隐藏时重新显示
    // SWP_NOACTIVATE 确保不抢夺输入焦点
    auto *topmostTimer = new QTimer(this);
    connect(topmostTimer, &QTimer::timeout, this, [this]() {
        if (!isVisible()) show();
        SetWindowPos(reinterpret_cast<HWND>(winId()), HWND_TOPMOST,
                     0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE);
    });
    topmostTimer->start(1000);
#endif

    // ESC 全局快捷键：关闭所有已展示的 web 窗口
    auto *escShortcut = new QShortcut(Qt::Key_Escape, this);
    escShortcut->setContext(Qt::ApplicationShortcut);
    connect(escShortcut, &QShortcut::activated, this, [this]() {
        if (m_textChatVisible && m_textChat) {
            m_textChat->hideWithAnimation();
            m_textChatVisible = false;
        }
    });

    // ── 唤醒词监听（sherpa-onnx，后台线程）─────────────────────────
    QString modelDir = QCoreApplication::applicationDirPath() + QStringLiteral("/kws");
    m_kwsWorker = new KwsWorker(modelDir, QStringLiteral("小八"));
    m_kwsThread = new QThread(this);
    m_kwsWorker->moveToThread(m_kwsThread);

    // 线程启动 → 开始监听
    connect(m_kwsThread, &QThread::started, m_kwsWorker, &KwsWorker::startListening);

    // 检测到唤醒词 → 弹出聊天窗口 + alert 提示
    connect(m_kwsWorker, &KwsWorker::keywordDetected, this, [this]() {
        qDebug() << "[PetWidget] 唤醒词触发";
        if (!m_chatVisible) {
            QRect sg = QApplication::primaryScreen()->availableGeometry();
            int webX = sg.right()  - m_chat->width()  - 24;
            int webY = sg.bottom() - m_chat->height() - 24;
            m_chat->showAt(QPoint(webX, webY));
            m_chatVisible = true;
        }
        // 在 WebView 里弹 alert，方便验证唤醒词是否生效
        m_chat->page()->runJavaScript(
            QStringLiteral("alert('唤醒词触发：小八')")
        );
    });

    // Vue 录音结束（type:3）→ 重新开始监听唤醒词
    connect(m_chat->bridge(), &ChatBridge::recordingEnded, this, [this]() {
        qDebug() << "[PetWidget] 录音结束，重新监听唤醒词";
        QMetaObject::invokeMethod(m_kwsWorker, "startListening", Qt::QueuedConnection);
    });

    // KWS 实时识别文本 → 推送到 Vue 前端展示
    connect(m_kwsWorker, &KwsWorker::textRecognized, this, [this](const QString &text) {
        emit m_chat->bridge()->pushToJS(QStringLiteral("asrText"), text);
    });

    // ── 前端录音 → sherpa-onnx 识别 → 返回文字给前端 ──────────────
    // 语音窗口发来的录音
    connect(m_chat->bridge(), &ChatBridge::audioDataReceived, this, [this](const QByteArray &pcm) {
        QMetaObject::invokeMethod(m_kwsWorker, "recognizeAudio", Qt::QueuedConnection,
                                  Q_ARG(QByteArray, pcm));
    });
    // 文字窗口发来的录音
    connect(m_textChat->bridge(), &ChatBridge::audioDataReceived, this, [this](const QByteArray &pcm) {
        QMetaObject::invokeMethod(m_kwsWorker, "recognizeAudio", Qt::QueuedConnection,
                                  Q_ARG(QByteArray, pcm));
    });
    // 识别结果返回给前端
    connect(m_kwsWorker, &KwsWorker::audioRecognized, this, [this](const QString &text) {
        emit m_chat->bridge()->pushToJS(QStringLiteral("asrResult"), text);
        emit m_textChat->bridge()->pushToJS(QStringLiteral("asrResult"), text);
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

    // ── 白圆半径（缩小让光圈有足够空间）─────────────────────
    const int circleR = cx - 28;   // 240px widget → 白圆直径 184px

    // ── 紫色多层发光光圈 ──────────────────────────────────
    const qreal breathe = qSin(m_ringPhase);              // -1 ~ 1
    const qreal ringBase = circleR + 10 + breathe * 5;   // 基础半径随呼吸脉动

    p.setBrush(Qt::NoBrush);

    // 最外层：最淡、最宽（营造大范围光晕）
    p.setPen(QPen(QColor(108, 63, 200, int(25 + breathe * 15)), 18));
    p.drawEllipse(QPointF(cx, cy), ringBase + 10, ringBase + 10);

    // 中间层
    p.setPen(QPen(QColor(120, 70, 215, int(70 + breathe * 40)), 10));
    p.drawEllipse(QPointF(cx, cy), ringBase + 4, ringBase + 4);

    // 核心光圈：最亮、最细
    p.setPen(QPen(QColor(140, 90, 230, int(200 + breathe * 55)), 4));
    p.drawEllipse(QPointF(cx, cy), ringBase, ringBase);
    p.setPen(Qt::NoPen);
    p.setBrush(Qt::white);
    p.drawEllipse(QPointF(cx, cy), circleR, circleR);

    // ── Logo 眨眼帧（裁切到白圆内，四角不溢出）────────────
    const QPixmap &frame = m_frames[m_frameIdx];
    if (!frame.isNull()) {
        // 将后续绘制裁切到白圆区域
        QPainterPath clipPath;
        clipPath.addEllipse(QPointF(cx, cy), circleR, circleR);
        p.setClipPath(clipPath);

        const int logoSize = circleR * 2 * 70 / 100;
        QPixmap scaled = frame.scaled(logoSize, logoSize,
                                      Qt::KeepAspectRatio, Qt::SmoothTransformation);
        p.drawPixmap(cx - scaled.width() / 2, cy - scaled.height() / 2, scaled);

        p.setClipping(false);   // 恢复，不影响后续绘制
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
        // 限制在屏幕范围内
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
            toggleChat();   // 短距离点击 → 开关聊天窗口
        }
    }
}

void PetWidget::contextMenuEvent(QContextMenuEvent *event)
{
    m_menu->exec(event->globalPos());
}

void PetWidget::toggleTextChat()
{
    if (!m_textChat) return;
    if (m_textChatVisible) {
        m_textChat->hideWithAnimation();
        m_textChatVisible = false;
        return;
    }
    // 文字窗口居中展示
    QRect sg = QApplication::primaryScreen()->availableGeometry();
    int textX = sg.left() + (sg.width()  - m_textChat->width())  / 2;
    int textY = sg.top()  + (sg.height() - m_textChat->height()) / 2;
    m_textChat->showAt(QPoint(textX, textY));
    m_textChatVisible = true;
}

void PetWidget::toggleChat()
{
    if (m_chatVisible && m_chat) {
        m_chat->hideWithAnimation();
        m_chatVisible = false;
        return;
    }

    // web 窗口固定在右下角，与 logo 左对齐
    QRect sg = QApplication::primaryScreen()->availableGeometry();
    const int margin = 24;
    int webX = sg.right()  - m_chat->width()  - margin;
    int webY = sg.bottom() - m_chat->height() - margin;
    m_chat->showAt(QPoint(webX, webY));
    m_chatVisible = true;
}
