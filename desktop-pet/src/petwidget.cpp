#include "petwidget.h"
#include <QPainter>
#include <QPainterPath>
#include <QMouseEvent>
#include <QScreen>
#include <QApplication>
#include <QRandomGenerator>
#include <QContextMenuEvent>
#include <QRadialGradient>
#include <QtMath>

PetWidget::PetWidget(QWidget *parent)
    : QWidget(parent)
{
    setupWindow();
    setupContextMenu();

    // Load sprite animations
    m_animation.loadState("idle", "idle", 6);
    m_animation.loadState("walk", "walk", 6);
    m_animation.loadState("run", "run", 6);
    m_animation.loadState("sit", "sit", 6);
    m_animation.loadState("blink", "blink", 6);
    m_animation.loadState("stretch", "stretch", 6);
    m_animation.loadState("groom", "groom", 6);
    m_animation.loadState("sleep", "sleep", 6);
    m_animation.loadState("paw", "paw", 6);
    m_animation.setState("idle");

    connect(&m_frameTimer, &QTimer::timeout, this, &PetWidget::onAnimationFrame);
    m_frameTimer.start(100);

    connect(&m_idleTimer, &QTimer::timeout, this, &PetWidget::onIdleAction);
    m_idleTimer.start(5000);

    connect(&m_timeCheckTimer, &QTimer::timeout, this, &PetWidget::onTimeCheck);
    m_timeCheckTimer.start(60000);

    connect(&m_proactiveTimer, &QTimer::timeout, this, &PetWidget::onProactiveThink);
    m_proactiveTimer.start(180000);  // first proactive after 3 min

    // Fixed position: bottom-right corner
    anchorToBottomRight();

    m_glowClock.start();
    m_sessionClock.start();

    // Create components
    m_miniBar = new MiniBar();
    m_miniBar->updateTime(m_remainMinutes);
    m_miniBar->updatePing(8);
    connect(m_miniBar, &MiniBar::lockRequested, this, &PetWidget::lockScreen);
    connect(m_miniBar, &MiniBar::expandRequested, this, &PetWidget::toggleChat);

    m_lockScreen = new LockScreen();
    connect(m_lockScreen, &LockScreen::unlocked, this, [this]() {
        m_idleFrames = 0;
        if (m_state == State::Sleeping) m_state = State::Idle;
    });

    m_alertBubble = new AlertBubble();
    m_speechBubble = new SpeechBubble();

    // Game overlay — hidden by default, shown only during fullscreen games
    m_gameOverlay = new GameOverlay();
    m_gameOverlay->updateTime(m_remainMinutes);
    m_gameOverlay->updatePing(8);
    connect(m_gameOverlay, &GameOverlay::agentRequested, this, &PetWidget::toggleChat);

    // Simulate ping
    auto *pingTimer = new QTimer(this);
    connect(pingTimer, &QTimer::timeout, this, [this]() {
        int ping = 5 + QRandomGenerator::global()->bounded(15);
        m_miniBar->updatePing(ping);
        m_gameOverlay->updatePing(ping);
    });
    pingTimer->start(3000);

    // First proactive greeting after 5 seconds
    QTimer::singleShot(5000, this, [this]() {
        if (!m_chatVisible) {
            m_speechBubble->showMessage(
                QString::fromUtf8(
                    "欢迎回来！"
                    "点我开始对话 💬"),
                // 欢迎回来！点我开始对话 💬
                pos(), 6000);
        }
    });
}

PetWidget::~PetWidget() = default;

void PetWidget::setupWindow()
{
    setWindowFlags(Qt::FramelessWindowHint
                   | Qt::WindowStaysOnTopHint
                   | Qt::Tool);
    setAttribute(Qt::WA_TranslucentBackground);
    setAttribute(Qt::WA_ShowWithoutActivating);
    setAttribute(Qt::WA_MacAlwaysShowToolWindow);
    setFixedSize(160, 140);
}

void PetWidget::setupContextMenu()
{
    m_contextMenu = new QMenu(this);
    m_contextMenu->addAction(
        QStringLiteral("🔒 暂离锁屏"),
        this, &PetWidget::lockScreen);
    m_contextMenu->addSeparator();
    // 站起来
    m_contextMenu->addAction(
        QStringLiteral("🐱 站起来"), [this]() {
        m_state = State::Idle; m_idleFrames = 0; m_actionFrames = 0;
    });
    // 坐下
    m_contextMenu->addAction(
        QStringLiteral("🪑 坐下"), [this]() {
        m_state = State::Sitting; m_idleFrames = 0; m_actionFrames = 0;
    });
    // 眨眼
    m_contextMenu->addAction(
        QStringLiteral("😉 眨眼"), [this]() {
        m_state = State::Blinking; m_idleFrames = 0; m_actionFrames = 12;
    });
    // 伸懒腰
    m_contextMenu->addAction(
        QStringLiteral("💪 伸懒腰"), [this]() {
        m_state = State::Stretching; m_idleFrames = 0; m_actionFrames = 18;
    });
    // 舔毛
    m_contextMenu->addAction(
        QStringLiteral("🐾 舔毛"), [this]() {
        m_state = State::Grooming; m_idleFrames = 0; m_actionFrames = 18;
    });
    // 招手
    m_contextMenu->addAction(
        QStringLiteral("👋 招手"), [this]() {
        m_state = State::Pawing; m_idleFrames = 0; m_actionFrames = 12;
    });
    m_contextMenu->addSeparator();
    m_contextMenu->addAction(
        QStringLiteral("退出"), this, &PetWidget::quit);
}

