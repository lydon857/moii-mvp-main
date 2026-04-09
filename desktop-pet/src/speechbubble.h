#ifndef SPEECHBUBBLE_H
#define SPEECHBUBBLE_H

#include <QWidget>
#include <QTimer>
#include <QPropertyAnimation>

// ============================================================
//  SpeechBubble — 宠物头顶对话气泡
//  用于宠物主动发言，文字逐字打出，指定时间后自动消失
// ============================================================

class SpeechBubble : public QWidget
{
    Q_OBJECT
    Q_PROPERTY(qreal progress READ progress WRITE setProgress)

public:
    explicit SpeechBubble(QWidget *parent = nullptr);

    // 在 anchorPos 附近显示气泡，文字逐字打出，durationMs 后自动关闭
    void showMessage(const QString &text, const QPoint &anchorPos, int durationMs = 5000);

    // 手动关闭气泡（带退场动画）
    void dismiss();

    // 显示进度属性（0.0 隐藏 ~ 1.0 完全显示），供动画使用
    qreal progress() const { return m_progress; }
    void setProgress(qreal p);

protected:
    // 绘制对话气泡形状、文字和尾巴三角
    void paintEvent(QPaintEvent *event) override;

    // 点击气泡时提前关闭
    void mousePressEvent(QMouseEvent *event) override;

private:
    // 打字机效果定时器回调，每次显示下一个字符
    void onStreamTick();

    QString m_fullText;
    QString m_displayText;
    int m_streamIndex = 0;
    qreal m_progress = 0.0;

    QPropertyAnimation *m_anim;
    QTimer m_streamTimer;   // 逐字显示定时器
    QTimer m_dismissTimer;  // 自动关闭倒计时
};

#endif // SPEECHBUBBLE_H
