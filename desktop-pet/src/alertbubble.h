#ifndef ALERTBUBBLE_H
#define ALERTBUBBLE_H

#include <QWidget>
#include <QTimer>
#include <QPropertyAnimation>

// ============================================================
//  AlertBubble — 浮动提示气泡
//  显示一条带图标的警告/信息文字，自动定时消失，点击可提前关闭
// ============================================================

class AlertBubble : public QWidget
{
    Q_OBJECT
    Q_PROPERTY(qreal popupProgress READ popupProgress WRITE setPopupProgress)

public:
    // 严重级别：信息 / 警告 / 紧急（影响颜色和停留时长）
    enum Level { Info, Warning, Urgent };

    explicit AlertBubble(QWidget *parent = nullptr);

    // 在 anchorPos 附近弹出提示，显示指定文字和级别
    void showAlert(const QString &text, Level level, const QPoint &anchorPos);

    // 手动关闭气泡（带退场动画）
    void dismiss();

    // 弹出进度属性（0.0 隐藏 ~ 1.0 完全显示），供动画使用
    qreal popupProgress() const { return m_popupProgress; }
    void setPopupProgress(qreal p);

protected:
    // 绘制圆角背景、左侧色条、文字内容
    void paintEvent(QPaintEvent *event) override;

    // 点击气泡时提前关闭
    void mousePressEvent(QMouseEvent *event) override;

private:
    QString m_text;
    Level m_level = Info;
    qreal m_popupProgress = 0.0;
    QPropertyAnimation *m_anim;
    QTimer m_autoDismiss;  // 自动消失定时器
};

#endif // ALERTBUBBLE_H
