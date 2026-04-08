#ifndef SPEECHBUBBLE_H
#define SPEECHBUBBLE_H

#include <QWidget>
#include <QTimer>
#include <QPropertyAnimation>

class SpeechBubble : public QWidget
{
    Q_OBJECT
    Q_PROPERTY(qreal progress READ progress WRITE setProgress)

public:
    explicit SpeechBubble(QWidget *parent = nullptr);

    void showMessage(const QString &text, const QPoint &anchorPos, int durationMs = 5000);
    void dismiss();

    qreal progress() const { return m_progress; }
    void setProgress(qreal p);

protected:
    void paintEvent(QPaintEvent *event) override;
    void mousePressEvent(QMouseEvent *event) override;

private:
    void onStreamTick();

    QString m_fullText;
    QString m_displayText;
    int m_streamIndex = 0;
    qreal m_progress = 0.0;

    QPropertyAnimation *m_anim;
    QTimer m_streamTimer;
    QTimer m_dismissTimer;
};

#endif // SPEECHBUBBLE_H
