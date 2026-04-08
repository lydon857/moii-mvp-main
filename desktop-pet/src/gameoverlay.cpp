#include "gameoverlay.h"
#include <QPainter>
#include <QPainterPath>
#include <QMouseEvent>
#include <QScreen>
#include <QApplication>
#include <QLinearGradient>
#include <QtMath>

GameOverlay::GameOverlay(QWidget *parent)
    : QWidget(parent)
{
    // Critical: stays on top of EVERYTHING including fullscreen apps
    setWindowFlags(Qt::FramelessWindowHint
                   | Qt::WindowStaysOnTopHint
                   | Qt::Tool
                   | Qt::WindowDoesNotAcceptFocus);
    setAttribute(Qt::WA_TranslucentBackground);
    setAttribute(Qt::WA_ShowWithoutActivating);
    setFixedSize(320, 36);
    setCursor(Qt::PointingHandCursor);

    // Position: top-center of screen
    QScreen *scr = QApplication::primaryScreen();
    QRect sg = scr->availableGeometry();
    move(sg.center().x() - width() / 2, 4);

    m_fadeAnim = new QPropertyAnimation(this, "overlayOpacity", this);
    m_fadeAnim->setDuration(300);

    m_pulseClock.start();

    // Repaint for pulse animation
    auto *repaintTimer = new QTimer(this);
    connect(repaintTimer, &QTimer::timeout, this, [this]() { update(); });
    repaintTimer->start(50);

    // Toast auto-hide
    connect(&m_toastTimer, &QTimer::timeout, this, [this]() {
        m_toastVisible = false;
        update();
    });
}

void GameOverlay::updatePing(int ms)  { m_pingMs = ms; update(); }
void GameOverlay::updateTime(int min) { m_remainMinutes = min; update(); }

void GameOverlay::showToast(const QString &text, int durationMs)
{
    m_toastText = text;
    m_toastVisible = true;
    m_toastTimer.start(durationMs);

    // Expand height temporarily for toast
    setFixedSize(320, 72);
    update();

    connect(&m_toastTimer, &QTimer::timeout, this, [this]() {
        setFixedSize(320, 36);
    }, Qt::UniqueConnection);

    // Make sure overlay is visible
    if (m_opacity < 0.5) showOverlay();
}

void GameOverlay::showOverlay()
{
    show();
    raise();
    m_fadeAnim->stop();
    m_fadeAnim->setStartValue(m_opacity);
    m_fadeAnim->setEndValue(1.0);
    m_fadeAnim->start();
}

void GameOverlay::hideOverlay()
{
    m_fadeAnim->stop();
    m_fadeAnim->setStartValue(m_opacity);
    m_fadeAnim->setEndValue(0.0);
    m_fadeAnim->start();
    connect(m_fadeAnim, &QPropertyAnimation::finished, this, [this]() {
        if (m_opacity < 0.05) hide();
        disconnect(m_fadeAnim, &QPropertyAnimation::finished, nullptr, nullptr);
    });
}

void GameOverlay::setOverlayOpacity(qreal o)
{
    m_opacity = o;
    setWindowOpacity(o);
    update();
}

