#ifndef CHATDIALOG_H
#define CHATDIALOG_H

#include <QWidget>
#include <QVBoxLayout>
#include <QHBoxLayout>
#include <QScrollArea>
#include <QLineEdit>
#include <QPushButton>
#include <QLabel>
#include <QPropertyAnimation>
#include <QTimer>
#include <QElapsedTimer>
#include <QStackedWidget>

class AgentClient; // forward declare
class AlertBubble; // forward declare

// ============================================================
//  FeedItem — Agent 活动流中的单条消息气泡
//  支持静态文字、流式打字机效果、操作按钮卡片等多种形态
// ============================================================

class FeedItem : public QWidget
{
    Q_OBJECT
public:
    // 消息类型枚举
    enum Type {
        AgentStatus,    // 系统状态日志行
        AgentThinking,  // Agent 思考中（动画波形）
        AgentReply,     // Agent 回复内容
        UserMessage,    // 用户文字输入
        UserVoice,      // 用户语音输入（波形气泡）
        ActionCard,     // 带操作按钮的卡片
        SessionCard,    // 会话信息栏
        ToolCall,       // Agent 调用工具
        ContextRecall,  // Agent 召回上下文记忆
        ChainStep,      // 思维链步骤
    };

    // 构造一条消息气泡，指定类型和初始文字
    FeedItem(Type type, const QString &text, QWidget *parent = nullptr);

    // 添加一个操作按钮到卡片底部（仅 ActionCard 类型有效）
    void addAction(const QString &label, const std::function<void()> &callback);

    // 开始流式打字机动画（Agent 回复逐字显示）
    void startStreaming();

    // 追加一个流式 token（每次收到新字符时调用）
    void appendStreamToken(const QString &token);

    // 结束流式动画，显示完整文字
    void finishStream();

    // 直接设置完整文字（非流式场景）
    void setFullText(const QString &text);

    // 将气泡标记为已完成状态（停止动画）
    void markDone();

    // 获取当前消息类型
    Type itemType() const { return m_type; }

signals:
    // 流式动画播放完毕时触发
    void streamFinished();

protected:
    // 绘制气泡外观（背景、文字、图标等）
    void paintEvent(QPaintEvent *event) override;

private slots:
    // 流式打字机定时器回调，每次显示下一个字符
    void onStreamTick();

    // 思考动画省略号更新回调
    void onDotsUpdate();

private:
    // 重新计算并调整气泡尺寸以适应文字内容
    void recalcSize();

    Type m_type;
    QString m_fullText;
    QString m_displayText;
    int m_streamIdx = 0;
    bool m_streaming = false;
    bool m_done = false;

    QTimer m_streamTimer;
    QTimer m_dotsTimer;
    int m_dots = 0;

    QHBoxLayout *m_actionLayout = nullptr;
};

// ============================================================
//  VoiceButton — 大号脉冲麦克风按钮
//  按住录音，松开停止，带呼吸动画效果
// ============================================================

class VoiceButton : public QWidget
{
    Q_OBJECT
public:
    explicit VoiceButton(QWidget *parent = nullptr);

    // 当前是否正在监听（按住状态）
    bool isListening() const { return m_listening; }

signals:
    // 按下时触发，开始录音
    void pressed();

    // 松开时触发，停止录音
    void released();

protected:
    // 绘制麦克风图标和脉冲动画圆圈
    void paintEvent(QPaintEvent *event) override;

    // 按下鼠标，进入监听状态
    void mousePressEvent(QMouseEvent *event) override;

    // 松开鼠标，退出监听状态
    void mouseReleaseEvent(QMouseEvent *event) override;

private:
    bool m_listening = false;
    QTimer m_pulseTimer;
    int m_pulse = 0;
};

// ============================================================
//  ChatDialog — Agent 对话主界面
//  包含消息流、文字/语音输入切换、快捷操作按钮
// ============================================================

class ChatDialog : public QWidget
{
    Q_OBJECT
    Q_PROPERTY(qreal popupProgress READ popupProgress WRITE setPopupProgress)

public:
    // 构造对话框，anchorWidget 为定位参考控件（宠物窗口）
    explicit ChatDialog(QWidget *anchorWidget, QWidget *parent = nullptr);

