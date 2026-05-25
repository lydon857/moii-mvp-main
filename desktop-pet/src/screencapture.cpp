#include "screencapture.h"
#include <QGuiApplication>
#include <QScreen>
#include <QBuffer>
#include <QDebug>

ScreenCapture::ScreenCapture(QObject *parent)
    : QObject(parent)
{
    connect(&m_timer, &QTimer::timeout, this, &ScreenCapture::onTimer);
}

// ── 单次截图 ───────────────────────────────────────────────────

QImage ScreenCapture::capture()
{
    QScreen *screen = QGuiApplication::primaryScreen();
    if (!screen) {
        qWarning() << "[ScreenCapture] no primary screen";
        return {};
    }
    QPixmap px = screen->grabWindow(0);
    return px.toImage();
}

QImage ScreenCapture::captureRegion(const QRect &region)
{
    QScreen *screen = QGuiApplication::primaryScreen();
    if (!screen) {
        qWarning() << "[ScreenCapture] no primary screen";
        return {};
    }
    QPixmap px = screen->grabWindow(0,
                                    region.x(), region.y(),
                                    region.width(), region.height());
    return px.toImage();
}

// ── 定时截图 ───────────────────────────────────────────────────

void ScreenCapture::start(int intervalMs)
{
    if (m_timer.isActive())
        m_timer.stop();

    m_lastFrame = QImage();  // 重置帧差检测
    m_timer.start(intervalMs);
    qDebug() << "[ScreenCapture] started, interval =" << intervalMs << "ms";
}

void ScreenCapture::stop()
{
    m_timer.stop();
    qDebug() << "[ScreenCapture] stopped";
}

bool ScreenCapture::isRunning() const
{
    return m_timer.isActive();
}

// ── 配置 ──────────────────────────────────────────────────────

void ScreenCapture::setCaptureRegion(const QRect &region)
{
    m_region = region;
}

void ScreenCapture::setJpegQuality(int quality)
{
    m_jpegQuality = qBound(1, quality, 100);
}

void ScreenCapture::setChangeThreshold(double threshold)
{
    m_changeThreshold = qMax(0.0, threshold);
}

// ── 工具方法 ──────────────────────────────────────────────────

QByteArray ScreenCapture::toJpegBytes(const QImage &image) const
{
    QByteArray data;
    QBuffer buffer(&data);
    buffer.open(QIODevice::WriteOnly);
    image.save(&buffer, "JPG", m_jpegQuality);
    return data;
}

bool ScreenCapture::saveToFile(const QImage &image, const QString &filePath) const
{
    return image.save(filePath);
}

// ── 内部 ──────────────────────────────────────────────────────

void ScreenCapture::onTimer()
{
    QImage frame = m_region.isNull() ? capture() : captureRegion(m_region);
    if (frame.isNull())
        return;

    // 帧差检测：画面没变就跳过
    if (m_changeThreshold > 0.0 && !m_lastFrame.isNull()) {
        double diff = frameDiff(m_lastFrame, frame);
        if (diff < m_changeThreshold) {
            return;  // 画面几乎没变化，不发出信号
        }
    }
    m_lastFrame = frame;

    emit captured(frame);
    emit capturedBytes(toJpegBytes(frame));
}

double ScreenCapture::frameDiff(const QImage &a, const QImage &b) const
{
    // 缩放到小尺寸再比较，快速粗略判断差异
    const int W = 64, H = 36;  // 16:9 缩略图
    QImage sa = a.scaled(W, H, Qt::IgnoreAspectRatio, Qt::FastTransformation)
                 .convertToFormat(QImage::Format_RGB888);
    QImage sb = b.scaled(W, H, Qt::IgnoreAspectRatio, Qt::FastTransformation)
                 .convertToFormat(QImage::Format_RGB888);

    const uchar *pa = sa.constBits();
    const uchar *pb = sb.constBits();
    int totalPixels = W * H * 3;  // RGB 三通道

    long long diffSum = 0;
    for (int i = 0; i < totalPixels; ++i) {
        diffSum += qAbs(int(pa[i]) - int(pb[i]));
    }

    // 归一化到 0.0 ~ 1.0
    return double(diffSum) / (totalPixels * 255.0);
}
