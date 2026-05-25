#ifndef SCREENCAPTURE_H
#define SCREENCAPTURE_H

#include <QObject>
#include <QPixmap>
#include <QImage>
#include <QTimer>
#include <QRect>

// ============================================================
//  ScreenCapture — 屏幕截图工具类
//  · 支持全屏截图 / 指定区域截图
//  · 支持定时自动截图（可配置间隔）
//  · 支持帧差检测，画面无变化时跳过
//  · 截图结果以信号形式发出，方便接入分析模块
// ============================================================
class ScreenCapture : public QObject
{
    Q_OBJECT

public:
    explicit ScreenCapture(QObject *parent = nullptr);

    // ── 单次截图 ──────────────────────────────────────────────
    // 全屏截图，返回 QImage（方便后续处理）
    QImage capture();
    // 指定区域截图（用于只截 HUD 区域等）
    QImage captureRegion(const QRect &region);

    // ── 定时截图 ──────────────────────────────────────────────
    // 启动定时截图，intervalMs = 截图间隔（毫秒）
    void start(int intervalMs = 3000);
    void stop();
    bool isRunning() const;

    // ── 配置 ─────────────────────────────────────────────────
    // 设置截图区域，空 QRect 表示全屏
    void setCaptureRegion(const QRect &region);
    // 设置 JPEG 压缩质量（1-100），用于导出 QByteArray
    void setJpegQuality(int quality);
    // 设置帧差阈值（0 = 不检测，每帧都发出；> 0 = 差异低于阈值时跳过）
    void setChangeThreshold(double threshold);

    // ── 工具方法 ──────────────────────────────────────────────
    // 将 QImage 压缩为 JPEG 字节流（用于上传或送入模型）
    QByteArray toJpegBytes(const QImage &image) const;
    // 将 QImage 保存到文件
    bool saveToFile(const QImage &image, const QString &filePath) const;

signals:
    // 每次截图完成时发出（定时模式和手动模式都会触发）
    void captured(const QImage &image);
    // 同时发出 JPEG 字节流，方便直接上传
    void capturedBytes(const QByteArray &jpegData);

private slots:
    void onTimer();

private:
    // 计算两帧之间的差异度（0.0 ~ 1.0）
    double frameDiff(const QImage &a, const QImage &b) const;

    QTimer  m_timer;
    QRect   m_region;           // 截图区域，空 = 全屏
    int     m_jpegQuality = 50; // JPEG 压缩质量
    double  m_changeThreshold = 0.0; // 帧差阈值
    QImage  m_lastFrame;        // 上一帧（用于帧差检测）
};

#endif // SCREENCAPTURE_H
