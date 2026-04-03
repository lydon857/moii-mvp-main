"""麦克风采集 + VAD 静音断句"""

import threading
import numpy as np
import sounddevice as sd
import soundfile as sf
import time
import io

from config import SAMPLE_RATE, CHANNELS, VAD_SILENCE_THRESHOLD, VAD_ENERGY_THRESHOLD


def capture_until_silence(on_listening=None, on_silence_detected=None):
    """
    开始录音，检测到持续静音后自动停止。
    返回 (audio_numpy, duration_seconds)
    """
    frames = []
    silence_start = None
    has_speech = False

    if on_listening:
        on_listening()

    def callback(indata, frame_count, time_info, status):
        nonlocal silence_start, has_speech
        frames.append(indata.copy())

        energy = np.sqrt(np.mean(indata ** 2))

        if energy > VAD_ENERGY_THRESHOLD:
            has_speech = True
            silence_start = None
        elif has_speech and silence_start is None:
            silence_start = time.time()

    stream = sd.InputStream(
        samplerate=SAMPLE_RATE,
        channels=CHANNELS,
        dtype="float32",
        callback=callback,
        blocksize=int(SAMPLE_RATE * 0.1),  # 100ms 一块
    )

    stream.start()
    print("    🎤 说话吧...")

    try:
        while True:
            time.sleep(0.05)
            if has_speech and silence_start:
                elapsed = time.time() - silence_start
                if elapsed >= VAD_SILENCE_THRESHOLD:
                    if on_silence_detected:
                        on_silence_detected()
                    break
            # 超时保护：最多录 30 秒
            total_frames = sum(f.shape[0] for f in frames)
            if total_frames / SAMPLE_RATE > 30:
                break
    finally:
        stream.stop()
        stream.close()

    if not frames:
        return None, 0

    audio = np.concatenate(frames, axis=0).flatten()
    duration = len(audio) / SAMPLE_RATE

    # 裁剪尾部静音
    if silence_start:
        trim_samples = int(VAD_SILENCE_THRESHOLD * SAMPLE_RATE)
        if len(audio) > trim_samples:
            audio = audio[:-trim_samples]
            duration = len(audio) / SAMPLE_RATE

    return audio, duration


def save_audio(audio_np, path):
    """保存 numpy 音频到 wav 文件"""
    sf.write(path, audio_np, SAMPLE_RATE)
    return path
