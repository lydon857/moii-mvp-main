#ifndef PETWIDGET_H
#define PETWIDGET_H

#include <QWidget>
#include <QPixmap>
#include <QTimer>
#include <QShortcut>
#include <QThread>
#include <QSystemTrayIcon>
#include <QPushButton>
#include <QColor>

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
    bool eventFilter(QObject *obj, QEvent *event) override;
    void moveEvent(QMoveEvent *event) override;
    void showEvent(QShowEvent *event) override;

private:
    void toggleChat();
    void hidePet();
    void showPet();
    QPixmap m_frames[6];           // 当前使用的帧（按 lightState 切换）
    QPixmap m_framesBlue[6];       // blue (原始蓝色)
    QPixmap m_framesGrey[6];       // grey (紫色)
    QPixmap m_framesYellow[6];     // yellow
    QPixmap m_framesGreen[6];      // green
    QPixmap m_framesRed[6];        // red

    // 动画帧索引（0-5，用于眨眼动画）
    int    m_frameIdx  = 0;
    qreal  m_ringPhase = 0.0;   // 光圈呼吸动画相位
    QTimer m_frameTimer;

    // 聊天窗口
    WebChatWindow *m_chat        = nullptr;
    bool           m_chatVisible = false;
    bool           m_manualOpen  = false;   // true=手动点击打开，false=唤醒词打开

    // 拖拽
    bool   m_dragging   = false;
    bool   m_wasDragged = false;
    QPoint m_dragOffset;

    // 系统托盘
    QSystemTrayIcon *m_tray = nullptr;

    // 唤醒词监听
    KwsWorker *m_kwsWorker = nullptr;
    QThread   *m_kwsThread = nullptr;
    int        m_voiceMode = 1;       // 1=本地模型, 2=科大讯飞
    bool       m_aecEnabled = false;  // AEC 启用时 TTS 播放期间不关麦
    QString    m_lightState = QStringLiteral("grey");  // 5 灯 UI 状态

    // 隐藏/显示
    QWidget *m_hideBtn     = nullptr; // logo 左侧的隐藏按钮
    QWidget *m_showBtn     = nullptr; // 屏幕边缘的显示按钮
    QPoint   m_savedPos;              // 隐藏前的位置

};

#endif // PETWIDGET_H
