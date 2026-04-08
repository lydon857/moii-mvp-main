#ifndef MINIBAR_H
#define MINIBAR_H

#include <QWidget>
#include <QTimer>
#include <QLabel>
#include <QPropertyAnimation>

class MiniBar : public QWidget
{
    Q_OBJECT
    Q_PROPERTY(qreal opacity READ windowOpacity WRITE setWindowOpacity)

public:
    explicit MiniBar(QWidget *parent = nullptr);

    void updateTime(int remainMinutes);
    void updatePing(int pingMs);

signals:
    void lockRequested();
    void expandRequested();

protected:
    void paintEvent(QPaintEvent *event) override;
    void mousePressEvent(QMouseEvent *event) override;
    void mouseMoveEvent(QMouseEvent *event) override;
    void mouseReleaseEvent(QMouseEvent *event) override;
    void enterEvent(QEnterEvent *event) override;
    void leaveEvent(QEvent *event) override;

private:
    int m_remainMinutes = 192; // 3h12m
    int m_pingMs = 8;
    bool m_hovered = false;

    // Drag
    bool m_dragging = false;
    QPoint m_dragOffset;

    QPropertyAnimation *m_fadeAnim;
};

#endif // MINIBAR_H
