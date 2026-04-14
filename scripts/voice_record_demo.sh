#!/usr/bin/env bash
# 完整语音闭环演示（macOS）：录音 → STT → chat → TTS → afplay
#
# 用法:
#   ./scripts/voice_record_demo.sh          # 录 5 秒
#   ./scripts/voice_record_demo.sh 8        # 录 8 秒
#
# 依赖: ffmpeg（macOS: brew install ffmpeg）、afplay（系统自带）
# 服务端: 需 STT_PROVIDER=whisper（首次调用会下载 ~145MB 模型，耐心点）

set -e
cd "$(dirname "$0")/.."

SECONDS_REC=${1:-5}
AUDIO_DEV=${AUDIO_DEV:-}      # 可传 AUDIO_DEV=":3" 指定设备；默认列一下让你选
TOKEN=$(grep ^LANGGRAPH_API_TOKEN .env | cut -d= -f2)
LG=http://localhost:8100
CONV="voice_rec_$(date +%s)"
PAPER="voice_demo_user"
SITE="5009992233"

WAV=/tmp/voice_rec_$$.wav
MP3=/tmp/voice_rec_$$.mp3

# ── ① 录音 ──
if ! command -v ffmpeg >/dev/null; then
  echo "❌ 缺 ffmpeg。brew install ffmpeg"
  exit 1
fi

# 列出麦克风，如果没指定 AUDIO_DEV 就提示
if [ -z "$AUDIO_DEV" ]; then
  echo "📋 可用音频输入设备："
  ffmpeg -hide_banner -f avfoundation -list_devices true -i "" 2>&1 \
    | awk '/AVFoundation audio devices/,/Error/' \
    | grep -E "^\[AVFoundation indev.*\] \[[0-9]+\]" \
    | sed 's/.*\] \[/  [/; s/\] / ] /'
  echo ""
  echo "ℹ️  挑一个真麦克风（通常是'MacBook 内置麦克风'或带 Mic 的 USB 设备），"
  echo "   然后重跑: AUDIO_DEV=\":3\" ./scripts/voice_record_demo.sh $SECONDS_REC"
  exit 0
fi

echo "🎤 开始录音（$SECONDS_REC 秒，设备=$AUDIO_DEV）… 对着麦克风说话"
ffmpeg -hide_banner -loglevel error \
  -f avfoundation -i "$AUDIO_DEV" -t "$SECONDS_REC" \
  -ar 16000 -ac 1 -c:a pcm_s16le -y "$WAV"
echo "✅ 录完: $(wc -c < "$WAV" | tr -d ' ') bytes → $WAV"

# 音量检测，太低就停（-50dB 以下基本是静音）
MEAN_DB=$(ffmpeg -hide_banner -i "$WAV" -af "volumedetect" -f null - 2>&1 \
  | grep "mean_volume" | grep -oE '\-?[0-9]+\.[0-9]+' | head -1)
echo "   音量 mean=${MEAN_DB}dB（正常说话应 > -40dB）"
if [ -n "$MEAN_DB" ] && python3 -c "import sys; sys.exit(0 if float('$MEAN_DB') < -50 else 1)" 2>/dev/null; then
  echo "⚠️  音量过低，可能录错设备或没说话。先用 afplay 听一下: afplay $WAV"
  echo "    确认没问题再继续。"
  afplay "$WAV" 2>/dev/null || true
  echo "还要继续送 STT 吗？(y/N)"
  read -r GO
  [ "$GO" != "y" ] && { rm -f "$WAV"; exit 1; }
fi

# ── ② STT ──
echo "🧠 识别中…"
STT_JSON=$(curl -s -X POST "$LG/v1/audio/transcribe" \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: audio/wav" \
  --data-binary @"$WAV")
TEXT=$(echo "$STT_JSON" | python3 -c "import sys,json; d=json.load(sys.stdin); print(d.get('text','').strip())")
PROV=$(echo "$STT_JSON" | python3 -c "import sys,json; print(json.load(sys.stdin).get('provider',''))" 2>/dev/null || echo "?")

if [ -z "$TEXT" ]; then
  echo "❌ STT 返回空（provider=$PROV）"
  echo "   原始响应: $STT_JSON"
  exit 1
fi
echo "👤 你说: $TEXT  (provider=$PROV)"

# ── ③ chat（voice 模态 → 回复会被压到 ≤80 字）──
echo "💬 请求 chat…"
ANSWER=$(curl -s -X POST "$LG/v1/chat-messages" \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d "{\"query\":$(python3 -c "import json,sys; print(json.dumps('$TEXT'))"),\"inputs\":{\"paper_id\":\"$PAPER\",\"site_id\":\"$SITE\",\"input_modality\":\"voice\"},\"conversation_id\":\"$CONV\",\"response_mode\":\"blocking\",\"user\":\"$PAPER\"}" \
  | python3 -c "import sys,json; print(json.load(sys.stdin).get('answer',''))")
echo "🤖 回复: $ANSWER"
[ -z "$ANSWER" ] && { echo "❌ chat 无返回"; exit 1; }

# ── ④ TTS ──
echo "🔊 合成音频…"
curl -s -X POST "$LG/v1/audio/synthesize" \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d "{\"text\":$(python3 -c "import json,sys; print(json.dumps('$ANSWER'))")}" \
  -D /tmp/voice_rec_hdr_$$ --output "$MP3"
CACHE=$(grep -i "^x-tts-cache:" /tmp/voice_rec_hdr_$$ | awk '{print $2}' | tr -d '\r')
echo "   $(wc -c < "$MP3" | tr -d ' ') bytes, cache=$CACHE"

# ── ⑤ 播放 ──
afplay "$MP3"

rm -f /tmp/voice_rec_hdr_$$ "$WAV" "$MP3"
