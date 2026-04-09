#ifndef GAMEOVERLAY_H
#define GAMEOVERLAY_H

#include <QWidget>
#include <QTimer>
#include <QPropertyAnimation>
#include <QElapsedTimer>

// ============================================================
//  GameOverlay — 游戏全屏模式下的悬浮状态条
//  当检测到其他应用全屏时自动浮现，显示延迟、剩余时长和快捷键提示
//  玩家可通过快捷键或点击唤起 Agent
// ============================================================

class GameOverlay : public QWidget
{
    Q_OBJECT
    Q_PROPERTY(qreal overlayOpacity READ overlayOpacity WRITE setOverlayOpacity)

public:
    explicit GameOverlay(QWidget *parent = nullptr);

    // 更新网络延迟显示（毫秒）
    void updatePing(int ms);

    // 更新剩余时长显示（分钟）
    void updateTime(int remainMinutes);

    // 在 Overlay 上弹出一条短暂的 Toast 提示，durationMs 后自动消失
    void showToast(const QString &text, int durationMs = 4000);

    // 显示 Overlay（带淡入动画）
    void showOverlay();

    // 隐藏 Overlay（带淡出动画）
    void hideOverlay();

    // 透明度属性（0.0 完全透明 ~ 1.0 不透明），供动画使用
    qreal overlayOpacity() const { return m_opacity; }
    void setOverlayOpacity(qreal o);

signals:
    // 用户按下快捷键或点击 Overlay 时触发，请求唤起 Agent 对话
    void agentRequested();

protected:
    // 绘制状态条背景、延迟、时长和 AI 脉冲点
    void paintEvent(QPaintEvent *event) override;

    // 点击时触发 agentRequested 信号
    void mousePressEvent(QMouseEvent *event) override;

    // 鼠标进入时加深背景（高亮提示可点击）
    void enterEvent(QEnterEvent *event) override;

    // 鼠标离开时恢复正常透明度
    void leaveEvent(QEvent *event) override;

private:
    int m_pingMs = 8;
    int m_remainMinutes = 192;
    bool m_hovered = false;
    qreal m_opacity = 0.0;

    // Toast 提示状态
    QString m_toastText;
    QTimer m_toastTimer;
    bool m_toastVisible = false;

    // AI 指示点脉冲动画计时器
    QElapsedTimer m_pulseClock;

    QPropertyAnimation *m_fadeAnim;  // 整体淡入淡出动画
};

#endif // GAMEOVERLAY_H
