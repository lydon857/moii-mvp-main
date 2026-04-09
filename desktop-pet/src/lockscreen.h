#ifndef LOCKSCREEN_H
#define LOCKSCREEN_H

#include <QWidget>
#include <QLabel>
#include <QTimer>
#include <QPropertyAnimation>

// ============================================================
//  LockScreen — 全屏锁定界面
//  覆盖整个屏幕显示时钟和余额时长，点击任意位置解锁
// ============================================================

class LockScreen : public QWidget
{
    Q_OBJECT
    Q_PROPERTY(qreal fadeProgress READ fadeProgress WRITE setFadeProgress)

public:
    explicit LockScreen(QWidget *parent = nullptr);

    // 激活锁屏（带淡入动画，覆盖全屏）
    void activate();

    // 解除锁屏（带淡出动画，隐藏窗口）
    void deactivate();

    // 淡入淡出进度属性（0.0 透明 ~ 1.0 不透明），供动画使用
    qreal fadeProgress() const { return m_fadeProgress; }
    void setFadeProgress(qreal p);

signals:
    // 用户点击或按键解锁后触发
    void unlocked();

protected:
    // 绘制锁屏背景、时钟、余额时长和解锁提示
    void paintEvent(QPaintEvent *event) override;

    // 点击任意位置触发解锁
    void mousePressEvent(QMouseEvent *event) override;

    // 按任意键触发解锁
    void keyPressEvent(QKeyEvent *event) override;

private:
    // 刷新当前时间字符串
    void updateClock();

    qreal m_fadeProgress = 0.0;
    QPropertyAnimation *m_fadeAnim;
    QTimer m_clockTimer;       // 每秒更新时钟显示
    int m_remainMinutes = 192;
    QString m_currentTime;
};

#endif // LOCKSCREEN_H
