#!/bin/bash
# chat followup 体验回归 smoke
# 用法: bash scripts/smoke-chat-followup.sh [轮数默认 3]
set -e
ROUNDS="${1:-3}"
TOKEN="${LANGGRAPH_API_TOKEN:-49467e64ac00630253f4688726502955b628d5164202cfbf65f797f809276126}"
HOST="${HOST:-http://localhost:8100}"

QUERIES=(
  "你好"
  "有啥游戏好玩"
  "还有吗"
  "联机的"
  "除了fps呢"
  "roguelike 的"
  "再来 3 个"
  "不要原神"
)

for round in $(seq 1 $ROUNDS); do
  # 每轮独立 conv_id + paper_id 避免跨 session history 污染测试
  STAMP=$(date +%s%N)
  CID="smoke-fu-r${round}-${STAMP}"
  PID="smoke-user-${STAMP}"
  echo "================================================================"
  echo "  ROUND $round / $ROUNDS  conv=$CID  paper=$PID"
  echo "================================================================"
  for Q in "${QUERIES[@]}"; do
    body=$(python3 -c "import json; print(json.dumps({'query':'$Q','conversation_id':'$CID','user':'smoke','response_mode':'blocking','inputs':{'paper_id':'$PID','site_id':'5009992233'}}))")
    resp=$(curl -s -X POST "$HOST/v1/chat-messages" \
      -H "Authorization: Bearer $TOKEN" \
      -H "Content-Type: application/json" \
      -d "$body" --max-time 60)
    ans=$(echo "$resp" | python3 -c "import sys,json; d=json.load(sys.stdin); print(d.get('answer','(err: '+str(d)[:100]+')'))")
    printf "Q: %s\nA: %s\n\n" "$Q" "$ans"
    sleep 0.3
  done
done
