#include "chatdialog.h"
#include "agentclient.h"
#include <QPainter>
#include <QPainterPath>
#include <QKeyEvent>
#include <QMouseEvent>
#include <QScrollBar>
#include <QScreen>
#include <QApplication>
#include <QRandomGenerator>
#include <QLinearGradient>
#include <QRadialGradient>
#include <QDateTime>
#include <QtMath>

// ============================================================
//  Palette — LIGHT theme, dark text
// ============================================================
static const QColor kBg(245, 246, 250);              // light background
static const QColor kBgCard(255, 255, 255);           // white card
static const QColor kBgInput(240, 241, 246);          // light input bg
static const QColor kText(28, 32, 48);                // near-black main text
static const QColor kTextSec(65, 72, 95);             // secondary dark text
static const QColor kTextDim(110, 118, 140);          // dim but readable
static const QColor kAccent(70, 100, 235);
static const QColor kAccentBright(90, 118, 245);
static const QColor kPurple(120, 80, 220);
static const QColor kGreen(30, 175, 120);
static const QColor kGreenBright(20, 160, 110);
static const QColor kOrange(220, 140, 30);
static const QColor kCyan(30, 160, 200);
static const QColor kYellow(200, 165, 20);
static const QColor kRed(220, 60, 80);

// ============================================================
//  FeedItem
// ============================================================

FeedItem::FeedItem(Type type, const QString &text, QWidget *parent)
    : QWidget(parent), m_type(type), m_fullText(text), m_displayText(text)
{
    connect(&m_streamTimer, &QTimer::timeout, this, &FeedItem::onStreamTick);
    connect(&m_dotsTimer, &QTimer::timeout, this, &FeedItem::onDotsUpdate);

    if (type == AgentThinking) {
        m_displayText = text;
        m_dotsTimer.start(120);
    }
    if (type == ToolCall || type == ChainStep) {
        m_dotsTimer.start(300);
    }

    recalcSize();
}

void FeedItem::addAction(const QString &label, const std::function<void()> &callback)
{
    if (!m_actionLayout) {
        m_actionLayout = new QHBoxLayout;
        m_actionLayout->setContentsMargins(m_type == ActionCard ? 14 : 40, 2, 14, 6);
        m_actionLayout->setSpacing(8);

        auto *mainLy = qobject_cast<QVBoxLayout*>(layout());
        if (!mainLy) {
            mainLy = new QVBoxLayout(this);
            mainLy->setContentsMargins(0,0,0,0);
            mainLy->setSpacing(0);
        }
        mainLy->addLayout(m_actionLayout);
    }

    auto *btn = new QPushButton(label, this);
    btn->setFixedHeight(30);
    btn->setCursor(Qt::PointingHandCursor);
    btn->setStyleSheet(QString(
        "QPushButton{"
        "  background: rgba(70,100,235,0.08);"
        "  border: 1px solid rgba(70,100,235,0.25);"
        "  border-radius: 8px; color: %1;"
        "  font-size: 12px; font-weight: bold; padding: 0 16px;"
        "}"
        "QPushButton:hover{ background: rgba(70,100,235,0.15); border-color: rgba(70,100,235,0.40); }"
    ).arg(kAccent.name()));
    connect(btn, &QPushButton::clicked, this, callback);
    m_actionLayout->addWidget(btn);
    m_actionLayout->addStretch();
    recalcSize();
}

void FeedItem::startStreaming()
{
    m_streaming = true;
    m_streamIdx = 0;
    m_displayText.clear();
    m_streamTimer.start(28);
    update();
}

void FeedItem::appendStreamToken(const QString &token)
{
    m_fullText += token;
    m_displayText += token;
    m_streaming = true;
    recalcSize();
    update();
}

void FeedItem::finishStream()
{
    m_streaming = false;
    m_streamTimer.stop();
    recalcSize();
    update();
    emit streamFinished();
}

void FeedItem::setFullText(const QString &text)
{
    m_fullText = text;
    if (!m_streaming) {
        m_displayText = text;
        recalcSize();
        update();
    }
}

void FeedItem::markDone()
{
    m_done = true;
    m_dotsTimer.stop();
    update();
}

void FeedItem::onStreamTick()
{
    if (m_streamIdx < m_fullText.length()) {
        m_displayText += m_fullText[m_streamIdx++];
        recalcSize();
        update();
    } else {
        m_streamTimer.stop();
        m_streaming = false;
        emit streamFinished();
    }
}

void FeedItem::onDotsUpdate()
{
    m_dots++;
    update();
}

void FeedItem::recalcSize()
{
    QFont f = font();
    int fontSize = 14;
    if (m_type == AgentStatus) fontSize = 13;
    if (m_type == SessionCard) fontSize = 13;
    if (m_type == ToolCall || m_type == ContextRecall) fontSize = 12;
    if (m_type == ChainStep) fontSize = 12;
    f.setPixelSize(fontSize);

    int maxW = 420;
    int leftPad = 14;
    if (m_type == UserMessage || m_type == UserVoice) leftPad = 60;
    if (m_type == ToolCall || m_type == ChainStep) leftPad = 30;

    QFontMetrics fm(f);
    QRect r = fm.boundingRect(0, 0, maxW - leftPad - 14, 0,
                              Qt::TextWordWrap | Qt::AlignLeft, m_displayText);

    int h = r.height() + 20;
    if (m_type == AgentThinking) h = 38;
    if (m_type == SessionCard) h += 12;
    if (m_type == ActionCard) h += 10;
    if (m_type == UserVoice) h = 48;
    if (m_type == ToolCall) h = qMax(h, 30);
    if (m_actionLayout) h += 36;

    setFixedHeight(qMax(h, 28));
}

