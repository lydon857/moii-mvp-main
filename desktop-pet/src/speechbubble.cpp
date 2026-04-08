#include "speechbubble.h"
#include <QPainter>
#include <QPainterPath>
#include <QMouseEvent>
#include <QScreen>
#include <QApplication>
#include <QLinearGradient>

SpeechBubble::SpeechBubble(QWidget *parent)
    : QWidget(parent)
{
    setWindowFlags(Qt::FramelessWindowHint
                   | Qt::WindowStaysOnTopHint
                   | Qt::Tool
                   | Qt::WindowDoesNotAcceptFocus);
    setAttribute(Qt::WA_TranslucentBackground);
    setAttribute(Qt::WA_ShowWithoutActivating);
    setAttribute(Qt::WA_MacAlwaysShowToolWindow);
    setFocusPolicy(Qt::NoFocus);
    setFixedSize(240, 70);

    m_anim = new QPropertyAnimation(this, "progress", this);
    m_anim->setDuration(250);
    m_anim->setEasingCurve(QEasingCurve::OutBack);

    connect(&m_streamTimer, &QTimer::timeout, this, &SpeechBubble::onStreamTick);
    connect(&m_dismissTimer, &QTimer::timeout, this, &SpeechBubble::dismiss);
}

void SpeechBubble::showMessage(const QString &text, const QPoint &anchorPos, int durationMs)
{
    m_fullText = text;
    m_displayText.clear();
    m_streamIndex = 0;

    // Position above pet
    int bx = anchorPos.x() - width() / 2 + 64;
    int by = anchorPos.y() - height() - 8;

    QScreen *scr = QApplication::primaryScreen();
    QRect sg = scr->availableGeometry();
    bx = qBound(sg.left() + 10, bx, sg.right() - width() - 10);
    by = qMax(sg.top() + 10, by);

    move(bx, by);
    show();
    // Don't call raise() or activateWindow() — avoid stealing focus

    m_anim->stop();
    m_anim->setStartValue(0.0);
    m_anim->setEndValue(1.0);
    m_anim->start();

    // Stream text character by character
    m_streamTimer.start(40);

    m_dismissTimer.stop();
    m_dismissTimer.start(durationMs);
}

void SpeechBubble::onStreamTick()
{
    if (m_streamIndex < m_fullText.length()) {
        m_displayText += m_fullText[m_streamIndex];
        m_streamIndex++;
        update();
    } else {
        m_streamTimer.stop();
    }
}

void SpeechBubble::dismiss()
{
    m_dismissTimer.stop();
    m_streamTimer.stop();
    m_anim->stop();
    m_anim->setStartValue(m_progress);
    m_anim->setEndValue(0.0);
    m_anim->setEasingCurve(QEasingCurve::InCubic);
    m_anim->start();

    connect(m_anim, &QPropertyAnimation::finished, this, [this]() {
        hide();
        m_anim->setEasingCurve(QEasingCurve::OutBack);
        disconnect(m_anim, &QPropertyAnimation::finished, nullptr, nullptr);
    });
}

void SpeechBubble::setProgress(qreal p)
{
    m_progress = p;
    setWindowOpacity(p);
    update();
}

void SpeechBubble::paintEvent(QPaintEvent *)
{
    QPainter p(this);
    p.setRenderHint(QPainter::Antialiasing);

    QRectF bubble(6, 4, width() - 12, height() - 18);

    // Shadow
    QPainterPath shadow;
    shadow.addRoundedRect(bubble.adjusted(-1, -1, 1, 2), 14, 14);
    p.fillPath(shadow, QColor(0, 0, 0, 25));

    // Bubble bg with gradient
    QPainterPath bg;
    bg.addRoundedRect(bubble, 14, 14);
    QLinearGradient grad(bubble.topLeft(), bubble.bottomRight());
    grad.setColorAt(0, QColor(28, 32, 48));
    grad.setColorAt(1, QColor(22, 24, 36));
    p.fillPath(bg, grad);

    // Subtle border glow
    p.setPen(QPen(QColor(100, 130, 255, 30), 1));
    p.drawPath(bg);

    // Triangle
    int tx = width() / 2;
    qreal ty = bubble.bottom();
    QPolygonF tri;
    tri << QPointF(tx - 8, ty) << QPointF(tx + 8, ty) << QPointF(tx, ty + 10);
    p.setPen(Qt::NoPen);
    p.setBrush(QColor(22, 24, 36));
    p.drawPolygon(tri);

    // Text with cursor blink
    QFont f = font();
    f.setPixelSize(13);
    p.setFont(f);
    p.setPen(QColor(230, 235, 245));

    QString display = m_displayText;
    if (m_streamIndex < m_fullText.length()) {
        display += QString::fromUtf8("\xe2\x96\x8c"); // blinking cursor ▌
    }

    p.drawText(bubble.adjusted(14, 8, -14, -8).toRect(),
               Qt::TextWordWrap | Qt::AlignLeft | Qt::AlignVCenter, display);
}

void SpeechBubble::mousePressEvent(QMouseEvent *)
{
    dismiss();
}
