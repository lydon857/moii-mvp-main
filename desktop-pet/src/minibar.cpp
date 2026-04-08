#include "minibar.h"
#include <QPainter>
#include <QPainterPath>
#include <QMouseEvent>
#include <QScreen>
#include <QApplication>
#include <QLinearGradient>

static const QColor kBarBg(20, 22, 30, 200);
static const QColor kBarBgHover(20, 22, 30, 240);
static const QColor kText(238, 240, 248);
static const QColor kTextDim(125, 132, 158);
static const QColor kGreen(50, 215, 150);
static const QColor kYellow(255, 210, 60);
static const QColor kRed(255, 85, 100);
static const QColor kAccent(100, 130, 255);

MiniBar::MiniBar(QWidget *parent)
    : QWidget(parent)
{
    setWindowFlags(Qt::FramelessWindowHint
                   | Qt::WindowStaysOnTopHint
                   | Qt::Tool);
    setAttribute(Qt::WA_TranslucentBackground);
    setAttribute(Qt::WA_ShowWithoutActivating);
    setFixedSize(260, 40);
    setCursor(Qt::PointingHandCursor);

    // Position top-right
    QScreen *screen = QApplication::primaryScreen();
    QRect sg = screen->availableGeometry();
    move(sg.right() - width() - 20, sg.top() + 12);

    // Fade animation for hover
    m_fadeAnim = new QPropertyAnimation(this, "opacity", this);
    m_fadeAnim->setDuration(200);

    // Default semi-transparent
    setWindowOpacity(0.6);
    show();
}

void MiniBar::updateTime(int remainMinutes)
{
    m_remainMinutes = remainMinutes;
    update();
}

void MiniBar::updatePing(int pingMs)
{
    m_pingMs = pingMs;
    update();
}

void MiniBar::paintEvent(QPaintEvent *)
{
    QPainter p(this);
    p.setRenderHint(QPainter::Antialiasing);

    // Background pill
    QPainterPath bg;
    bg.addRoundedRect(QRectF(rect()).adjusted(2,2,-2,-2), 16, 16);
    p.fillPath(bg, m_hovered ? kBarBgHover : kBarBg);

    // Border
    p.setPen(QPen(QColor(255,255,255, m_hovered ? 18 : 8), 1));
    p.drawPath(bg);

    // Time icon + value
    QFont f = font();
    f.setPixelSize(13);
    f.setBold(true);
    p.setFont(f);

    // Time color based on remaining
    QColor timeColor = kGreen;
    if (m_remainMinutes <= 10) timeColor = kRed;
    else if (m_remainMinutes <= 30) timeColor = kYellow;

    int hours = m_remainMinutes / 60;
    int mins = m_remainMinutes % 60;
    QString timeStr;
    if (hours > 0)
        timeStr = QString("%1h%2m").arg(hours).arg(mins, 2, 10, QChar('0'));
    else
        timeStr = QString("%1min").arg(mins);

    p.setPen(timeColor);
    p.drawText(14, 0, 80, height(), Qt::AlignVCenter | Qt::AlignLeft, timeStr);

    // Separator
    p.setPen(QPen(QColor(255,255,255,20), 1));
    p.drawLine(98, 10, 98, height()-10);

    // Ping
    QColor pingColor = kGreen;
    if (m_pingMs > 80) pingColor = kRed;
    else if (m_pingMs > 40) pingColor = kYellow;

    p.setPen(Qt::NoPen);
    p.setBrush(pingColor);
    p.drawEllipse(108, height()/2 - 3, 6, 6);

    f.setBold(false);
    f.setPixelSize(12);
    p.setFont(f);
    p.setPen(pingColor);
    p.drawText(118, 0, 50, height(), Qt::AlignVCenter | Qt::AlignLeft,
               QString("%1ms").arg(m_pingMs));

    // Separator 2
    p.setPen(QPen(QColor(255,255,255,20), 1));
    p.drawLine(172, 10, 172, height()-10);

    // AI status: pulsing dot + "AI"
    qreal elapsed = m_hovered ? 1.0 : 0.6;
    QColor aiColor(100, 130, 255, (int)(elapsed * 200));
    p.setPen(Qt::NoPen);
    p.setBrush(aiColor);
    p.drawEllipse(182, height()/2 - 3, 6, 6);
    // Outer ring
    p.setBrush(QColor(100, 130, 255, (int)(elapsed * 40)));
    p.drawEllipse(179, height()/2 - 6, 12, 12);

    f.setPixelSize(11);
    f.setBold(true);
    p.setFont(f);
    p.setPen(QColor(100, 130, 255, (int)(elapsed * 255)));
    p.drawText(194, 0, 30, height(), Qt::AlignVCenter | Qt::AlignLeft, "AI");

    // Lock icon on hover
    if (m_hovered) {
        f.setPixelSize(14);
        f.setBold(false);
        p.setFont(f);
        p.setPen(kTextDim);
        p.drawText(225, 0, 28, height(), Qt::AlignVCenter | Qt::AlignCenter,
                   QString::fromUtf8("\xf0\x9f\x94\x92"));
    }
}

void MiniBar::mousePressEvent(QMouseEvent *event)
{
    if (event->button() == Qt::LeftButton) {
        // Check if lock icon area clicked
        if (event->pos().x() > 220) {
            emit lockRequested();
            return;
        }
        m_dragging = true;
        m_dragOffset = event->globalPosition().toPoint() - pos();
    }
}

void MiniBar::mouseMoveEvent(QMouseEvent *event)
{
    if (m_dragging) {
        move(event->globalPosition().toPoint() - m_dragOffset);
    }
}

void MiniBar::mouseReleaseEvent(QMouseEvent *event)
{
    if (event->button() == Qt::LeftButton) {
        if (!m_dragging) return;
        // If barely moved, treat as click to expand
        QPoint delta = event->globalPosition().toPoint() - m_dragOffset - pos();
        if (delta.manhattanLength() < 5 && event->pos().x() <= 220) {
            emit expandRequested();
        }
        m_dragging = false;
    }
}

void MiniBar::enterEvent(QEnterEvent *)
{
    m_hovered = true;
    m_fadeAnim->stop();
    m_fadeAnim->setStartValue(windowOpacity());
    m_fadeAnim->setEndValue(1.0);
    m_fadeAnim->start();
    update();
}

void MiniBar::leaveEvent(QEvent *)
{
    m_hovered = false;
    m_fadeAnim->stop();
    m_fadeAnim->setStartValue(windowOpacity());
    m_fadeAnim->setEndValue(0.6);
    m_fadeAnim->start();
    update();
}
