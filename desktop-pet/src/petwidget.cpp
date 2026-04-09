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

    // 加载 idle 动画帧
    for (int i = 0; i < 6; ++i) {
        m_frames[i].load(QString(":/sprites/idle_%1.png")
                         .arg(i, 3, 10, QChar('0')));
    }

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
    p.setRenderHint(QPainter::SmoothPixmapTransform);

    const QPixmap &frame = m_frames[m_frameIdx];
    if (!frame.isNull()) {
        // 居中绘制，保持比例
        QPixmap scaled = frame.scaled(size(),
                                      Qt::KeepAspectRatio,
                                      Qt::SmoothTransformation);
        int ox = (width()  - scaled.width())  / 2;
        int oy = (height() - scaled.height()) / 2;
        p.drawPixmap(ox, oy, scaled);
    } else {
        // 没有图片时画一个蓝色圆形占位
        p.setPen(Qt::NoPen);
        p.setBrush(QColor(70, 100, 235, 200));
        p.drawEllipse(rect().adjusted(10, 10, -10, -10));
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