    // 在指定锚点位置弹出对话框（带入场动画）
    void showAt(const QPoint &anchorPos);

    // 收起对话框（带退场动画）
    void hideWithAnimation();

    // 弹出进度属性（0.0 收起 ~ 1.0 完全展开），供动画使用
    qreal popupProgress() const { return m_popupProgress; }
    void setPopupProgress(qreal p);

signals:
    // 用户发送了一条消息（文字内容）
    void messageSent(const QString &text);

    // 对话框被关闭
    void dialogClosed();

    // 用户触发了某个快捷操作（action 为操作标识符）
    void actionTriggered(const QString &action);

protected:
    // 绘制对话框背景、边框、扫描线等视觉效果
    void paintEvent(QPaintEvent *event) override;

    // 按 Escape 关闭对话框
    void keyPressEvent(QKeyEvent *event) override;

    // 开始拖拽移动对话框
    void mousePressEvent(QMouseEvent *event) override;

    // 拖拽中，跟随鼠标移动
    void mouseMoveEvent(QMouseEvent *event) override;

    // 结束拖拽
    void mouseReleaseEvent(QMouseEvent *event) override;

private slots:
    // 用户点击发送按钮或按回车，提交文字消息
    void onSend();

    // Agent 模拟回复定时器回调（演示模式）
    void onAgentTick();

    // 按下录音按钮，开始语音输入
    void onVoiceStart();

    // 松开录音按钮，结束语音输入并识别
    void onVoiceEnd();

    // 切换文字/语音输入模式（切换前检查麦克风可用性）
    void toggleInputMode();

    // 收到 Agent 流式回复的一个 token，追加到当前气泡
    void onTokenReceived(const QString &token);

    // Agent 回复完整结束，关闭流式气泡
    void onReplyFinished(const QString &fullReply);

    // Agent 请求出错，在消息流中显示错误提示
    void onAgentError(const QString &error);

private:
    // 向消息流底部追加一条新气泡并返回指针
    FeedItem* addFeedItem(FeedItem::Type type, const QString &text);

    // 滚动消息列表到最底部
    void scrollToBottom();

    // 播放启动引导序列（首次打开时的欢迎动画）
    void runBootSequence();

    // 将用户文字发送给 Agent 并处理回复
    void agentReply(const QString &userText);

    // 刷新顶部网络延迟 / 会话时长等指标显示
    void updateMetrics();

    // 拖拽状态
    bool m_dragging = false;
    QPoint m_dragOffset;

    // 布局组件
    QVBoxLayout *m_mainLayout;
    QScrollArea *m_feedScroll;
    QWidget *m_feedArea;
    QVBoxLayout *m_feedLayout;
    QLabel *m_metricsLabel;

    // 输入模式（false = 文字，true = 语音）
    bool m_voiceMode = false;
    QStackedWidget *m_inputStack;
    // 语音面板
    VoiceButton *m_voiceBtn;
    QPushButton *m_toTextBtn;   // 切换到文字输入
    QLabel *m_voiceHint;
    // 文字面板
    QLineEdit *m_input;
    QPushButton *m_sendBtn;
    QPushButton *m_toVoiceBtn;  // 切换到语音输入

    // Agent 相关
    AgentClient *m_agent = nullptr;
    FeedItem *m_thinkingItem = nullptr;
    FeedItem *m_currentStreamReply = nullptr;
    QTimer m_agentTimer;
    QElapsedTimer m_sessionClock;
    int m_agentStep = 0;
    bool m_bootDone = false;
    int m_tokenCount = 0;
    int m_queryCount = 0;

    // 弹出动画
    QPropertyAnimation *m_popupAnim;
    qreal m_popupProgress = 0.0;
    QWidget *m_anchorWidget;

    // 界面扫描线动画
    QTimer m_scanTimer;
    int m_scanY = 0;

    // 语音识别模拟
    QTimer m_voiceSimTimer;
    int m_voiceSimStep = 0;

    QString m_lastUserText;

    // 无麦克风等错误时的浮动提示气泡
    AlertBubble *m_alertBubble = nullptr;
};

#endif // CHATDIALOG_H
