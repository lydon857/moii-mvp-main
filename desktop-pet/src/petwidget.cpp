#include "petwidget.h"
#include "webchatwindow.h"

#include <QPainter>
#include <QPainterPath>
#include <QMouseEvent>
#include <QContextMenuEvent>
#include <QScreen>
#include <QApplication>
#include <QtMath>

#ifdef Q_OS_WIN
#include <windows.h>
#endif

PetWidget::PetWidget(QWidget *parent)
    : QWidget(parent)
{
    setWindowFlags(Qt::FramelessWindowHint | Qt::WindowStaysOnTopHint | Qt::Tool);
    setAttribute(Qt::WA_TranslucentBackground);
    setAttribute(Qt::WA_MacAlwaysShowToolWindow);
    setFixedSize(120, 120);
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

    // 停靠右下角
    QRect sg = QApplication::primaryScreen()->availableGeometry();
    move(sg.right() - width() - 24, sg.bottom() - height() - 24);

    // 提前初始化聊天窗口，启动时即开始加载 Vue 页面，避免首次点击延迟
    m_chat = new WebChatWindow(this);
    connect(m_chat, &WebChatWindow::dialogClosed, this, [this]() {
        m_chatVisible = false;
    });
    connect(m_chat, &WebChatWindow::actionTriggered, this, [](const QString &action) {
        if (action == QStringLiteral("quit")) QApplication::quit();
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
}

void PetWidget::paintEvent(QPaintEvent *)
{
    QPainter p(this);
    p.setRenderHint(QPainter::Antialiasing);
    p.setRenderHint(QPainter::SmoothPixmapTransform);

    const int cx = width()  / 2;
    const int cy = height() / 2;

    // ── 紫色呼吸光圈 ──────────────────────────────────────
    // 光圈半径随相位微微脉动，透明度也随之变化
    const qreal breathe   = qSin(m_ringPhase);           // -1 ~ 1
    const qreal ringR     = cx - 4 + breathe * 2.0;      // 半径脉动 ±2px
    const int   ringAlpha = int(160 + breathe * 60);     // 透明度 100~220
    const int   ringWidth = int(3 + breathe * 1.0);      // 线宽 2~4px

    QColor ringColor(108, 63, 200, ringAlpha);
    p.setPen(QPen(ringColor, ringWidth));
    p.setBrush(Qt::NoBrush);
    p.drawEllipse(QPointF(cx, cy), ringR, ringR);

    // ── 白色圆形背景 ──────────────────────────────────────
    const int circleR = cx - 10;   // 白圆半径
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

void PetWidget::toggleChat()
{
    if (m_chatVisible && m_chat) {
        m_chat->hideWithAnimation();
        m_chatVisible = false;
        return;
    }

    m_chat->showAt(pos());
    m_chatVisible = true;
}
