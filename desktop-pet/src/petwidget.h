#ifndef PETWIDGET_H
#define PETWIDGET_H

#include <QWidget>
#include <QPoint>
#include <QTimer>
#include <QMenu>
#include <QElapsedTimer>
#include <QShortcut>
#include "petanimation.h"
#include "webchatwindow.h"
#include "minibar.h"
#include "lockscreen.h"
#include "alertbubble.h"
#include "speechbubble.h"
#include "gameoverlay.h"

// ============================================================
//  PetWidget — 桌面宠物主窗口
//  负责宠物动画、拖拽移动、右键菜单、各子界面的生命周期管理
// ============================================================

class PetWidget : public QWidget
{
    Q_OBJECT

public:
    explicit PetWidget(QWidget *parent = nullptr);
    ~PetWidget() override;

protected:
    // 绘制宠物精灵图和 AI 光晕效果
    void paintEvent(QPaintEvent *event) override;

    // 按下鼠标：区分拖拽起点 / 点击打开对话框
    void mousePressEvent(QMouseEvent *event) override;

    // 拖拽中：随鼠标实时移动窗口位置
    void mouseMoveEvent(QMouseEvent *event) override;

    // 松开鼠标：结束拖拽，短距离点击触发对话
    void mouseReleaseEvent(QMouseEvent *event) override;

    // 右键菜单：弹出动作列表（锁屏、站起、坐下等）
    void contextMenuEvent(QContextMenuEvent *event) override;

    // 监听窗口激活状态变化（用于检测游戏全屏切换）
    void changeEvent(QEvent *event) override;

private slots:
    // 动画帧定时器回调，推进宠物精灵动画
    void onAnimationFrame();

    // 空闲行为定时器回调，随机切换宠物动作（坐下、伸懒腰等）
    void onIdleAction();

    // 时间检查定时器回调，检测余额不足时触发警告气泡
    void onTimeCheck();

    // 主动消息定时器回调，根据场景规则推送主动提示
    void onProactiveThink();

    // 焦点检查定时器回调，检测用户是否进入/退出全屏游戏
    void onFocusCheck();

    // 切换对话框显示/隐藏
    void toggleChat();

    // 触发锁屏界面
    void lockScreen();

    // 退出程序
    void quit();

private:
    // 初始化窗口属性（无边框、置顶、透明背景等）
    void setupWindow();

    // 创建右键上下文菜单及各菜单项
    void setupContextMenu();

    // 绘制宠物周围的 AI 呼吸光晕
    void drawAIGlow(QPainter &painter);

    // 将窗口定位到屏幕右下角
    void anchorToBottomRight();

    PetAnimation m_animation;          // 精灵动画控制器
    QTimer m_frameTimer;               // 动画帧定时器（~60fps）
    QTimer m_idleTimer;                // 空闲行为触发定时器
    QTimer m_timeCheckTimer;           // 余额/时间检查定时器
    QTimer m_proactiveTimer;           // 主动消息推送定时器
    QTimer m_focusCheckTimer;          // 全屏/焦点检测定时器
    QMenu *m_contextMenu;
    WebChatWindow *m_chatDialog = nullptr;
    MiniBar *m_miniBar = nullptr;
    LockScreen *m_lockScreen = nullptr;
    AlertBubble *m_alertBubble = nullptr;
    SpeechBubble *m_speechBubble = nullptr;
    GameOverlay *m_gameOverlay = nullptr;
    bool m_chatVisible = false;

    // 拖拽状态
    bool m_dragging = false;
    bool m_wasDragged = false;
    QPoint m_dragOffset;

    // 宠物动作状态
    enum class State { Idle, Sitting, Blinking, Stretching, Grooming, Pawing, Sleeping };
    State m_state = State::Idle;
    int m_direction = 1;
    int m_actionFrames = 0;  // 当前动作剩余帧数

    // 空闲/睡眠计时
    int m_idleFrames = 0;
    static const int kSleepAfterFrames = 1200;  // 超过此帧数进入睡眠状态

    // AI 光晕动画
    QElapsedTimer m_glowClock;
    int m_glowFrame = 0;

    // 余额时间模拟（分钟）
    int m_remainMinutes = 192;
    bool m_warned30 = false;  // 是否已触发 30 分钟警告
    bool m_warned10 = false;  // 是否已触发 10 分钟警告

    // 主动消息追踪
    int m_proactiveCount = 0;
    QElapsedTimer m_sessionClock;

    // 全屏游戏检测
    bool m_userInGame = false;
    QElapsedTimer m_gameStartClock;
};

#endif // PETWIDGET_H