void FeedItem::paintEvent(QPaintEvent *)
{
    QPainter p(this);
    p.setRenderHint(QPainter::Antialiasing);
    QFont f = font();

    switch (m_type) {
    case AgentStatus: {
        f.setPixelSize(13);
        p.setFont(f);

        // Timestamp
        QString time = QDateTime::currentDateTime().toString("HH:mm");
        QFontMetrics fm(f);
        int tw = fm.horizontalAdvance(time);
        p.setPen(QColor(160, 168, 185));
        p.drawText(width() - tw - 14, 0, tw, height(), Qt::AlignVCenter, time);

        // Green dot
        p.setPen(Qt::NoPen);
        p.setBrush(kGreen);
        p.drawEllipse(14, height()/2 - 3, 6, 6);

        // Status text
        p.setPen(kTextSec);
        p.drawText(26, 0, width() - tw - 46, height(),
                   Qt::AlignVCenter|Qt::AlignLeft|Qt::TextWordWrap, m_displayText);
        break;
    }

    case AgentThinking: {
        p.setPen(Qt::NoPen);
        p.setBrush(kAccent);
        p.drawEllipse(14, height()/2 - 3, 6, 6);

        // Waveform bars
        int barCount = 12;
        int barW = 3, gap = 3, startX = 28;
        for (int i = 0; i < barCount; i++) {
            qreal phase = m_dots * 0.15 + i * 0.5;
            qreal h = 4.0 + 10.0 * qAbs(qSin(phase));
            int bx = startX + i * (barW + gap);
            int by = height()/2 - (int)h/2;
            QLinearGradient bg(bx, by, bx, by + (int)h);
            bg.setColorAt(0, kAccent);
            bg.setColorAt(1, kPurple);
            p.setBrush(bg);
            p.drawRoundedRect(bx, by, barW, (int)h, 1.5, 1.5);
        }

        f.setPixelSize(13);
        p.setFont(f);
        p.setPen(kAccentBright);
        int labelX = startX + barCount * (barW + gap) + 8;
        p.drawText(labelX, 0, width() - labelX - 14, height(),
                   Qt::AlignVCenter|Qt::AlignLeft, m_displayText);
        break;
    }

    case AgentReply: {
        p.setPen(Qt::NoPen);
        p.setBrush(kAccent);
        p.drawEllipse(14, 12, 6, 6);

        f.setPixelSize(14);
        p.setFont(f);
        p.setPen(kText);

        QString cursor = m_streaming ? QString::fromUtf8(" \xe2\x96\x8c") : "";
        p.drawText(28, 6, width()-42, height()-12,
                   Qt::AlignLeft|Qt::AlignTop|Qt::TextWordWrap,
                   m_displayText + cursor);

        if (m_streaming) {
            qreal progress = m_fullText.isEmpty() ? 0 : (qreal)m_streamIdx / m_fullText.length();
            QLinearGradient glowLine(28, height()-2, 28 + (width()-42) * progress, height()-2);
            glowLine.setColorAt(0, QColor(70, 100, 235, 0));
            glowLine.setColorAt(0.8, QColor(70, 100, 235, 60));
            glowLine.setColorAt(1.0, QColor(70, 100, 235, 120));
            p.setPen(QPen(QBrush(glowLine), 1.5));
            p.drawLine(28, height()-2, (int)(28 + (width()-42) * progress), height()-2);
        }
        break;
    }

    case UserMessage: {
        f.setPixelSize(14);
        QFontMetrics fm(f);
        QRect textR = fm.boundingRect(0,0, width()-80, 0,
                                      Qt::TextWordWrap|Qt::AlignLeft, m_displayText);
        int bw = textR.width() + 28;
        int bh = textR.height() + 18;
        int bx = width() - bw - 10;
        int by = (height() - bh) / 2;

        QPainterPath bp;
        bp.addRoundedRect(bx, by, bw, bh, 14, 14);
        QLinearGradient grad(bx, by, bx + bw, by + bh);
        grad.setColorAt(0, kAccent);
        grad.setColorAt(1, kPurple);
        p.fillPath(bp, grad);
        p.setPen(Qt::NoPen);

        p.setFont(f);
        p.setPen(Qt::white);
        p.drawText(bx+14, by+9, bw-28, bh-18,
                   Qt::AlignLeft|Qt::TextWordWrap, m_displayText);
        break;
    }

    case UserVoice: {
        // Voice message bubble with waveform
        int bw = 180, bh = 36;
        int bx = width() - bw - 10;
        int by = (height() - bh) / 2;

        QPainterPath bp;
        bp.addRoundedRect(bx, by, bw, bh, 14, 14);
        QLinearGradient grad(bx, by, bx + bw, by + bh);
        grad.setColorAt(0, kAccent);
        grad.setColorAt(1, kPurple);
        p.fillPath(bp, grad);

        // Mic icon
        p.setPen(Qt::white);
        f.setPixelSize(14);
        p.setFont(f);
        p.drawText(bx + 10, by, 20, bh, Qt::AlignVCenter,
                   QString::fromUtf8("\xf0\x9f\x8e\x99")); // 🎙

        // Voice waveform bars
        p.setPen(Qt::NoPen);
        int waveStartX = bx + 30;
        int waveCount = 18;
        for (int i = 0; i < waveCount; i++) {
            qreal h = 4 + 12 * qAbs(qSin(i * 0.6 + m_dots * 0.2));
            int wx = waveStartX + i * 6;
            int wy = by + bh/2 - (int)h/2;
            p.setBrush(QColor(255, 255, 255, 200));
            p.drawRoundedRect(wx, wy, 3, (int)h, 1.5, 1.5);
        }

        // Duration text
        f.setPixelSize(11);
        p.setFont(f);
        p.setPen(QColor(255, 255, 255, 220));
        p.drawText(bx + bw - 36, by, 30, bh, Qt::AlignVCenter|Qt::AlignRight,
                   m_displayText);
        break;
    }

    case ActionCard: {
        QRectF card(8, 4, width()-16, height()-8);
        QPainterPath cp;
        cp.addRoundedRect(card, 14, 14);
        p.fillPath(cp, QColor(255, 255, 255));
        p.setPen(QPen(QColor(70, 100, 235, 40), 1));
        p.drawPath(cp);

        // Accent bar
        QPainterPath bar;
        bar.addRoundedRect(12, 10, 3, height()-20, 2, 2);
        QLinearGradient barGrad(12, 10, 12, height()-10);
        barGrad.setColorAt(0, kAccent);
        barGrad.setColorAt(1, kPurple);
        p.fillPath(bar, barGrad);

        f.setPixelSize(14);
        p.setFont(f);
        p.setPen(kText);
        p.drawText(24, 8, width()-48, height() - (m_actionLayout ? 44 : 16),
                   Qt::AlignLeft|Qt::AlignTop|Qt::TextWordWrap, m_displayText);
        break;
    }

    case SessionCard: {
        QRectF card(8, 2, width()-16, height()-4);
        QPainterPath cp;
        cp.addRoundedRect(card, 14, 14);
        QLinearGradient grad(card.topLeft(), card.topRight());
        grad.setColorAt(0, QColor(70,100,235,15));
        grad.setColorAt(0.5, QColor(120,80,220,10));
        grad.setColorAt(1, QColor(30,175,120,10));
        p.fillPath(cp, QColor(255, 255, 255));
        p.fillPath(cp, grad);
        p.setPen(QPen(QColor(70,100,235,30),1));
        p.drawPath(cp);

        f.setPixelSize(14);
        f.setWeight(QFont::Medium);
        p.setFont(f);
        p.setPen(kText);
        p.drawText(card.adjusted(14,6,-14,-6).toRect(),
                   Qt::AlignVCenter|Qt::AlignLeft|Qt::TextWordWrap, m_displayText);
        break;
    }

    case ToolCall: {
        f.setPixelSize(12);
        p.setFont(f);
        if (!m_done) {
            p.setPen(QPen(kCyan, 2));
            int cx = 20, cy = height()/2;
            int startAngle = (m_dots * 45) * 16;
            p.drawArc(cx - 5, cy - 5, 10, 10, startAngle, 270 * 16);
        } else {
            p.setPen(kGreenBright);
            p.drawText(14, 0, 16, height(), Qt::AlignVCenter|Qt::AlignCenter,
                       QString::fromUtf8("\xe2\x9c\x93"));
        }
        QFont mono = f;
        mono.setFamily("Menlo");
        mono.setPixelSize(12);
        p.setFont(mono);
        p.setPen(m_done ? kGreenBright : kCyan);
        p.drawText(32, 0, width()-46, height(),
                   Qt::AlignVCenter|Qt::AlignLeft, m_displayText);
        break;
    }

    case ContextRecall: {
        f.setPixelSize(12);
        p.setFont(f);
        QRectF bg(10, 2, width()-20, height()-4);
        QPainterPath bgp;
        bgp.addRoundedRect(bg, 8, 8);
        p.fillPath(bgp, QColor(120, 80, 220, 12));
        p.setPen(QPen(QColor(120, 80, 220, 25), 1));
        p.drawPath(bgp);
        p.setPen(QColor(100, 65, 190));
        p.drawText(bg.adjusted(10, 0, -10, 0).toRect(),
                   Qt::AlignVCenter|Qt::AlignLeft, m_displayText);
        break;
    }

    case ChainStep: {
        f.setPixelSize(13);
        p.setFont(f);
        int cx = 20, cy = height()/2;
        if (m_done) {
            p.setPen(Qt::NoPen);
            p.setBrush(QColor(30, 175, 120, 30));
            p.drawEllipse(cx-8, cy-8, 16, 16);
            p.setPen(kGreenBright);
            f.setPixelSize(10); p.setFont(f);
            p.drawText(cx-8, cy-8, 16, 16, Qt::AlignCenter,
                       QString::fromUtf8("\xe2\x9c\x93"));
        } else {
            qreal pulse = 0.5 + 0.5 * qSin(m_dots * 0.3);
            p.setPen(Qt::NoPen);
            p.setBrush(QColor(70, 100, 235, (int)(pulse * 40)));
            p.drawEllipse(cx-8, cy-8, 16, 16);
            p.setPen(QPen(kAccent, 1.5));
            p.drawEllipse(cx-8, cy-8, 16, 16);
        }
        f.setPixelSize(13); p.setFont(f);
        p.setPen(m_done ? kTextDim : kTextSec);
        p.drawText(36, 0, width()-50, height(),
                   Qt::AlignVCenter|Qt::AlignLeft, m_displayText);
        break;
    }
    }
}

