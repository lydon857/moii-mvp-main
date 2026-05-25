#ifndef WEBCHATWINDOW_H
#define WEBCHATWINDOW_H

#include <QWidget>
#include <QWebEngineView>
#include <QWebEnginePage>
#include <QWebChannel>
#include <QPropertyAnimation>
#include <QSysInfo>
#include <QMessageBox>
#include <QDebug>
#include "chathttpserver.h"

// Qt 6.8+ javaScriptConsoleMessage 是 protected 虚函数，需子类化重写
class ChatWebPage : public QWebEnginePage
{
    Q_OBJECT
public:
    explicit ChatWebPage(QObject *parent = nullptr) : QWebEnginePage(parent) {}
protected:
    void javaScriptConsoleMessage(JavaScriptConsoleMessageLevel level,
                                  const QString &message, int lineNumber,
                                  const QString &sourceID) override
    {
        Q_UNUSED(lineNumber); Q_UNUSED(sourceID);
        const char *tag = (level == ErrorMessageLevel)   ? "[JS][E]" :
                          (level == WarningMessageLevel) ? "[JS][W]" : "[JS][I]";
        qDebug() << tag << message;
    }

    void javaScriptAlert(const QUrl &securityOrigin, const QString &msg) override
    {
        Q_UNUSED(securityOrigin);
        QMessageBox::information(nullptr, QStringLiteral("提示"), msg);
    }
};

// ============================================================
//  ChatBridge — Qt ↔ JavaScript 双向通信桥
//  Vue 端：new QWebChannel(qt.webChannelTransport, cb)
//          → cb.objects.bridge 拿到此对象
//  发消息给 Qt：bridge.sendMessage(text)
//  触发操作：  bridge.triggerAction(action)
//  Qt 发信号给 Vue：emit bridge->pushToJS(data)
// ============================================================
class ChatBridge : public QObject
{
    Q_OBJECT
public:
    explicit ChatBridge(QObject *parent = nullptr) : QObject(parent) {}

    // 注入讯飞配置（由 WebChatWindow 构造时调用）
    void setXunfeiConfig(const QString &appId, const QString &keyId,
                         const QString &keySecret, const QString &wsHost,
                         const QString &wsPath) {
        m_xfAppId = appId; m_xfKeyId = keyId; m_xfKeySecret = keySecret;
        m_xfWsHost = wsHost; m_xfWsPath = wsPath;
    }

signals:
    // Qt → Vue（QWebChannel 自动推送到 JS 监听）
    void pushToJS(const QString &event, const QString &data);

    // Vue → Qt（内部转发给业务层）
    void messageFromJS(const QString &text);
    void actionFromJS(const QString &action);

    // type=1：打开 App
    void openApp(const QString &appName);
    // type=2：语音/键盘切换，status = "voice" | "keyboard"，height=0 表示不改变
    void modeSwitched(const QString &status, int height);
    // type=3：录音结束，通知 WebChatWindow reset 麦克风权限
    void recordingEnded();
    // type=4：暂停/恢复 KWS 监听（TTS 播放期间防止回声循环）
    void kwsPauseRequested(bool pause);
    // type=5：Vue 请求自动关闭聊天窗口（对话超时）
    void autoCloseRequested();
    // type=6：讯飞连接失败，Vue 请求切换 voiceMode（回退到本地模型）
    void voiceModeChanged(int mode);
    // type=7：5 灯 UI 状态变更（grey/blue/yellow/green/red）
    void lightStateChanged(const QString &state);

public slots:
    // Vue 调用
    void sendMessage(const QString &text)     { emit messageFromJS(text); }
    void triggerAction(const QString &action) { emit actionFromJS(action); }
    void sendData(const QString &jsonStr);      // Vue 传入 JSON 字符串

    // 返回电脑名称（JS：bridge.getComputerName()）
    Q_INVOKABLE QString getComputerName();

    // JS 调用此槽，Qt 通过 pushToJS 信号推送电脑名称（避免 execCallbacks 问题）
    Q_INVOKABLE void requestComputerName() {
        emit pushToJS(QStringLiteral("computerName"), getComputerName());
    }

    // JS 调用：bridge.requestAsrUrl() → Qt 签名 → pushToJS("asrUrl", url)
    Q_INVOKABLE void requestAsrUrl();

private:
    QString m_xfAppId, m_xfKeyId, m_xfKeySecret, m_xfWsHost, m_xfWsPath;
};

// ============================================================
//  WebChatWindow — QWebEngineView 聊天弹窗
//  · 启动本地 HTTP 服务器伺服 Vue dist/
//  · QWebChannel 与 Vue 双向通信
//  · 淡入 / 淡出动画
// ============================================================
class WebChatWindow : public QWidget
{
    Q_OBJECT
    Q_PROPERTY(qreal popupProgress READ popupProgress WRITE setPopupProgress)

public:
    explicit WebChatWindow(QWidget *anchorWidget,
                           int width        = 240,
                           int height       = 300,
                           const QString &distHint  = QString(),
                           const QString &hashRoute = QString(),
                           bool transparent = false,
                           QWidget *parent = nullptr);

    void showAt(const QPoint &anchorPos);
    void hideWithAnimation();

    qreal popupProgress() const { return m_popupProgress; }
    void  setPopupProgress(qreal p);

    // 返回本窗口 HTTP server 的根 URL（如 http://127.0.0.1:19527/）
    QString serverUrl() const;
    // 直接加载指定 URL（跳过内部 server 逻辑）
    void loadDirectUrl(const QString &url);
    // 动态调整窗口高度（宽度不变）
    void resizeHeight(int h);
    // 最大化 / 还原切换
    void toggleMaximize();

    // 供外部连接，向 Vue 推送自定义事件
    ChatBridge    *bridge() const { return m_bridge; }
    QWebEnginePage *page()  const { return m_view->page(); }

signals:
    void dialogClosed();
    void actionTriggered(const QString &action);

protected:
    void paintEvent(QPaintEvent *event) override;

private:
    QWebEngineView     *m_view       = nullptr;
    QWebChannel        *m_channel    = nullptr;
    ChatBridge         *m_bridge     = nullptr;
    ChatHttpServer     *m_httpServer = nullptr;
    QWidget            *m_anchorWidget;
    QString             m_hashRoute;

    QPropertyAnimation *m_popupAnim     = nullptr;
    qreal               m_popupProgress = 0.0;
    bool                m_transparent   = false;
    bool                m_maximized     = false;
    QRect               m_normalGeometry;      // 最大化前的几何信息
};

#endif // WEBCHATWINDOW_H
