#include "petanimation.h"

PetAnimation::PetAnimation()
{
}

void PetAnimation::loadState(const QString &stateName, const QString &prefix, int frameCount)
{
    AnimState state;
    for (int i = 0; i < frameCount; ++i) {
        QString path = QString(":/sprites/%1_%2.png").arg(prefix).arg(i, 3, 10, QChar('0'));
        QPixmap pixmap(path);
        if (!pixmap.isNull()) {
            state.frames.append(pixmap);
        }
    }
    m_states[stateName] = state;

    if (m_currentState.isEmpty()) {
        m_currentState = stateName;
    }
}

void PetAnimation::setState(const QString &stateName)
{
    if (m_currentState != stateName && m_states.contains(stateName)) {
        m_currentState = stateName;
        m_currentFrame = 0;
    }
}

void PetAnimation::advance()
{
    if (!m_states.contains(m_currentState)) return;
    const auto &frames = m_states[m_currentState].frames;
    if (frames.isEmpty()) return;
    m_currentFrame = (m_currentFrame + 1) % frames.size();
}

QPixmap PetAnimation::currentFrame() const
{
    if (!m_states.contains(m_currentState)) return QPixmap();
    const auto &frames = m_states[m_currentState].frames;
    if (frames.isEmpty() || m_currentFrame >= frames.size()) return QPixmap();
    return frames[m_currentFrame];
}
