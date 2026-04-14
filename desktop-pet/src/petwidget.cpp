#include "petwidget.h"
#include "webchatwindow.h"

#include <QPainter>
#include <QMouseEvent>
#include <QContextMenuEvent>
#include <QScreen>
#include <QApplication>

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

    // 动画定时器：150ms 一帧
    connect(&m_frameTimer, &QTimer::timeout, this, [this]() {
        m_frameIdx = (m_frameIdx + 1) % 6;
        update();
    });
    m_frameTimer.start(150);

    // 右键菜单
    m_menu = new QMenu(this);
    m_menu->addAction(QStringLiteral("退出"), qApp, &QApplication::quit);

    // 停靠右下角
    QRect sg = QApplication::primaryScreen()->availableGeometry();
    move(sg.right() - width() - 24, sg.bottom() - height() - 24);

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
    p.setPen(Qt::NoPen);

    // ── 背景：深蓝灰圆角矩形 ──
    const QColor bgColor(75, 91, 107);
    const int pad = 8;
    const int bodyW = width()  - 2 * pad;
    const int bodyH = height() - 2 * pad;
    p.setBrush(bgColor);
    p.drawRoundedRect(pad, pad, bodyW, bodyH, 20, 20);

    // ── 眨眼动画参数 ──
    // 帧 0-3：眼睛完全睁开
    // 帧 4  ：眼睛半闭（过渡）
    // 帧 5  ：眼睛闭合（一条横线）
    const int eyeW   = 20;
    const int eyeMaxH = 44;
    const int eyeR   = eyeW / 2;   // 胶囊短边半径
    const int centerX = width() / 2;
    const int centerY = height() / 2 - 2;
    const int eyeGap  = 14;        // 两眼间距
    const int leftX   = centerX - eyeGap / 2 - eyeW;
    const int rightX  = centerX + eyeGap / 2;

    p.setBrush(Qt::white);

    if (m_frameIdx <= 3) {
        // 完全睁眼：两个胶囊形（与 MOII logo 的 OO 一致）
        const int eyeY = centerY - eyeMaxH / 2;
        p.drawRoundedRect(leftX,  eyeY, eyeW, eyeMaxH, eyeR, eyeR);
        p.drawRoundedRect(rightX, eyeY, eyeW, eyeMaxH, eyeR, eyeR);
    } else if (m_frameIdx == 4) {
        // 半闭：高度缩短到 1/3，保持垂直居中
        const int eyeH = eyeMaxH / 3;
        const int eyeY = centerY - eyeH / 2;
        p.drawRoundedRect(leftX,  eyeY, eyeW, eyeH, eyeR, eyeR);
        p.drawRoundedRect(rightX, eyeY, eyeW, eyeH, eyeR, eyeR);
    } else {
        // 完全闭眼：两条短横线（dash）
        const int dashH = 5;
        const int dashY = centerY - dashH / 2;
        p.drawRoundedRect(leftX,  dashY, eyeW, dashH, 2, 2);
        p.drawRoundedRect(rightX, dashY, eyeW, dashH, 2, 2);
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

    if (!m_chat) {
        m_chat = new WebChatWindow(this);
        connect(m_chat, &WebChatWindow::dialogClosed, this, [this]() {
            m_chatVisible = false;
        });
        connect(m_chat, &WebChatWindow::actionTriggered, this, [](const QString &action) {
            if (action == QStringLiteral("quit")) QApplication::quit();
        });
    }

    m_chat->showAt(pos());
    m_chatVisible = true;
}