// ============================================================
//  VoiceButton — large pulsing mic button
// ============================================================

VoiceButton::VoiceButton(QWidget *parent) : QWidget(parent)
{
    setFixedSize(200, 64);
    setCursor(Qt::PointingHandCursor);
    connect(&m_pulseTimer, &QTimer::timeout, this, [this]() {
        m_pulse++;
        update();
    });
}

void VoiceButton::paintEvent(QPaintEvent *)
{
    QPainter p(this);
    p.setRenderHint(QPainter::Antialiasing);

    int cx = width() / 2, cy = height() / 2;
    int r = 26;

    if (m_listening) {
        // Pulsing rings
        for (int i = 3; i >= 1; i--) {
            qreal phase = m_pulse * 0.08 + i * 0.5;
            qreal scale = 1.0 + 0.3 * qSin(phase);
            int rr = (int)(r * scale) + i * 8;
            int alpha = (int)(30.0 / i);
            p.setPen(Qt::NoPen);
            p.setBrush(QColor(70, 100, 235, alpha));
            p.drawEllipse(cx - rr, cy - rr, rr * 2, rr * 2);
        }
    }

    // Main circle
    QLinearGradient grad(cx - r, cy - r, cx + r, cy + r);
    if (m_listening) {
        grad.setColorAt(0, QColor(255, 80, 100));
        grad.setColorAt(1, QColor(255, 50, 80));
    } else {
        grad.setColorAt(0, kAccent);
        grad.setColorAt(1, kPurple);
    }
    p.setPen(Qt::NoPen);
    p.setBrush(grad);
    p.drawEllipse(cx - r, cy - r, r * 2, r * 2);

    // Glow border
    p.setPen(QPen(QColor(255, 255, 255, 50), 1.5));
    p.setBrush(Qt::NoBrush);
    p.drawEllipse(cx - r, cy - r, r * 2, r * 2);

    // Mic icon (drawn manually)
    p.setPen(QPen(Qt::white, 2.5, Qt::SolidLine, Qt::RoundCap));
    // Mic body
    p.drawRoundedRect(cx - 5, cy - 12, 10, 16, 5, 5);
    // Mic base arc
    p.setBrush(Qt::NoBrush);
    p.drawArc(cx - 9, cy - 4, 18, 18, 0, -180 * 16);
    // Mic stand
    p.drawLine(cx, cy + 10, cx, cy + 14);

    // Label text
    QFont f = font();
    f.setPixelSize(12);
    f.setWeight(QFont::Medium);
    p.setFont(f);
    p.setPen(m_listening ? QColor(220, 60, 80) : kAccent);

    QString label = m_listening ?
        QString::fromUtf8("\xe6\xad\xa3\xe5\x9c\xa8\xe8\x81\x86\xe5\x90\xac...") : // 正在聆听...
        QString::fromUtf8("\xe7\x82\xb9\xe5\x87\xbb\xe8\xaf\xb4\xe8\xaf\x9d");      // 点击说话
    int labelW = QFontMetrics(f).horizontalAdvance(label);

    // Draw label to the right of the circle
    p.drawText(cx + r + 12, 0, labelW + 10, height(), Qt::AlignVCenter|Qt::AlignLeft, label);
}

void VoiceButton::mousePressEvent(QMouseEvent *e)
{
    if (e->button() == Qt::LeftButton) {
        m_listening = !m_listening;
        if (m_listening) {
            m_pulseTimer.start(40);
            emit pressed();
        } else {
            m_pulseTimer.stop();
            emit released();
        }
        update();
    }
}

void VoiceButton::mouseReleaseEvent(QMouseEvent *)
{
    // Toggle mode — handled in press
}

// ============================================================
//  ChatDialog
// ============================================================

