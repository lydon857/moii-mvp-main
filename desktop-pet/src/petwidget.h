#ifndef PETWIDGET_H
#define PETWIDGET_H

#include <QWidget>
#include <QPoint>
#include <QTimer>
#include <QMenu>
#include <QElapsedTimer>
#include <QShortcut>
#include "petanimation.h"
#include "chatdialog.h"
#include "minibar.h"
#include "lockscreen.h"
#include "alertbubble.h"
#include "speechbubble.h"
#include "gameoverlay.h"

class PetWidget : public QWidget
{
    Q_OBJECT

public:
    explicit PetWidget(QWidget *parent = nullptr);
    ~PetWidget() override;

protected:
    void paintEvent(QPaintEvent *event) override;
    void mousePressEvent(QMouseEvent *event) override;
    void mouseMoveEvent(QMouseEvent *event) override;
    void mouseReleaseEvent(QMouseEvent *event) override;
    void contextMenuEvent(QContextMenuEvent *event) override;
    void changeEvent(QEvent *event) override;

private slots:
    void onAnimationFrame();
    void onIdleAction();
    void onTimeCheck();
    void onProactiveThink();
    void onFocusCheck();
    void toggleChat();
    void lockScreen();
    void quit();

private:
    void setupWindow();
    void setupContextMenu();
    void drawAIGlow(QPainter &painter);

    PetAnimation m_animation;
    QTimer m_frameTimer;
    QTimer m_idleTimer;
    QTimer m_timeCheckTimer;
    QTimer m_proactiveTimer;
    QTimer m_focusCheckTimer;  // detect fullscreen / app switch
    QMenu *m_contextMenu;
    ChatDialog *m_chatDialog = nullptr;
    MiniBar *m_miniBar = nullptr;
    LockScreen *m_lockScreen = nullptr;
    AlertBubble *m_alertBubble = nullptr;
    SpeechBubble *m_speechBubble = nullptr;
    GameOverlay *m_gameOverlay = nullptr;
    bool m_chatVisible = false;

    // Drag
    bool m_dragging = false;
    bool m_wasDragged = false;
    QPoint m_dragOffset;

    // Pet state
    enum class State { Idle, Sitting, Blinking, Stretching, Grooming, Pawing, Sleeping };
    State m_state = State::Idle;
    int m_direction = 1;
    int m_actionFrames = 0;  // frames remaining for timed actions

    void anchorToBottomRight();

    // Idle / sleep
    int m_idleFrames = 0;
    static const int kSleepAfterFrames = 1200;

    // AI glow
    QElapsedTimer m_glowClock;
    int m_glowFrame = 0;

    // Time simulation
    int m_remainMinutes = 192;
    bool m_warned30 = false;
    bool m_warned10 = false;

    // Proactive message tracking
    int m_proactiveCount = 0;
    QElapsedTimer m_sessionClock;

    // Focus tracking — detect when user returns from game
    bool m_userInGame = false;
    QElapsedTimer m_gameStartClock;
};

#endif // PETWIDGET_H
