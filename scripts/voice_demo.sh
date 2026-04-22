#!/usr/bin/env bash
# 语音代理演示：文本输入 → 走 chat → TTS → afplay 播放
# 用法: ./scripts/voice_demo.sh "你想说的话"
# 例子: ./scripts/voice_demo.sh "充100送多少"

set -e
cd "$(dirname "$0")/.."

TOKEN=$(grep ^LANGGRAPH_API_TOKEN .env | cut -d= -f2)
LG=http://localhost:8100
CONV="voice_demo_$(date +%s)"
PAPER="demo_user"
SITE="5009992233"

QUERY=${1:-"充100送多少"}
echo "👤 用户: $QUERY"

# 1) chat → 拿文本回复
ANSWER=$(curl -s -X POST "$LG/v1/chat-messages" \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d "{\"query\":\"$QUERY\",\"inputs\":{\"paper_id\":\"$PAPER\",\"site_id\":\"$SITE\",\"input_modality\":\"voice\"},\"conversation_id\":\"$CONV\",\"response_mode\":\"blocking\",\"user\":\"$PAPER\"}" \
  | python3 -c "import sys,json; print(json.load(sys.stdin).get('answer',''))")

echo "🤖 回复: $ANSWER"
[ -z "$ANSWER" ] && { echo "❌ chat 无返回"; exit 1; }

# 2) TTS → 生成 mp3
TMP=/tmp/voice_demo_$$.mp3
curl -s -X POST "$LG/v1/audio/synthesize" \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d "{\"text\":$(python3 -c "import json,sys; print(json.dumps('$ANSWER'))")}" \
  -D /tmp/voice_demo_hdr_$$ \
  --output "$TMP"

CACHE=$(grep -i "^x-tts-cache:" /tmp/voice_demo_hdr_$$ | awk '{print $2}' | tr -d '\r')
BYTES=$(wc -c < "$TMP" | tr -d ' ')
echo "🔊 TTS: $BYTES bytes, cache=$CACHE"

# 3) 播放
if command -v afplay >/dev/null; then
  afplay "$TMP"
elif command -v ffplay >/dev/null; then
  ffplay -nodisp -autoexit "$TMP"
else
  echo "ℹ️ 没装 afplay/ffplay，音频保存在 $TMP，自己用播放器打开"
fi

rm -f /tmp/voice_demo_hdr_$$