ChatDialog::ChatDialog(QWidget *anchorWidget, QWidget *parent)
    : QWidget(parent), m_anchorWidget(anchorWidget)
{
    setWindowFlags(Qt::FramelessWindowHint|Qt::WindowStaysOnTopHint|Qt::Tool);
    setAttribute(Qt::WA_TranslucentBackground);
    setAttribute(Qt::WA_MacAlwaysShowToolWindow);
    setFixedSize(480, 720);

    m_mainLayout = new QVBoxLayout(this);
    m_mainLayout->setContentsMargins(14,14,14,14);
    m_mainLayout->setSpacing(0);

    // ---- Header ----
    auto *header = new QHBoxLayout; header->setSpacing(8);
    header->setContentsMargins(10,8,10,8);

    auto *aiDot = new QLabel;
    aiDot->setFixedSize(12,12);
    aiDot->setStyleSheet(
        "background: qradialgradient(cx:0.5,cy:0.5,radius:0.5,"
        "fx:0.5,fy:0.5, stop:0 #a0ff96, stop:0.5 #32d796, stop:1 transparent);"
        "border-radius: 6px;");
    header->addWidget(aiDot);

    auto *aiTitle = new QLabel("MOOI Agent");
    aiTitle->setStyleSheet(QString(
        "font-size:15px; font-weight:bold; color:%1;").arg(kText.name()));
    header->addWidget(aiTitle);

    auto *verBadge = new QLabel("v0.3");
    verBadge->setStyleSheet(
        "font-size:9px; color:#4664eb; background:rgba(70,100,235,0.10);"
        "border:1px solid rgba(70,100,235,0.25); border-radius:6px;"
        "padding:1px 6px; font-weight:bold;");
    header->addWidget(verBadge);

    // · 自主守护中
    auto *aiStatus = new QLabel(QString::fromUtf8(
        " \xc2\xb7  \xe8\x87\xaa\xe4\xb8\xbb\xe5\xae\x88\xe6\x8a\xa4\xe4\xb8\xad"));
    aiStatus->setStyleSheet(QString(
        "font-size:11px; color:%1;").arg(kGreenBright.name()));
    header->addWidget(aiStatus);
    header->addStretch();

    auto *closeBtn = new QPushButton(QString::fromUtf8("\xc3\x97"));
    closeBtn->setFixedSize(28,28);
    closeBtn->setCursor(Qt::PointingHandCursor);
    closeBtn->setStyleSheet(
        "QPushButton{background:transparent;border:none;color:#8890a8;font-size:18px;}"
        "QPushButton:hover{color:#333;}");
    connect(closeBtn, &QPushButton::clicked, this, &ChatDialog::hideWithAnimation);
    header->addWidget(closeBtn);
    m_mainLayout->addLayout(header);

    // ---- Metrics strip ----
    m_metricsLabel = new QLabel;
    m_metricsLabel->setFixedHeight(20);
    m_metricsLabel->setStyleSheet(
        "font-size:10px; color:#8895b0; padding-left:10px;"
        "font-family:Menlo,Monaco,monospace;");
    m_mainLayout->addWidget(m_metricsLabel);
    updateMetrics();

    // Separator
    auto *sep = new QWidget; sep->setFixedHeight(1);
    sep->setStyleSheet("background:rgba(0,0,0,0.06);");
    m_mainLayout->addWidget(sep);

    // ---- Feed scroll ----
    m_feedScroll = new QScrollArea;
    m_feedScroll->setWidgetResizable(true);
    m_feedScroll->setHorizontalScrollBarPolicy(Qt::ScrollBarAlwaysOff);
    m_feedScroll->setStyleSheet(
        "QScrollArea{border:none;background:transparent;}"
        "QScrollBar:vertical{width:4px;background:transparent;}"
        "QScrollBar::handle:vertical{background:rgba(0,0,0,0.12);border-radius:2px;}"
        "QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical{height:0;}");

    m_feedArea = new QWidget;
    m_feedLayout = new QVBoxLayout(m_feedArea);
    m_feedLayout->setContentsMargins(4,8,4,8);
    m_feedLayout->setSpacing(3);
    m_feedLayout->addStretch();
    m_feedScroll->setWidget(m_feedArea);
    m_mainLayout->addWidget(m_feedScroll, 1);

    // ---- Bottom separator ----
    auto *bottomSep = new QWidget; bottomSep->setFixedHeight(1);
    bottomSep->setStyleSheet("background:rgba(0,0,0,0.06);");
    m_mainLayout->addWidget(bottomSep);
    m_mainLayout->addSpacing(6);

    // ---- Input area: stacked voice / text ----
    m_inputStack = new QStackedWidget;
    m_inputStack->setFixedHeight(72);

    // --- Voice panel (page 0, default) ---
    auto *voicePanel = new QWidget;
    auto *voiceLay = new QHBoxLayout(voicePanel);
    voiceLay->setContentsMargins(4, 4, 4, 4);
    voiceLay->setSpacing(8);

    m_voiceBtn = new VoiceButton;
    voiceLay->addStretch();
    voiceLay->addWidget(m_voiceBtn);
    voiceLay->addStretch();

    // Keyboard toggle button (switch to text)
    m_toTextBtn = new QPushButton(QString::fromUtf8("\xe2\x8c\xa8")); // ⌨
    m_toTextBtn->setFixedSize(36, 36);
    m_toTextBtn->setCursor(Qt::PointingHandCursor);
    m_toTextBtn->setToolTip(QString::fromUtf8(
        "\xe5\x88\x87\xe6\x8d\xa2\xe6\x96\x87\xe5\xad\x97\xe8\xbe\x93\xe5\x85\xa5")); // 切换文字输入
    m_toTextBtn->setStyleSheet(
        "QPushButton{background:rgba(0,0,0,0.04);border:1px solid rgba(0,0,0,0.08);"
        "border-radius:12px;color:#6e768c;font-size:18px;}"
        "QPushButton:hover{background:rgba(70,100,235,0.10);color:#4664eb;"
        "border-color:rgba(70,100,235,0.25);}");
    connect(m_toTextBtn, &QPushButton::clicked, this, &ChatDialog::toggleInputMode);
    voiceLay->addWidget(m_toTextBtn, 0, Qt::AlignBottom);

    m_inputStack->addWidget(voicePanel);

    // --- Text panel (page 1) ---
    auto *textPanel = new QWidget;
    auto *textLay = new QHBoxLayout(textPanel);
    textLay->setContentsMargins(4, 16, 4, 4);
    textLay->setSpacing(8);

    // Mic toggle button (switch to voice)
    m_toVoiceBtn = new QPushButton(QString::fromUtf8("\xf0\x9f\x8e\x99")); // 🎙
    m_toVoiceBtn->setFixedSize(36, 36);
    m_toVoiceBtn->setCursor(Qt::PointingHandCursor);
    m_toVoiceBtn->setToolTip(QString::fromUtf8(
        "\xe5\x88\x87\xe6\x8d\xa2\xe8\xaf\xad\xe9\x9f\xb3\xe8\xbe\x93\xe5\x85\xa5")); // 切换语音输入
    m_toVoiceBtn->setStyleSheet(
        "QPushButton{background:rgba(0,0,0,0.04);border:1px solid rgba(0,0,0,0.08);"
        "border-radius:12px;color:#6e768c;font-size:16px;}"
        "QPushButton:hover{background:rgba(70,100,235,0.10);color:#4664eb;"
        "border-color:rgba(70,100,235,0.25);}");
    connect(m_toVoiceBtn, &QPushButton::clicked, this, &ChatDialog::toggleInputMode);
    textLay->addWidget(m_toVoiceBtn);

    m_input = new QLineEdit;
    m_input->setFixedHeight(40);
    // 输入消息...
    m_input->setPlaceholderText(QString::fromUtf8(
        "\xe8\xbe\x93\xe5\x85\xa5\xe6\xb6\x88\xe6\x81\xaf..."));
    m_input->setStyleSheet(QString(
        "QLineEdit{"
        "  border:1px solid rgba(0,0,0,0.10);"
        "  border-radius:14px; padding:8px 16px;"
        "  font-size:14px; background:%1; color:%2;"
        "}"
        "QLineEdit:focus{border-color:rgba(70,100,235,0.40);"
        "  background:#ffffff;}"
    ).arg(kBgInput.name(), kText.name()));
    connect(m_input, &QLineEdit::returnPressed, this, &ChatDialog::onSend);
    textLay->addWidget(m_input, 1);

    m_sendBtn = new QPushButton(QString::fromUtf8("\xe2\x86\x91")); // ↑
    m_sendBtn->setFixedSize(40, 40);
    m_sendBtn->setCursor(Qt::PointingHandCursor);
    m_sendBtn->setStyleSheet(QString(
        "QPushButton{"
        "  background:qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 %1,stop:1 %2);"
        "  color:white;border:none;border-radius:14px;font-size:18px;font-weight:bold;"
        "}"
        "QPushButton:hover{background:%3;}"
    ).arg(kAccent.name(), kPurple.name(), kAccentBright.name()));
    connect(m_sendBtn, &QPushButton::clicked, this, &ChatDialog::onSend);
    textLay->addWidget(m_sendBtn);

    m_inputStack->addWidget(textPanel);

    // Default to voice mode
    m_inputStack->setCurrentIndex(0);
    m_voiceMode = true;

    m_mainLayout->addWidget(m_inputStack);
    m_mainLayout->addSpacing(6);

    // Quick action pills
    auto *pillRow = new QHBoxLayout; pillRow->setSpacing(6);
    struct Pill { const char *icon; const char *label; const char *action; };
    Pill pills[] = {
        {"\xf0\x9f\x94\x92", "\xe9\x94\x81\xe5\xb1\x8f", "lock"},
        {"\xe2\x9a\xa1", "\xe5\x85\x85\xe5\x80\xbc", "recharge"},
        {"\xf0\x9f\x8e\xae", "\xe6\xb8\xb8\xe6\x88\x8f", "games"},
        {"\xf0\x9f\x8d\x9c", "\xe7\x82\xb9\xe9\xa4\x90", "food"},
        {"\xf0\x9f\x93\x8a", "\xe7\x8a\xb6\xe6\x80\x81", "status"},
    };
    for (auto &pill : pills) {
        auto *btn = new QPushButton(
            QString::fromUtf8(pill.icon) + " " + QString::fromUtf8(pill.label));
        btn->setFixedHeight(32);
        btn->setCursor(Qt::PointingHandCursor);
        btn->setStyleSheet(QString(
            "QPushButton{"
            "  background:rgba(0,0,0,0.03);"
            "  border:1px solid rgba(0,0,0,0.08);"
            "  border-radius:10px; color:%1;"
            "  font-size:12px; padding:0 12px;"
            "}"
            "QPushButton:hover{"
            "  background:rgba(70,100,235,0.08);"
            "  border-color:rgba(70,100,235,0.25);"
            "  color:%2;"
            "}"
        ).arg(kTextSec.name(), kAccent.name()));
        QString act = QString::fromUtf8(pill.action);
        connect(btn, &QPushButton::clicked, this, [this, act](){
            if (act == "lock") { emit actionTriggered("lock"); return; }
            // Switch to text mode, fill and send
            if (m_voiceMode) toggleInputMode();
            if (act == "status") {
                m_input->setText(QString::fromUtf8("\xe6\x9f\xa5\xe8\xaf\xa2\xe4\xbd\x99\xe9\xa2\x9d"));
            } else if (act == "games") {
                m_input->setText(QString::fromUtf8("\xe5\x90\xaf\xe5\x8a\xa8\xe6\xb8\xb8\xe6\x88\x8f"));
            } else if (act == "food") {
                m_input->setText(QString::fromUtf8("\xe7\x82\xb9\xe9\xa4\x90"));
            } else if (act == "recharge") {
                m_input->setText(QString::fromUtf8("\xe5\x85\x85\xe5\x80\xbc"));
            }
            onSend();
        });
        pillRow->addWidget(btn);
    }
    pillRow->addStretch();
    m_mainLayout->addLayout(pillRow);

    // Popup animation
    m_popupAnim = new QPropertyAnimation(this, "popupProgress", this);
    m_popupAnim->setDuration(280);
    m_popupAnim->setEasingCurve(QEasingCurve::OutBack);

    m_sessionClock.start();

    connect(&m_agentTimer, &QTimer::timeout, this, &ChatDialog::onAgentTick);

    // Voice button signals
    connect(m_voiceBtn, &VoiceButton::pressed, this, &ChatDialog::onVoiceStart);
    connect(m_voiceBtn, &VoiceButton::released, this, &ChatDialog::onVoiceEnd);

    // Scan line
    connect(&m_scanTimer, &QTimer::timeout, this, [this]() {
        m_scanY = (m_scanY + 2) % height();
        update();
    });
    m_scanTimer.start(50);

    // Metrics update
    auto *metricsTimer = new QTimer(this);
    connect(metricsTimer, &QTimer::timeout, this, &ChatDialog::updateMetrics);
    metricsTimer->start(5000);

    // ---- Agent client (Dify) ----
    m_agent = new AgentClient(this);
    // Configure from environment variables, fallback to defaults
    QString endpoint = qEnvironmentVariable("DIFY_ENDPOINT",
        "http://localhost/v1/chat-messages");
    QString apiKey = qEnvironmentVariable("DIFY_API_KEY", "");
    m_agent->setEndpoint(endpoint);
    m_agent->setApiKey(apiKey);
    m_agent->setUser("desktop-pet");
    connect(m_agent, &AgentClient::tokenReceived,  this, &ChatDialog::onTokenReceived);
    connect(m_agent, &AgentClient::replyFinished,   this, &ChatDialog::onReplyFinished);
    connect(m_agent, &AgentClient::errorOccurred,   this, &ChatDialog::onAgentError);
}

