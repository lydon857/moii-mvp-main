#include "alertbubble.h"
#include <QPainter>
#include <QPainterPath>
#include <QMouseEvent>
#include <QScreen>
#include <QApplication>

static const QColor kAlertBg(30, 33, 44);
static const QColor kText(238, 240, 248);
static const QColor kYellow(255, 210, 60);
static const QColor kRed(255, 85, 100);
static const QColor kBlue(100, 130, 255);

AlertBubble::AlertBubble(QWidget *parent)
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
    setFixedSize(260, 56);

    m_anim = new QPropertyAnimation(this, "popupProgress", this);
    m_anim->setDuration(300);
    m_anim->setEasingCurve(QEasingCurve::OutBack);

    connect(&m_autoDismiss, &QTimer::timeout, this, &AlertBubble::dismiss);
}

void AlertBubble::showAlert(const QString &text, Level level, const QPoint &anchorPos)
{
    m_text = text;
    m_level = level;

    // Position above pet
    int ax = anchorPos.x() - width() / 2 + 64;
    int ay = anchorPos.y() - height() - 16;

    QScreen *scr = QApplication::primaryScreen();
    QRect sg = scr->availableGeometry();
    ax = qBound(sg.left() + 10, ax, sg.right() - width() - 10);
    ay = qMax(sg.top() + 10, ay);

    move(ax, ay);
    show();
    raise();

    m_anim->stop();
    m_anim->setStartValue(0.0);
    m_anim->setEndValue(1.0);
    m_anim->start();

    // Auto dismiss: urgent stays longer
    int duration = (level == Urgent) ? 8000 : 5000;
    m_autoDismiss.start(duration);
}

void AlertBubble::dismiss()
{
    m_autoDismiss.stop();
    m_anim->stop();
    m_anim->setStartValue(m_popupProgress);
    m_anim->setEndValue(0.0);
    m_anim->setEasingCurve(QEasingCurve::InCubic);
    m_anim->start();

    connect(m_anim, &QPropertyAnimation::finished, this, [this]() {
        hide();
        m_anim->setEasingCurve(QEasingCurve::OutBack);
        disconnect(m_anim, &QPropertyAnimation::finished, nullptr, nullptr);
    });
}

void AlertBubble::setPopupProgress(qreal p)
{
    m_popupProgress = p;
    setWindowOpacity(p);
    update();
}

void AlertBubble::paintEvent(QPaintEvent *)
{
    QPainter p(this);
    p.setRenderHint(QPainter::Antialiasing);

    QRectF r = QRectF(rect()).adjusted(4, 4, -4, -4);

    // Glow shadow
    QColor glowColor;
    QColor borderColor;
    switch (m_level) {
    case Urgent:  glowColor = QColor(255,85,100,30); borderColor = kRed; break;
    case Warning: glowColor = QColor(255,210,60,25); borderColor = kYellow; break;
    default:      glowColor = QColor(100,130,255,20); borderColor = kBlue; break;
    }

    QPainterPath shadow;
    shadow.addRoundedRect(r.adjusted(-2,-2,2,2), 16, 16);
    p.fillPath(shadow, glowColor);

    // Background
    QPainterPath bg;
    bg.addRoundedRect(r, 14, 14);
    p.fillPath(bg, kAlertBg);

    // Left accent bar
    QPainterPath bar;
    bar.addRoundedRect(r.left() + 3, r.top() + 8, 3, r.height() - 16, 2, 2);
    p.fillPath(bar, borderColor);

    // Border
    p.setPen(QPen(borderColor.darker(150), 1));
    p.drawPath(bg);

    // Text
    QFont f = font();
    f.setPixelSize(13);
    f.setBold(true);
    p.setFont(f);
    p.setPen(kText);
    p.drawText(r.adjusted(16, 0, -8, 0).toRect(), Qt::AlignVCenter | Qt::TextWordWrap, m_text);
}

void AlertBubble::mousePressEvent(QMouseEvent *)
{
    dismiss();
}