void PetWidget::drawAIGlow(QPainter &painter)
{
    qreal elapsed = m_glowClock.elapsed() / 1000.0;
    qreal pulse = 0.3 + 0.15 * qSin(elapsed * 2.0);

    QColor glowColor(100, 130, 255, (int)(pulse * 80));
    QPointF center(width() / 2.0, height() / 2.0 + 4);
    QRadialGradient glow(center, 68);
    glow.setColorAt(0.6, QColor(100, 130, 255, 0));
    glow.setColorAt(0.82, glowColor);
    glow.setColorAt(1.0, QColor(100, 130, 255, 0));

    painter.setPen(Qt::NoPen);
    painter.setBrush(glow);
    painter.drawEllipse(center, 68, 68);

    qreal dotPulse = 0.6 + 0.4 * qSin(elapsed * 3.0);
    QColor dotColor(100, 130, 255, (int)(dotPulse * 255));
    painter.setBrush(dotColor);
    painter.drawEllipse(QPointF(width() - 30, height() - 30), 4, 4);
    painter.setPen(Qt::NoPen);
    painter.setBrush(QColor(100, 130, 255, (int)(dotPulse * 60)));
    painter.drawEllipse(QPointF(width() - 30, height() - 30), 7, 7);
}

void PetWidget::paintEvent(QPaintEvent *)
{
    QPainter painter(this);
    painter.setRenderHint(QPainter::Antialiasing);

    // AI glow removed per user request

    switch (m_state) {
    case State::Idle:       m_animation.setState("idle");    break;
    case State::Sitting:    m_animation.setState("sit");     break;
    case State::Blinking:   m_animation.setState("blink");   break;
    case State::Stretching: m_animation.setState("stretch"); break;
    case State::Grooming:   m_animation.setState("groom");   break;
    case State::Pawing:     m_animation.setState("paw");     break;
    case State::Sleeping:   m_animation.setState("sleep");   break;
    }

    QPixmap frame = m_animation.currentFrame();
    if (!frame.isNull()) {
        int ox = (width() - frame.width()) / 2;
        int oy = (height() - frame.height()) / 2 + 2;

        if (m_direction < 0) {
            painter.drawPixmap(ox, oy, frame.transformed(QTransform().scale(-1, 1)));
        } else {
            painter.drawPixmap(ox, oy, frame);
        }

        // Zzz overlay for sleeping
        if (m_state == State::Sleeping) {
            QFont f = font();
            f.setPixelSize(16);
            painter.setFont(f);
            painter.setPen(QColor(150, 180, 255, 180));
            int zOff = (m_animation.frameIndex() % 3) * 4;
            painter.drawText(ox + frame.width() - 50, oy + 16 - zOff, "z");
            painter.drawText(ox + frame.width() - 40, oy + 8 - zOff, "z");
            painter.drawText(ox + frame.width() - 30, oy - zOff, "Z");
        }
    }
}

void PetWidget::mousePressEvent(QMouseEvent *event)
{
    if (event->button() == Qt::LeftButton) {
        if (m_state == State::Sleeping) {
            m_state = State::Idle;
            m_idleFrames = 0;
            m_speechBubble->showMessage(
                QString::fromUtf8("嘿...我醒了！"
                    "有什么需要帮"
                    "忙的吗？"),
                pos(), 4000);
            update();
            return;
        }
        toggleChat();
    }
}

void PetWidget::mouseMoveEvent(QMouseEvent *)
{
    // Cat is fixed — no dragging
}

void PetWidget::mouseReleaseEvent(QMouseEvent *)
{
    // Cat is fixed — no dragging
}

void PetWidget::toggleChat()
{
    if (m_chatVisible && m_chatDialog) {
        m_chatDialog->hideWithAnimation();
        m_chatVisible = false;
        return;
    }

    if (!m_chatDialog) {
        m_chatDialog = new WebChatWindow(this);
        connect(m_chatDialog, &WebChatWindow::dialogClosed, this, [this]() {
            m_chatVisible = false;
        });
        connect(m_chatDialog, &WebChatWindow::actionTriggered, this, [this](const QString &action) {
            if (action == "lock") lockScreen();
        });
    }

    m_chatDialog->showAt(pos());
    m_chatVisible = true;
}