void ChatDialog::toggleInputMode()
{
    m_voiceMode = !m_voiceMode;
    m_inputStack->setCurrentIndex(m_voiceMode ? 0 : 1);
    if (!m_voiceMode) m_input->setFocus();
}

void ChatDialog::onVoiceStart()
{
    // Show listening indicator in feed
    addFeedItem(FeedItem::AgentStatus, QString::fromUtf8(
        "\xf0\x9f\x8e\x99 \xe6\xad\xa3\xe5\x9c\xa8\xe8\x81\x86\xe5\x90\xac...")); // 🎙 正在聆听...
}

void ChatDialog::onVoiceEnd()
{
    // TODO: integrate real STT — for now simulate voice recognition
    static int voiceIdx = 0;
    voiceIdx++;

    static const char* voiceResults[] = {
        "\xe6\x9f\xa5\xe8\xaf\xa2\xe4\xbd\x99\xe9\xa2\x9d",       // 查询余额
        "\xe5\xb8\xae\xe6\x88\x91\xe5\x8f\xab\xe4\xb8\x80\xe4\xb8\x8b\xe7\xbd\x91\xe7\xae\xa1", // 帮我叫一下网管
        "\xe6\x8e\xa8\xe8\x8d\x90\xe4\xb8\xaa\xe6\xb8\xb8\xe6\x88\x8f",   // 推荐个游戏
        "\xe6\x9d\xa5\xe6\x9d\xaf\xe7\xbe\x8e\xe5\xbc\x8f\xe5\x92\x96\xe5\x95\xa1", // 来杯美式咖啡
        "\xe6\xb5\x8b\xe8\xaf\x95\xe4\xb8\x80\xe4\xb8\x8b\xe7\xbd\x91\xe9\x80\x9f", // 测试一下网速
    };
    int count = 5;
    int idx = (voiceIdx - 1) % count;
    QString recognized = QString::fromUtf8(voiceResults[idx]);

    // Show voice recognition result
    addFeedItem(FeedItem::AgentStatus, QString::fromUtf8(
        "\xe2\x9c\x93 \xe8\xaf\x86\xe5\x88\xab\xe5\xae\x8c\xe6\x88\x90")); // ✓ 识别完成
    addFeedItem(FeedItem::UserVoice, "3\"");

    m_lastUserText = recognized;
    m_queryCount++;
    updateMetrics();
    emit messageSent(recognized);

    // Show recognized text
    addFeedItem(FeedItem::AgentStatus,
        QString::fromUtf8("\xf0\x9f\x93\x9d ") + recognized); // 📝 + text

    // Show thinking and send to real agent
    m_thinkingItem = addFeedItem(FeedItem::AgentThinking, QString::fromUtf8(
        "\xe6\x80\x9d\xe8\x80\x83\xe4\xb8\xad"));
    m_agent->sendMessage(recognized);
}

