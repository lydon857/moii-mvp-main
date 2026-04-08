#include "lockscreen.h"
#include <QPainter>
#include <QPainterPath>
#include <QKeyEvent>
#include <QScreen>
#include <QApplication>
#include <QDateTime>
#include <QLinearGradient>
#include <QRadialGradient>

LockScreen::LockScreen(QWidget *parent)
    : QWidget(parent)
{
    setWindowFlags(Qt::FramelessWindowHint
                   | Qt::WindowStaysOnTopHint
                   | Qt::Window);
    setAttribute(Qt::WA_TranslucentBackground);
    setCursor(Qt::PointingHandCursor);

    // Full screen
    QScreen *screen = QApplication::primaryScreen();
    setGeometry(screen->geometry());

    m_fadeAnim = new QPropertyAnimation(this, "fadeProgress", this);
    m_fadeAnim->setDuration(400);
    m_fadeAnim->setEasingCurve(QEasingCurve::OutCubic);

    connect(&m_clockTimer, &QTimer::timeout, this, &LockScreen::updateClock);
    updateClock();
}

void LockScreen::activate()
{
    updateClock();
    m_clockTimer.start(1000);
    show();
    raise();
    activateWindow();
    setFocus();

    m_fadeAnim->stop();
    m_fadeAnim->setStartValue(0.0);
    m_fadeAnim->setEndValue(1.0);
    m_fadeAnim->start();
}

void LockScreen::deactivate()
{
    m_clockTimer.stop();
    m_fadeAnim->stop();
    m_fadeAnim->setStartValue(m_fadeProgress);
    m_fadeAnim->setEndValue(0.0);
    m_fadeAnim->start();

    connect(m_fadeAnim, &QPropertyAnimation::finished, this, [this]() {
        hide();
        emit unlocked();
        disconnect(m_fadeAnim, &QPropertyAnimation::finished, nullptr, nullptr);
    });
}

void LockScreen::setFadeProgress(qreal p)
{
    m_fadeProgress = p;
    update();
}

void LockScreen::updateClock()
{
    m_currentTime = QDateTime::currentDateTime().toString("HH:mm:ss");
    update();
}

void LockScreen::paintEvent(QPaintEvent *)
{
    QPainter p(this);
    p.setRenderHint(QPainter::Antialiasing);

    // Dark overlay
    int alpha = (int)(m_fadeProgress * 220);
    p.fillRect(rect(), QColor(10, 12, 18, alpha));

    // Subtle radial glow in center
    QRadialGradient glow(rect().center(), 300);
    glow.setColorAt(0, QColor(100, 130, 255, (int)(15 * m_fadeProgress)));
    glow.setColorAt(1, QColor(100, 130, 255, 0));
    p.fillRect(rect(), glow);

    if (m_fadeProgress < 0.1) return;

    p.setOpacity(m_fadeProgress);

    int cx = width() / 2;
    int cy = height() / 2;

    // Lock icon
    QFont f = font();
    f.setPixelSize(48);
    p.setFont(f);
    p.setPen(QColor(255, 255, 255, 60));
    p.drawText(cx - 30, cy - 100, 60, 60, Qt::AlignCenter,
               QString::fromUtf8("\xf0\x9f\x94\x92"));

    // "暂时离开"
    f.setPixelSize(28);
    f.setBold(true);
    p.setFont(f);
    p.setPen(QColor(238, 240, 248));
    p.drawText(0, cy - 30, width(), 40, Qt::AlignCenter,
               QString::fromUtf8("\xe6\x9a\x82\xe6\x97\xb6\xe7\xa6\xbb\xe5\xbc\x80"));

    // Current time
    f.setPixelSize(56);
    p.setFont(f);
    p.setPen(QColor(100, 130, 255));
    p.drawText(0, cy + 20, width(), 70, Qt::AlignCenter, m_currentTime);

    // Remaining time
    int hours = m_remainMinutes / 60;
    int mins = m_remainMinutes % 60;
    f.setPixelSize(16);
    f.setBold(false);
    p.setFont(f);
    p.setPen(QColor(125, 132, 158));
    // 剩余时长: Xh XXm
    p.drawText(0, cy + 95, width(), 30, Qt::AlignCenter,
               QString::fromUtf8("\xe5\x89\xa9\xe4\xbd\x99\xe6\x97\xb6\xe9\x95\xbf: %1h%2m")
               .arg(hours).arg(mins, 2, 10, QChar('0')));

    // Hint at bottom
    f.setPixelSize(13);
    p.setFont(f);
    p.setPen(QColor(125, 132, 158, 150));
    // 点击任意位置解锁
    p.drawText(0, height() - 60, width(), 30, Qt::AlignCenter,
               QString::fromUtf8("\xe7\x82\xb9\xe5\x87\xbb\xe4\xbb\xbb\xe6\x84\x8f\xe4\xbd\x8d\xe7\xbd\xae\xe8\xa7\xa3\xe9\x94\x81"));
}

void LockScreen::mousePressEvent(QMouseEvent *)
{
    deactivate();
}

void LockScreen::keyPressEvent(QKeyEvent *)
{
    deactivate();
}
