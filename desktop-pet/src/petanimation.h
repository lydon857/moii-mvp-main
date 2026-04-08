#ifndef PETANIMATION_H
#define PETANIMATION_H

#include <QPixmap>
#include <QVector>
#include <QMap>
#include <QString>

class PetAnimation
{
public:
    PetAnimation();

    void loadState(const QString &stateName, const QString &prefix, int frameCount);
    void setState(const QString &stateName);
    QString state() const { return m_currentState; }
    void advance();
    QPixmap currentFrame() const;
    int frameIndex() const { return m_currentFrame; }

private:
    struct AnimState {
        QVector<QPixmap> frames;
    };

    QMap<QString, AnimState> m_states;
    QString m_currentState;
    int m_currentFrame = 0;
};

#endif // PETANIMATION_H