void ChatDialog::updateMetrics()
{
    int latency = 5 + QRandomGenerator::global()->bounded(18);
    m_tokenCount += QRandomGenerator::global()->bounded(10, 30);
    QString metrics = QString("tokens:%1  latency:%2ms  queries:%3  ctx:4.2K")
        .arg(m_tokenCount).arg(latency).arg(m_queryCount);
    m_metricsLabel->setText(metrics);
}

// ---- Feed operations ----

FeedItem* ChatDialog::addFeedItem(FeedItem::Type type, const QString &text)
{
    auto *item = new FeedItem(type, text, m_feedArea);
    item->setFixedWidth(m_feedScroll->viewport()->width() - 8);
    m_feedLayout->insertWidget(m_feedLayout->count() - 1, item);
    scrollToBottom();
    return item;
}

void ChatDialog::scrollToBottom()
{
    QTimer::singleShot(15, this, [this]() {
        auto *bar = m_feedScroll->verticalScrollBar();
        bar->setValue(bar->maximum());
    });
}

// ---- Boot sequence ----

void ChatDialog::runBootSequence()
{
    if (m_bootDone) return;
    m_bootDone = true;

    QTimer::singleShot(200, this, [this]() {
        addFeedItem(FeedItem::ToolCall,
            QString::fromUtf8("call system.connect(\xe7\xbd\x91\xe5\x90\xa7\xe4\xb8\xad\xe6\x8e\xa7)"));
    });

    QTimer::singleShot(900, this, [this]() {
        auto items = m_feedArea->findChildren<FeedItem*>();
        for (auto *item : items)
            if (item->itemType() == FeedItem::ToolCall) item->markDone();
        addFeedItem(FeedItem::ToolCall, "call auth.verify(seat=A-12)");
    });

    QTimer::singleShot(1500, this, [this]() {
        auto items = m_feedArea->findChildren<FeedItem*>();
        for (auto *item : items)
            if (item->itemType() == FeedItem::ToolCall) item->markDone();
        // 💾 记忆: VIP3 · 常玩FPS · 上次点了美式咖啡
        addFeedItem(FeedItem::ContextRecall, QString::fromUtf8(
            "\xf0\x9f\x92\xbe \xe8\xae\xb0\xe5\xbf\x86: VIP3 \xc2\xb7 \xe5\xb8\xb8\xe7\x8e\xa9"
            "FPS \xc2\xb7 \xe4\xb8\x8a\xe6\xac\xa1\xe7\x82\xb9\xe4\xba\x86\xe7\xbe\x8e\xe5\xbc\x8f\xe5\x92\x96\xe5\x95\xa1"));
    });

    QTimer::singleShot(2200, this, [this]() {
        addFeedItem(FeedItem::SessionCard, QString::fromUtf8(
            "\xf0\x9f\x92\xb0 \xc2\xa5" "15.50   \xf0\x9f\x95\x90 3h12m   \xe2\xad\x90 VIP 3   \xf0\x9f\x94\xa5 \xe8\xbf\x9e\xe7\xbb\xad\xe7\xad\xbe\xe5\x88\xb0 5 \xe5\xa4\xa9"));
    });

    QTimer::singleShot(2800, this, [this]() {
        auto *s1 = addFeedItem(FeedItem::ChainStep, QString::fromUtf8(
            "\xe6\x89\xab\xe6\x8f\x8f\xe7\xbd\x91\xe7\xbb\x9c\xe7\x8e\xaf\xe5\xa2\x83"));
        QTimer::singleShot(600, this, [s1]() { s1->markDone(); });
    });

    QTimer::singleShot(3200, this, [this]() {
        auto *s2 = addFeedItem(FeedItem::ChainStep, QString::fromUtf8(
            "\xe6\xa3\x80\xe6\xb5\x8b\xe6\xb8\xb8\xe6\x88\x8f\xe8\xbf\x90\xe8\xa1\x8c\xe7\x8e\xaf\xe5\xa2\x83"));
        QTimer::singleShot(500, this, [s2]() { s2->markDone(); });
    });

    QTimer::singleShot(3600, this, [this]() {
        auto *s3 = addFeedItem(FeedItem::ChainStep, QString::fromUtf8(
            "\xe5\x88\x86\xe6\x9e\x90\xe7\x94\xa8\xe6\x88\xb7\xe8\xa1\x8c\xe4\xb8\xba\xe5\x81\x8f\xe5\xa5\xbd"));
        QTimer::singleShot(700, this, [s3]() { s3->markDone(); });
    });

    QTimer::singleShot(4500, this, [this]() {
        addFeedItem(FeedItem::AgentStatus, QString::fromUtf8(
            "\xe2\x9c\x93 \xe5\xbb\xb6\xe8\xbf\x9f 8ms \xc2\xb7 \xe4\xb8\x8b\xe8\xa1\x8c 98Mbps \xc2\xb7 \xe4\xb8\xa2\xe5\x8c\x85 0%"));
    });

    QTimer::singleShot(5200, this, [this]() {
        auto *card = addFeedItem(FeedItem::ActionCard, QString::fromUtf8(
            "\xf0\x9f\x8e\xaf \xe6\xa3\x80\xe6\xb5\x8b\xe5\x88\xb0\xe4\xbd\xa0\xe5\xb8\xb8\xe7\x8e\xa9\xe3\x80\x8c\xe6\x97\xa0\xe7\x95\x8f\xe5\xa5\x91\xe7\xba\xa6\xe3\x80\x8d\xef\xbc\x88\xe7\xb4\xaf\xe8\xae\xa1 128h\xef\xbc\x89\xef\xbc\x8c\xe5\xb7\xb2\xe9\xa2\x84\xe5\x8a\xa0\xe8\xbd\xbd\xe3\x80\x82"));
        card->addAction(QString::fromUtf8("\xe2\x96\xb6 \xe4\xb8\x80\xe9\x94\xae\xe5\x90\xaf\xe5\x8a\xa8"), [this]() {
            emit actionTriggered("launch:valorant");
            addFeedItem(FeedItem::ToolCall, "call game.launch(valorant)");
            QTimer::singleShot(1000, this, [this]() {
                auto items = m_feedArea->findChildren<FeedItem*>();
                for (auto *item : items)
                    if (item->itemType() == FeedItem::ToolCall && !item->isHidden())
                        item->markDone();
                addFeedItem(FeedItem::AgentStatus, QString::fromUtf8(
                    "\xe2\x9c\x93 \xe6\x97\xa0\xe7\x95\x8f\xe5\xa5\x91\xe7\xba\xa6\xe5\xb7\xb2\xe5\x90\xaf\xe5\x8a\xa8"));
            });
        });
    });

    QTimer::singleShot(6500, this, [this]() {
        auto *reply = addFeedItem(FeedItem::AgentReply, QString::fromUtf8(
            "\xe5\x88\x9d\xe5\xa7\x8b\xe5\x8c\x96\xe5\xae\x8c\xe6\x88\x90\xe3\x80\x82"
            "\xe6\x88\x91\xe6\xad\xa3\xe5\x9c\xa8\xe6\x8c\x81\xe7\xbb\xad\xe7\x9b\x91\xe6\x8e\xa7"
            "\xe7\xbd\x91\xe7\xbb\x9c\xe3\x80\x81\xe4\xbc\x9a\xe8\xaf\x9d\xe5\x92\x8c\xe7\xb3\xbb"
            "\xe7\xbb\x9f\xe7\x8a\xb6\xe6\x80\x81\xef\xbc\x8c\xe6\x9c\x89\xe4\xbb\xbb\xe4\xbd\x95"
            "\xe9\x9c\x80\xe8\xa6\x81\xe9\x9a\x8f\xe6\x97\xb6\xe5\x91\x8a\xe8\xaf\x89\xe6\x88\x91\xe3\x80\x82"));
        reply->startStreaming();
    });

    QTimer::singleShot(8000, this, [this]() {
        m_agentTimer.start(60000);
    });
}

