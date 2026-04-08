#ifndef LOCKSCREEN_H
#define LOCKSCREEN_H

#include <QWidget>
#include <QLabel>
#include <QTimer>
#include <QPropertyAnimation>

class LockScreen : public QWidget
{
    Q_OBJECT
    Q_PROPERTY(qreal fadeProgress READ fadeProgress WRITE setFadeProgress)

public:
    explicit LockScreen(QWidget *parent = nullptr);

    void activate();
    void deactivate();

    qreal fadeProgress() const { return m_fadeProgress; }
    void setFadeProgress(qreal p);

signals:
    void unlocked();

protected:
    void paintEvent(QPaintEvent *event) override;
    void mousePressEvent(QMouseEvent *event) override;
    void keyPressEvent(QKeyEvent *event) override;

private:
    qreal m_fadeProgress = 0.0;
    QPropertyAnimation *m_fadeAnim;
    QTimer m_clockTimer;
    int m_remainMinutes = 192;
    QString m_currentTime;

    void updateClock();
};

#endif // LOCKSCREEN_H
