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
//  FeedItem — single item in the agent activity stream
// ============================================================

class FeedItem : public QWidget
{
    Q_OBJECT
public:
    enum Type {
        AgentStatus,    // system log line
        AgentThinking,  // animated waveform thinking
        AgentReply,     // agent's conversational reply
        UserMessage,    // user text input
        UserVoice,      // user voice input (waveform bubble)
        ActionCard,     // embedded actionable card
        SessionCard,    // session info bar
        ToolCall,       // agent invoking a tool
        ContextRecall,  // agent recalling context
        ChainStep,      // chain-of-thought step
    };

    FeedItem(Type type, const QString &text, QWidget *parent = nullptr);

    void addAction(const QString &label, const std::function<void()> &callback);
    void startStreaming();
    void appendStreamToken(const QString &token);
    void finishStream();
    void setFullText(const QString &text);
    void markDone();

    Type itemType() const { return m_type; }

signals:
    void streamFinished();

protected:
    void paintEvent(QPaintEvent *event) override;

private slots:
    void onStreamTick();
    void onDotsUpdate();

private:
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
//  VoiceButton — large pulsing mic button
// ============================================================

class VoiceButton : public QWidget
{
    Q_OBJECT
public:
    explicit VoiceButton(QWidget *parent = nullptr);

    bool isListening() const { return m_listening; }

signals:
    void pressed();
    void released();

protected:
    void paintEvent(QPaintEvent *event) override;
    void mousePressEvent(QMouseEvent *event) override;
    void mouseReleaseEvent(QMouseEvent *event) override;

private:
    bool m_listening = false;
    QTimer m_pulseTimer;
    int m_pulse = 0;
};

// ============================================================
//  ChatDialog — Agent feed interface
// ============================================================

class ChatDialog : public QWidget
{
    Q_OBJECT
    Q_PROPERTY(qreal popupProgress READ popupProgress WRITE setPopupProgress)

public:
    explicit ChatDialog(QWidget *anchorWidget, QWidget *parent = nullptr);

    void showAt(const QPoint &anchorPos);
    void hideWithAnimation();

    qreal popupProgress() const { return m_popupProgress; }
    void setPopupProgress(qreal p);

signals:
    void messageSent(const QString &text);
    void dialogClosed();
    void actionTriggered(const QString &action);

protected:
    void paintEvent(QPaintEvent *event) override;
    void keyPressEvent(QKeyEvent *event) override;
    void mousePressEvent(QMouseEvent *event) override;
    void mouseMoveEvent(QMouseEvent *event) override;
    void mouseReleaseEvent(QMouseEvent *event) override;

private slots:
    void onSend();
    void onAgentTick();
    void onVoiceStart();
    void onVoiceEnd();
    void toggleInputMode();
    void onTokenReceived(const QString &token);
    void onReplyFinished(const QString &fullReply);
    void onAgentError(const QString &error);

private:
    FeedItem* addFeedItem(FeedItem::Type type, const QString &text);
    void scrollToBottom();
    void runBootSequence();
    void agentReply(const QString &userText);
    void updateMetrics();

    // Drag
    bool m_dragging = false;
    QPoint m_dragOffset;

    // Layout
    QVBoxLayout *m_mainLayout;
    QScrollArea *m_feedScroll;
    QWidget *m_feedArea;
    QVBoxLayout *m_feedLayout;
    QLabel *m_metricsLabel;

    // Input mode
    bool m_voiceMode = false;
    QStackedWidget *m_inputStack;
    // Voice panel
    VoiceButton *m_voiceBtn;
    QPushButton *m_toTextBtn;   // switch to text
    QLabel *m_voiceHint;
    // Text panel
    QLineEdit *m_input;
    QPushButton *m_sendBtn;
    QPushButton *m_toVoiceBtn;  // switch to voice

    // Agent
    AgentClient *m_agent = nullptr;
    FeedItem *m_thinkingItem = nullptr;
    FeedItem *m_currentStreamReply = nullptr;
    QTimer m_agentTimer;
    QElapsedTimer m_sessionClock;
    int m_agentStep = 0;
    bool m_bootDone = false;
    int m_tokenCount = 0;
    int m_queryCount = 0;

    // Animation
    QPropertyAnimation *m_popupAnim;
    qreal m_popupProgress = 0.0;
    QWidget *m_anchorWidget;

    // Scan line
    QTimer m_scanTimer;
    int m_scanY = 0;

    // Voice simulation
    QTimer m_voiceSimTimer;
    int m_voiceSimStep = 0;

    QString m_lastUserText;

    AlertBubble *m_alertBubble = nullptr;
};

#endif // CHATDIALOG_H