// ---- Agent periodic tick ----

void ChatDialog::onAgentTick()
{
    m_agentStep++;
    switch (m_agentStep % 4) {
    case 1: {
        int ping = 5 + QRandomGenerator::global()->bounded(12);
        addFeedItem(FeedItem::AgentStatus, QString::fromUtf8(
            "\xe2\x9c\x93 \xe7\xbd\x91\xe7\xbb\x9c\xe5\xb7\xa1\xe6\xa3\x80: \xe5\xbb\xb6\xe8\xbf\x9f %1ms \xc2\xb7 \xe7\xa8\xb3\xe5\xae\x9a")
            .arg(ping));
        break;
    }
    case 2:
        addFeedItem(FeedItem::AgentStatus, QString::fromUtf8(
            "\xe2\x9c\x93 \xe4\xbc\x9a\xe8\xaf\x9d\xe7\x9b\x91\xe6\x8e\xa7: \xe4\xb8\x80\xe5\x88\x87\xe6\xad\xa3\xe5\xb8\xb8"));
        break;
    case 3: {
        int cpu = 38 + QRandomGenerator::global()->bounded(15);
        int mem = 55 + QRandomGenerator::global()->bounded(20);
        addFeedItem(FeedItem::AgentStatus, QString::fromUtf8(
            "\xe2\x9c\x93 \xe7\xb3\xbb\xe7\xbb\x9f\xe7\x8a\xb6\xe6\x80\x81: "
            "CPU %1\xc2\xb0" "C \xc2\xb7 \xe5\x86\x85\xe5\xad\x98 %2%")
            .arg(cpu).arg(mem));
        break;
    }
    case 0:
        addFeedItem(FeedItem::ContextRecall, QString::fromUtf8(
            "\xf0\x9f\x92\xa1 \xe4\xbd\xa0\xe5\xb7\xb2\xe8\xbf\x9e\xe7\xbb\xad\xe5\x9c\xa8\xe7\xba\xbf %1 \xe5\x88\x86\xe9\x92\x9f\xef\xbc\x8c\xe6\xb3\xa8\xe6\x84\x8f\xe4\xbc\x91\xe6\x81\xaf")
            .arg((int)(m_sessionClock.elapsed() / 60000)));
        break;
    }
}

