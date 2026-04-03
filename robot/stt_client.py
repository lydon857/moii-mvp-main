"""语音识别客户端 — 支持本地模型 / WebSocket 服务"""

import os
import tempfile
import numpy as np
import soundfile as sf

from config import STT_MODE, FUNASR_WS_URL, SAMPLE_RATE

_model = None


def _get_local_model():
    """懒加载 FunASR 本地模型"""
    global _model
    if _model is None:
        print("    ⏳ 首次加载 FunASR 模型（约 10-30 秒）...")
        from funasr import AutoModel
        _model = AutoModel(
            model="paraformer-zh",
            vad_model="fsmn-vad",
            punc_model="ct-punc",
            device="cpu",
            disable_update=True,
        )
        print("    ✅ FunASR 模型加载完成")
    return _model


def recognize(audio_np: np.ndarray) -> str:
    """
    语音识别：numpy 音频 → 文字
    """
    if STT_MODE == "local":
        return _recognize_local(audio_np)
    else:
        return _recognize_websocket(audio_np)


def _recognize_local(audio_np: np.ndarray) -> str:
    """本地 FunASR 推理"""
    model = _get_local_model()

    # 保存临时 wav（FunASR 需要文件路径）
    tmp = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
    sf.write(tmp.name, audio_np, SAMPLE_RATE)
    tmp.close()

    try:
        result = model.generate(input=tmp.name)
        if result and len(result) > 0:
            text = result[0].get("text", "").strip()
            return text
        return ""
    finally:
        os.unlink(tmp.name)


def _recognize_websocket(audio_np: np.ndarray) -> str:
    """连接 funasr-runtime WebSocket 服务（生产用）"""
    import websockets
    import asyncio
    import json

    async def _ws_recognize():
        audio_bytes = (audio_np * 32768).astype(np.int16).tobytes()
        async with websockets.connect(FUNASR_WS_URL) as ws:
            # 发送配置
            await ws.send(json.dumps({
                "mode": "offline",
                "wav_name": "robot",
                "wav_format": "pcm",
                "audio_fs": SAMPLE_RATE,
                "is_speaking": True,
            }))
            # 发送音频
            chunk_size = SAMPLE_RATE * 2  # 1秒的 int16 数据
            for i in range(0, len(audio_bytes), chunk_size):
                await ws.send(audio_bytes[i:i + chunk_size])
            # 发送结束标志
            await ws.send(json.dumps({"is_speaking": False}))
            # 接收结果
            response = await ws.recv()
            data = json.loads(response)
            return data.get("text", "")

    return asyncio.run(_ws_recognize())
