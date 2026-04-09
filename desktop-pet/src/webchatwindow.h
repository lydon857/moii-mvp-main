#ifndef WEBCHATWINDOW_H
#define WEBCHATWINDOW_H

#include <QWidget>
#include <QWebEngineView>
#include <QWebChannel>
#include <QPropertyAnimation>
#include "chathttpserver.h"

class AgentClient;

// ============================================================
//  ChatBridge — QObject exposed to JavaScript via QWebChannel
//  JS 调用 bridge.sendMessage() / bridge.triggerAction()
//  Qt 发出 tokenToJS / replyDoneToJS / errorToJS / statusToJS
//  信号，QWebChannel 自动将其投递到 JS 监听回调
// ============================================================
class ChatBridge : public QObject
{
    Q_OBJECT
public:
    explicit ChatBridge(QObject *parent = nullptr) : QObject(parent) {}

signals:
    // Qt → JS（QWebChannel 自动推送）
    void tokenToJS(const QString &token);
    void replyDoneToJS(const QString &fullReply);
    void errorToJS(const QString &error);
    void statusToJS(const QString &msg);

    // JS → Qt（内部转发）
    void messageFromJS(const QString &text);
    void actionFromJS(const QString &action);

public slots:
    // JS 端调用的入口
    void sendMessage(const QString &text)   { emit messageFromJS(text); }
    void triggerAction(const QString &action) { emit actionFromJS(action); }
};

// ============================================================
//  WebChatWindow — 用 QWebEngineView 承载 Web 聊天界面
//  替代原有 Qt 绘制的 ChatDialog，保持相同的对外接口
// ============================================================
class WebChatWindow : public QWidget
{
    Q_OBJECT
    Q_PROPERTY(qreal popupProgress READ popupProgress WRITE setPopupProgress)

public:
    explicit WebChatWindow(QWidget *anchorWidget, QWidget *parent = nullptr);

    // 在锚点附近弹出（带淡入动画）
    void showAt(const QPoint &anchorPos);

    // 收起（带淡出动画）
    void hideWithAnimation();

    qreal popupProgress() const { return m_popupProgress; }
    void setPopupProgress(qreal p);

signals:
    void messageSent(const QString &text);
    void dialogClosed();
    void actionTriggered(const QString &action);

protected:
    void paintEvent(QPaintEvent *event) override;

private:
    QWebEngineView   *m_view       = nullptr;
    QWebChannel      *m_channel   = nullptr;
    ChatBridge       *m_bridge    = nullptr;
    AgentClient      *m_agent     = nullptr;
    ChatHttpServer   *m_httpServer = nullptr;
    QWidget          *m_anchorWidget;

    QPropertyAnimation *m_popupAnim = nullptr;
    qreal               m_popupProgress = 0.0;
};

#endif // WEBCHATWINDOW_H
