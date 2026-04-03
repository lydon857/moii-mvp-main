"""音频播放"""

import numpy as np
import sounddevice as sd
import soundfile as sf


def play_file(wav_path: str):
    """播放 wav 文件"""
    audio, sr = sf.read(wav_path)
    sd.play(audio, sr)
    sd.wait()


def play_numpy(audio_np: np.ndarray, sample_rate: int = 16000):
    """播放 numpy 音频数据"""
    sd.play(audio_np, sample_rate)
    sd.wait()
