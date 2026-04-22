#ifndef PETWIDGET_H
#define PETWIDGET_H

#include <QWidget>
#include <QPixmap>
#include <QTimer>
#include <QMenu>
#include <QShortcut>
#include <QThread>

class WebChatWindow;
class KwsWorker;

// ============================================================
//  PetWidget — 桌面宠物图标
//  · 可拖动
//  · 左键点击弹出 / 收起 Web 聊天窗口
//  · 右键菜单：退出
//  · 空闲动画（6 帧 idle 循环）
// ============================================================
class PetWidget : public QWidget
{
    Q_OBJECT

public:
    explicit PetWidget(QWidget *parent = nullptr);

protected:
    void paintEvent(QPaintEvent *event) override;
    void mousePressEvent(QMouseEvent *event) override;
    void mouseMoveEvent(QMouseEvent *event) override;
    void mouseReleaseEvent(QMouseEvent *event) override;
    void contextMenuEvent(QContextMenuEvent *event) override;

private:
    void toggleChat();
    void toggleTextChat();

    QPixmap m_frames[6];

    // 动画帧索引（0-5，用于眨眼动画）
    int    m_frameIdx  = 0;
    qreal  m_ringPhase = 0.0;   // 光圈呼吸动画相位
    QTimer m_frameTimer;

    // 语音聊天窗口（主窗口，logo 下方）
    WebChatWindow *m_chat        = nullptr;
    bool           m_chatVisible = false;

    // 文字输入窗口（键盘按钮弹出）
    WebChatWindow *m_textChat        = nullptr;
    bool           m_textChatVisible = false;

    // 拖拽
    bool   m_dragging   = false;
    bool   m_wasDragged = false;
    QPoint m_dragOffset;

    QMenu *m_menu = nullptr;

    // 唤醒词监听
    KwsWorker *m_kwsWorker = nullptr;
    QThread   *m_kwsThread = nullptr;
};

#endif // PETWIDGET_H
