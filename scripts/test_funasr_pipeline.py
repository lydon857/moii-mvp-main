#!/usr/bin/env python3
"""
FunASR 识别 → Moii AI 模拟回复 完整流水线
用法: python3 test_funasr_pipeline.py <audio_file>
"""

import sys
import os
import time

def recognize(audio_path):
    from funasr import AutoModel
    model = AutoModel(
        model="paraformer-zh",
        vad_model="fsmn-vad",
        punc_model="ct-punc",
        device="cpu",
        disable_update=True,
    )
    start = time.time()
    result = model.generate(input=audio_path)
    elapsed = time.time() - start

    text = ""
    if result and len(result) > 0:
        text = result[0].get("text", "")

    return text, elapsed


def ai_reply(text):
    """模拟 Moii AI 助手回复"""
    text_lower = text.lower().replace("？", "").replace("?", "").replace("。", "").replace("，", "").strip()

    # 计费查询
    if any(kw in text_lower for kw in ["多少钱", "余额", "剩多少", "还有多少", "套餐", "时长", "消费"]):
        return "💰 您当前余额 36.50 元，正在使用「畅玩5小时套餐」，剩余 2小时18分钟。需要充值可以找前台哦～"

    # 故障报障
    if any(kw in text_lower for kw in ["卡了", "卡", "故障", "蓝屏", "死机", "黑屏", "不动", "鼠标", "键盘", "重启", "怎么办"]):
        return "🔧 收到！我已帮您提交报障，座位号A-15，网管正在赶来。如果着急，可以先试试 Ctrl+Alt+Del 重启。"

    # 游戏推荐
    if any(kw in text_lower for kw in ["游戏", "推荐", "好玩", "什么玩", "吃鸡", "英雄联盟", "lol"]):
        return "🎮 根据本店热度排行推荐：1.永劫无间（动作竞技）2.英雄联盟（MOBA）3.绝地求生（射击）。本店配置 RTX 3060，全部流畅运行！"

    # 美食饮品
    if any(kw in text_lower for kw in ["吃的", "喝的", "奶茶", "饮料", "菜单", "饿了", "点餐", "好喝"]):
        return "🍹 热销TOP3：珍珠奶茶(12元)、可乐(5元)、红牛(8元)。还有泡面、鸡排、炒饭等简餐。需要帮你点单吗？"

    # 网吧FAQ
    if any(kw in text_lower for kw in ["wifi", "密码", "几点", "关门", "收费", "营业", "厕所", "洗手间"]):
        return "📋 WiFi密码：claw8888，营业时间：24小时，洗手间在大厅右转。还有其他问题可以随时问我～"

    # 兜底
    return f"🤖 您说的是「{text}」，我是Moii网吧AI助手，可以帮您查余额、报故障、推荐游戏、点餐、查网吧信息，请问需要什么帮助？"


if __name__ == "__main__":
    audio_path = sys.argv[1] if len(sys.argv) > 1 else None
    if not audio_path or not os.path.exists(audio_path):
        print("用法: python3 test_funasr_pipeline.py <audio_file>")
        sys.exit(1)

    # 识别
    text, elapsed = recognize(audio_path)

    # 输出
    print(f"🎤 语音识别: {text} ({elapsed:.2f}s)")
    print(f"🤖 AI回复: {ai_reply(text)}")