void PetWidget::lockScreen()
{
    m_lockScreen->activate();
}

void PetWidget::contextMenuEvent(QContextMenuEvent *event)
{
    m_contextMenu->exec(event->globalPos());
}

void PetWidget::changeEvent(QEvent *event)
{
    QWidget::changeEvent(event);
}

void PetWidget::onAnimationFrame()
{
    // Timed actions auto-return to idle
    if (m_state == State::Blinking || m_state == State::Stretching ||
        m_state == State::Grooming || m_state == State::Pawing) {
        if (m_actionFrames > 0) {
            m_actionFrames--;
        } else {
            m_state = State::Idle;
            m_idleFrames = 0;
        }
    }

    if (m_state == State::Idle || m_state == State::Sitting)
        m_idleFrames++;

    if (m_state == State::Idle && m_idleFrames > kSleepAfterFrames)
        m_state = State::Sleeping;

    m_glowFrame++;
    m_animation.advance();
    update();
}

void PetWidget::onIdleAction()
{
    if (m_state == State::Sleeping) return;
    // Don't interrupt an active timed action
    if (m_actionFrames > 0) return;

    int action = QRandomGenerator::global()->bounded(10);
    switch (action) {
    case 0: // Sit down
        m_state = State::Sitting;
        m_idleFrames = 0;
        break;
    case 1: // Blink
        m_state = State::Blinking;
        m_idleFrames = 0;
        m_actionFrames = 12;
        break;
    case 2: // Stretch
        m_state = State::Stretching;
        m_idleFrames = 0;
        m_actionFrames = 18;
        break;
    case 3: // Groom
        m_state = State::Grooming;
        m_idleFrames = 0;
        m_actionFrames = 18;
        break;
    case 4: // Paw wave
        m_state = State::Pawing;
        m_idleFrames = 0;
        m_actionFrames = 12;
        break;
    case 5: // Stand up from sitting
        m_state = State::Idle;
        m_idleFrames = 0;
        break;
    case 6: // Flip direction
        m_direction = -m_direction;
        break;
    default: // Stay in current state
        break;
    }

    m_idleTimer.setInterval(QRandomGenerator::global()->bounded(3000, 8000));
}

void PetWidget::onTimeCheck()
{
    m_remainMinutes--;
    if (m_remainMinutes < 0) m_remainMinutes = 0;

    m_miniBar->updateTime(m_remainMinutes);
    m_gameOverlay->updateTime(m_remainMinutes);

    if (m_remainMinutes == 30 && !m_warned30) {
        m_warned30 = true;
        m_alertBubble->showAlert(
            QString::fromUtf8("⚠ 余额不多"
                "了，剩余 30 分钟"),
            AlertBubble::Warning, pos());
    }
    if (m_remainMinutes == 10 && !m_warned10) {
        m_warned10 = true;
        m_alertBubble->showAlert(
            QString::fromUtf8("⚠ 即将下机"
                "！仅剩 10 分钟"),
            AlertBubble::Urgent, pos());
    }
}

void PetWidget::onFocusCheck()
{
    // Disabled for now — game overlay managed manually
}

void PetWidget::onProactiveThink()
{
    if (m_chatVisible || m_state == State::Sleeping) return;
    if (m_speechBubble->isVisible()) return;

    m_proactiveCount++;
    int sessionMin = (int)(m_sessionClock.elapsed() / 60000);

    static const struct {
        int minSession;
        int trigger;
        const char *msg;
    } proactiveRules[] = {
        {0, 1, "网络状态稳定，延迟 8ms ✓"},
        {55, 2, "已连续在线 1 小时，注意休息哦~"},
        {15, 3, "检测到你还没点餐，要来杯咖啡吗？"},
        {5, 4, "今日签到可获得 20 经验，别忘了~"},
        {2, 5, "本店热门：无畏契约 23人在玩"},
        {0, 6, "系统运行正常，" "CPU 温度适中 ✓"},
    };

    int count = 6;
    int idx = (m_proactiveCount - 1) % count;

    if (sessionMin >= proactiveRules[idx].minSession) {
        m_speechBubble->showMessage(
            QString::fromUtf8(proactiveRules[idx].msg),
            pos(), 5000);
    }

    m_proactiveTimer.setInterval(
        QRandomGenerator::global()->bounded(180000, 360000));  // 3-6 min
}

void PetWidget::anchorToBottomRight()
{
    QScreen *screen = QApplication::primaryScreen();
    QRect sg = screen->availableGeometry();
    move(sg.right() - width() - 20, sg.bottom() - height());
}

void PetWidget::quit()
{
    QApplication::quit();
}
