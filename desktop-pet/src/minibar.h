#ifndef MINIBAR_H
#define MINIBAR_H

#include <QWidget>
#include <QTimer>
#include <QLabel>
#include <QPropertyAnimation>

// ============================================================
//  MiniBar — 悬浮状态栏（迷你模式）
//  常驻屏幕角落，显示剩余时长和网络延迟，鼠标悬停展开操作按钮
// ============================================================

class MiniBar : public QWidget
{
    Q_OBJECT
    Q_PROPERTY(qreal opacity READ windowOpacity WRITE setWindowOpacity)

public:
    explicit MiniBar(QWidget *parent = nullptr);

    // 更新剩余时长显示（分钟）
    void updateTime(int remainMinutes);

    // 更新网络延迟显示（毫秒）
    void updatePing(int pingMs);

signals:
    // 用户点击锁屏按钮时触发
    void lockRequested();

    // 用户点击展开按钮时触发（切换回完整宠物界面）
    void expandRequested();

protected:
    // 绘制状态栏背景、时间、延迟数值和按钮图标
    void paintEvent(QPaintEvent *event) override;

    // 点击锁屏或展开区域
    void mousePressEvent(QMouseEvent *event) override;

    // 拖拽移动状态栏
    void mouseMoveEvent(QMouseEvent *event) override;

    // 结束拖拽
    void mouseReleaseEvent(QMouseEvent *event) override;

    // 鼠标进入时展开显示操作按钮
    void enterEvent(QEnterEvent *event) override;

    // 鼠标离开时收起为紧凑模式
    void leaveEvent(QEvent *event) override;

private:
    int m_remainMinutes = 192; // 剩余时长（分钟），默认 3h12m
    int m_pingMs = 8;          // 当前网络延迟（毫秒）
    bool m_hovered = false;    // 鼠标是否悬停

    // 拖拽状态
    bool m_dragging = false;
    QPoint m_dragOffset;

    QPropertyAnimation *m_fadeAnim;  // 透明度淡入淡出动画
};

#endif // MINIBAR_H
