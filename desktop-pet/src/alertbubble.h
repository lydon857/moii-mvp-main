#ifndef ALERTBUBBLE_H
#define ALERTBUBBLE_H

#include <QWidget>
#include <QTimer>
#include <QPropertyAnimation>

class AlertBubble : public QWidget
{
    Q_OBJECT
    Q_PROPERTY(qreal popupProgress READ popupProgress WRITE setPopupProgress)

public:
    enum Level { Info, Warning, Urgent };

    explicit AlertBubble(QWidget *parent = nullptr);

    void showAlert(const QString &text, Level level, const QPoint &anchorPos);
    void dismiss();

    qreal popupProgress() const { return m_popupProgress; }
    void setPopupProgress(qreal p);

protected:
    void paintEvent(QPaintEvent *event) override;
    void mousePressEvent(QMouseEvent *event) override;

private:
    QString m_text;
    Level m_level = Info;
    qreal m_popupProgress = 0.0;
    QPropertyAnimation *m_anim;
    QTimer m_autoDismiss;
};

#endif // ALERTBUBBLE_H