void GameOverlay::paintEvent(QPaintEvent *)
{
    QPainter p(this);
    p.setRenderHint(QPainter::Antialiasing);

    // ---- Main bar (top 36px) ----
    QRectF bar(2, 2, width() - 4, 32);
    QPainterPath bp;
    bp.addRoundedRect(bar, 16, 16);

    // Semi-transparent dark bg for game overlay readability
    p.fillPath(bp, QColor(10, 12, 20, m_hovered ? 220 : 180));
    p.setPen(QPen(QColor(255, 255, 255, m_hovered ? 20 : 10), 1));
    p.drawPath(bp);

    QFont f = font();
    f.setPixelSize(12);
    f.setWeight(QFont::Medium);
    p.setFont(f);

    int x = 14;

    // AI pulse dot
    qreal elapsed = m_pulseClock.elapsed() / 1000.0;
    qreal pulse = 0.6 + 0.4 * qSin(elapsed * 3.0);
    p.setPen(Qt::NoPen);
    p.setBrush(QColor(100, 130, 255, (int)(pulse * 255)));
    p.drawEllipse(x, (int)(bar.center().y()) - 3, 6, 6);
    // Outer ring
    p.setBrush(QColor(100, 130, 255, (int)(pulse * 50)));
    p.drawEllipse(x - 3, (int)(bar.center().y()) - 6, 12, 12);
    x += 14;

    // "MOOI" label
    f.setPixelSize(11);
    f.setWeight(QFont::Bold);
    p.setFont(f);
    p.setPen(QColor(140, 170, 255));
    p.drawText(x, (int)bar.top(), 36, (int)bar.height(), Qt::AlignVCenter, "MOOI");
    x += 40;

    // Separator
    p.setPen(QPen(QColor(255, 255, 255, 20), 1));
    p.drawLine(x, (int)bar.top() + 8, x, (int)bar.bottom() - 8);
    x += 8;

    // Ping
    QColor pingColor(80, 235, 170);
    if (m_pingMs > 80) pingColor = QColor(255, 100, 120);
    else if (m_pingMs > 40) pingColor = QColor(255, 210, 60);

    p.setPen(Qt::NoPen);
    p.setBrush(pingColor);
    p.drawEllipse(x, (int)bar.center().y() - 2, 5, 5);
    x += 8;

    f.setPixelSize(12);
    f.setWeight(QFont::Normal);
    p.setFont(f);
    p.setPen(pingColor);
    p.drawText(x, (int)bar.top(), 45, (int)bar.height(), Qt::AlignVCenter,
               QString("%1ms").arg(m_pingMs));
    x += 48;

    // Separator
    p.setPen(QPen(QColor(255, 255, 255, 20), 1));
    p.drawLine(x, (int)bar.top() + 8, x, (int)bar.bottom() - 8);
    x += 8;

    // Time remaining
    QColor timeColor(80, 235, 170);
    if (m_remainMinutes <= 10) timeColor = QColor(255, 100, 120);
    else if (m_remainMinutes <= 30) timeColor = QColor(255, 210, 60);

    int hours = m_remainMinutes / 60;
    int mins = m_remainMinutes % 60;
    QString timeStr;
    if (hours > 0)
        timeStr = QString("%1h%2m").arg(hours).arg(mins, 2, 10, QChar('0'));
    else
        timeStr = QString("%1min").arg(mins);

    f.setWeight(QFont::Bold);
    p.setFont(f);
    p.setPen(timeColor);
    p.drawText(x, (int)bar.top(), 55, (int)bar.height(), Qt::AlignVCenter, timeStr);
    x += 58;

    // Separator
    p.setPen(QPen(QColor(255, 255, 255, 20), 1));
    p.drawLine(x, (int)bar.top() + 8, x, (int)bar.bottom() - 8);
    x += 8;

    // Hotkey hint
    f.setPixelSize(10);
    f.setWeight(QFont::Normal);
    p.setFont(f);
    p.setPen(QColor(180, 190, 210));
    // ⌘M 唤出
    p.drawText(x, (int)bar.top(), width() - x - 10, (int)bar.height(), Qt::AlignVCenter,
               QString::fromUtf8("\xe2\x8c\x98M \xe5\x94\xa4\xe5\x87\xba"));

    // ---- Toast area (bottom 36px, only if visible) ----
    if (m_toastVisible && height() > 36) {
        QRectF toast(6, 38, width() - 12, 30);
        QPainterPath tp;
        tp.addRoundedRect(toast, 12, 12);

        // Orange/yellow toast bg
        p.fillPath(tp, QColor(255, 175, 50, 220));

        f.setPixelSize(12);
        f.setWeight(QFont::Bold);
        p.setFont(f);
        p.setPen(QColor(40, 20, 0));
        p.drawText(toast.adjusted(12, 0, -12, 0).toRect(),
                   Qt::AlignVCenter | Qt::AlignLeft, m_toastText);
    }
}

void GameOverlay::mousePressEvent(QMouseEvent *)
{
    emit agentRequested();
}

void GameOverlay::enterEvent(QEnterEvent *)
{
    m_hovered = true;
    update();
}

void GameOverlay::leaveEvent(QEvent *)
{
    m_hovered = false;
    update();
}
