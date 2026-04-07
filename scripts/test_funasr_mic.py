#!/usr/bin/env python3
"""
FunASR 麦克风实测脚本
按回车开始录音，再按回车停止，自动识别。
"""

import os
import sys
import time
import threading
import numpy as np
import soundfile as sf

SAMPLE_RATE = 16000
TEST_DIR = os.path.dirname(os.path.abspath(__file__))
RECORD_FILE = os.path.join(TEST_DIR, "test_real.wav")


def record_audio():
    """录音：按回车开始，再按回车停止"""
    try:
        import sounddevice as sd
    except ImportError:
        print("需要安装 sounddevice: pip3 install sounddevice")
        sys.exit(1)

    print("\n🎤 按回车开始录音...")
    input()

    print("🔴 录音中... 说几句话，然后按回车停止")

    frames = []
    stop_flag = threading.Event()

    def callback(indata, frame_count, time_info, status):
        if not stop_flag.is_set():
            frames.append(indata.copy())

    stream = sd.InputStream(
        samplerate=SAMPLE_RATE,
        channels=1,
        dtype="float32",
        callback=callback,
    )
    stream.start()
    input()  # 等待按回车停止
    stop_flag.set()
    stream.stop()
    stream.close()

    if not frames:
        print("❌ 没有录到音频")
        return None

    audio = np.concatenate(frames, axis=0).flatten()
    duration = len(audio) / SAMPLE_RATE
    sf.write(RECORD_FILE, audio, SAMPLE_RATE)
    print(f"✅ 录音完成: {duration:.1f}秒, 保存到 {RECORD_FILE}")
    return RECORD_FILE


def recognize(audio_path):
    """FunASR 识别"""
    from funasr import AutoModel

    print("\n⏳ 加载模型（首次较慢，后续秒加载）...")
    start = time.time()
    model = AutoModel(
        model="paraformer-zh",
        vad_model="fsmn-vad",
        punc_model="ct-punc",
        device="cpu",
        disable_update=True,
    )
    load_time = time.time() - start
    print(f"   模型加载: {load_time:.1f}s")

    print("⏳ 识别中...")
    start = time.time()
    result = model.generate(input=audio_path)
    infer_time = time.time() - start

    print(f"\n{'='*50}")
    print(f"🎯 识别结果:")
    print(f"{'='*50}")

    if result and len(result) > 0:
        for r in result:
            text = r.get("text", "")
            print(f"\n   📝 文本: {text}")
            if "timestamp" in r and r["timestamp"]:
                print(f"   ⏱️  时间戳: {r['timestamp']}")

    audio_data, sr = sf.read(audio_path)
    audio_duration = len(audio_data) / sr

    print(f"\n   📊 音频时长: {audio_duration:.1f}s")
    print(f"   📊 识别耗时: {infer_time:.2f}s (CPU)")
    print(f"   📊 RTF: {infer_time/audio_duration:.3f} (越小越快，<1表示实时)")
    print(f"   📊 GPU预估: <{infer_time/audio_duration * 0.1:.2f}s (RTX 3090约快10倍)")


def main():
    print("🚀 FunASR 实测 — 麦克风录音 + 中文语音识别")
    print(f"   Python: {sys.version.split()[0]}")

    # 如果命令行传了音频文件路径，直接识别
    if len(sys.argv) > 1:
        audio_path = sys.argv[1]
        if not os.path.exists(audio_path):
            print(f"❌ 文件不存在: {audio_path}")
            sys.exit(1)
        print(f"📂 使用指定音频: {audio_path}")
    elif os.path.exists(RECORD_FILE):
        # 已有录音文件，问是否重录
        choice = input(f"\n发现已有录音 {RECORD_FILE}，重新录音(r) 还是直接识别(回车)？ ")
        if choice.lower() == "r":
            audio_path = record_audio()
        else:
            audio_path = RECORD_FILE
            print(f"📂 使用已有录音: {audio_path}")
    else:
        audio_path = record_audio()

    if audio_path:
        recognize(audio_path)

    print("\n✅ 测试完成")


if __name__ == "__main__":
    main()