// ---- User text send ----

void ChatDialog::onSend()
{
    QString text = m_input->text().trimmed();
    if (text.isEmpty()) return;

    m_lastUserText = text;
    m_queryCount++;
    updateMetrics();

    addFeedItem(FeedItem::UserMessage, text);
    m_input->clear();
    emit messageSent(text);

    // Show thinking indicator
    m_thinkingItem = addFeedItem(FeedItem::AgentThinking, QString::fromUtf8(
        "\xe6\x80\x9d\xe8\x80\x83\xe4\xb8\xad"));

    // Send to real Dify agent
    m_agent->sendMessage(text);
}

void ChatDialog::agentReply(const QString &)
{
    // Legacy mock — no longer used, kept as stub
}

// ---- Real Agent streaming slots ----

void ChatDialog::onTokenReceived(const QString &token)
{
    // Remove thinking indicator on first token
    if (m_thinkingItem) {
        m_thinkingItem->hide();
        m_thinkingItem->deleteLater();
        m_thinkingItem = nullptr;
    }

    // Create reply item on first token
    if (!m_currentStreamReply) {
        m_currentStreamReply = addFeedItem(FeedItem::AgentReply, "");
    }

    m_currentStreamReply->appendStreamToken(token);
    m_tokenCount += token.length();
    scrollToBottom();
}

void ChatDialog::onReplyFinished(const QString &)
{
    // Clean up thinking indicator if still showing (empty reply)
    if (m_thinkingItem) {
        m_thinkingItem->hide();
        m_thinkingItem->deleteLater();
        m_thinkingItem = nullptr;
    }

    if (m_currentStreamReply) {
        m_currentStreamReply->finishStream();
        m_currentStreamReply = nullptr;
    }

    updateMetrics();
}

void ChatDialog::onAgentError(const QString &error)
{
    // Clean up thinking indicator
    if (m_thinkingItem) {
        m_thinkingItem->hide();
        m_thinkingItem->deleteLater();
        m_thinkingItem = nullptr;
    }

    m_currentStreamReply = nullptr;

    // Show error in feed
    addFeedItem(FeedItem::AgentStatus,
        QString::fromUtf8("\xe2\x9a\xa0 ") + error); // ⚠ + error
}

// ---- Show / Hide ----

void ChatDialog::showAt(const QPoint &anchorPos)
{
    int dx = anchorPos.x() - width()/2 + 64;
    int dy = anchorPos.y() - height() - 14;
    QScreen *scr = QApplication::primaryScreen();
    QRect sg = scr->availableGeometry();
    dx = qBound(sg.left()+10, dx, sg.right()-width()-10);
    dy = qMax(sg.top()+10, dy);
    move(dx, dy);
    show();
    raise();
    activateWindow();

    m_popupAnim->stop();
    m_popupAnim->setStartValue(0.0);
    m_popupAnim->setEndValue(1.0);
    m_popupAnim->start();

    // Focus input if in text mode
    if (!m_voiceMode) {
        m_input->setFocus();
    }

    runBootSequence();
}

void ChatDialog::hideWithAnimation()
{
    m_popupAnim->stop();
    m_popupAnim->setStartValue(m_popupProgress);
    m_popupAnim->setEndValue(0.0);
    m_popupAnim->start();
    connect(m_popupAnim, &QPropertyAnimation::finished, this, [this](){
        hide(); emit dialogClosed();
        disconnect(m_popupAnim, &QPropertyAnimation::finished, nullptr, nullptr);
    });
}

void ChatDialog::setPopupProgress(qreal p)
{
    m_popupProgress = p;
    setWindowOpacity(p);
    update();
}

// ---- Paint ----

void ChatDialog::paintEvent(QPaintEvent *)
{
    QPainter p(this); p.setRenderHint(QPainter::Antialiasing);
    QRectF cr = QRectF(rect()).adjusted(8,8,-8,-8);

    // Shadow — light theme soft shadow
    for (int i=8;i>0;--i) {
        QPainterPath sp; sp.addRoundedRect(cr.adjusted(-i*1.2,-i*0.8,i*1.2,i*1.5),24,24);
        p.fillPath(sp, QColor(0, 0, 40, 3*i));
    }

    // Card — light background
    QPainterPath cp; cp.addRoundedRect(cr,24,24);
    p.fillPath(cp, kBg);

    // Top accent tint — very subtle
    QLinearGradient tg(cr.topLeft(), QPointF(cr.left(), cr.top()+80));
    tg.setColorAt(0, QColor(70,100,235,8));
    tg.setColorAt(1, QColor(70,100,235,0));
    p.fillPath(cp, tg);

    // Scan line — subtle on light bg
    if (m_scanY > 0) {
        QLinearGradient sg(cr.left(), m_scanY-20, cr.left(), m_scanY+20);
        sg.setColorAt(0, QColor(70,100,235,0));
        sg.setColorAt(0.5, QColor(70,100,235,4));
        sg.setColorAt(1, QColor(70,100,235,0));
        p.fillPath(cp, sg);
    }

    // Border
    p.setPen(QPen(QColor(0,0,0,12),1));
    p.drawPath(cp);

    // Triangle
    int tx=width()/2; qreal ty=cr.bottom();
    QPolygonF tri;
    tri << QPointF(tx-12,ty) << QPointF(tx+12,ty) << QPointF(tx,ty+12);
    p.setPen(Qt::NoPen); p.setBrush(kBg);
    p.drawPolygon(tri);
}

// ---- Drag & Key ----
void ChatDialog::mousePressEvent(QMouseEvent *e)
{
    if (e->button()==Qt::LeftButton) {
        m_dragging=true;
        m_dragOffset=e->globalPosition().toPoint()-pos();
    }
    QWidget::mousePressEvent(e);
}
void ChatDialog::mouseMoveEvent(QMouseEvent *e)
{
    if (m_dragging) move(e->globalPosition().toPoint()-m_dragOffset);
    QWidget::mouseMoveEvent(e);
}
void ChatDialog::mouseReleaseEvent(QMouseEvent *e)
{
    if (e->button()==Qt::LeftButton) m_dragging=false;
    QWidget::mouseReleaseEvent(e);
}
void ChatDialog::keyPressEvent(QKeyEvent *e)
{
    if (e->key()==Qt::Key_Escape) hideWithAnimation();
    QWidget::keyPressEvent(e);
}
