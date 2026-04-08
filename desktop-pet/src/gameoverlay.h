#ifndef GAMEOVERLAY_H
#define GAMEOVERLAY_H

#include <QWidget>
#include <QTimer>
#include <QPropertyAnimation>
#include <QElapsedTimer>

// ============================================================
//  GameOverlay — slim floating bar visible during fullscreen games
//  Shows: ping, remaining time, hotkey hint, agent status
//  Auto-shows when another app goes fullscreen
// ============================================================

class GameOverlay : public QWidget
{
    Q_OBJECT
    Q_PROPERTY(qreal overlayOpacity READ overlayOpacity WRITE setOverlayOpacity)

public:
    explicit GameOverlay(QWidget *parent = nullptr);

    void updatePing(int ms);
    void updateTime(int remainMinutes);

    // Show a brief toast notification on the overlay
    void showToast(const QString &text, int durationMs = 4000);

    // Show/hide the overlay
    void showOverlay();
    void hideOverlay();

    qreal overlayOpacity() const { return m_opacity; }
    void setOverlayOpacity(qreal o);

signals:
    void agentRequested();  // user pressed hotkey or clicked

protected:
    void paintEvent(QPaintEvent *event) override;
    void mousePressEvent(QMouseEvent *event) override;
    void enterEvent(QEnterEvent *event) override;
    void leaveEvent(QEvent *event) override;

private:
    int m_pingMs = 8;
    int m_remainMinutes = 192;
    bool m_hovered = false;
    qreal m_opacity = 0.0;

    // Toast
    QString m_toastText;
    QTimer m_toastTimer;
    bool m_toastVisible = false;

    // Pulse animation for AI dot
    QElapsedTimer m_pulseClock;

    QPropertyAnimation *m_fadeAnim;
};

#endif // GAMEOVERLAY_H
