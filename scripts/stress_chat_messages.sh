#!/usr/bin/env bash
# [MOII-272] chat-messages 持续压测脚本
#
# 每 INTERVAL 秒调一次 chat-messages，记录 latency / status / answer_len 到 JSONL，
# 错误时单独 dump 到 errors/ 目录方便排查。
#
# 用法：
#   ./scripts/stress_chat_messages.sh                            # 默认 24h
#   DURATION_SEC=1800 ./scripts/stress_chat_messages.sh          # 30min sample
#   INTERVAL_SEC=30 LANGGRAPH_API_TOKEN=xxx ./scripts/stress_chat_messages.sh
#
# 必需 env: LANGGRAPH_API_TOKEN
# 可选 env: BASE_URL / INTERVAL_SEC / DURATION_SEC / SITE_ID / PAPER_ID

set -e

BASE_URL="${BASE_URL:-http://localhost:8100}"
TOKEN="${LANGGRAPH_API_TOKEN:?LANGGRAPH_API_TOKEN env required}"
INTERVAL_SEC="${INTERVAL_SEC:-30}"
DURATION_SEC="${DURATION_SEC:-86400}"  # 默认 24h
CURL_MAX_TIME="${CURL_MAX_TIME:-60}"   # 单请求超时（s）— 30min sample 显示首次 LLM cold-start ~30s 会卡边界，默认放到 60s
SITE_ID="${SITE_ID:-5009992233}"
PAPER_ID="${PAPER_ID:-000000007}"
MACHINE_ID="${MACHINE_ID:-PC017}"

OUT_DIR="${OUT_DIR:-volumes/stress/$(date +%Y%m%d-%H%M%S)}"
mkdir -p "$OUT_DIR/errors"
JSONL="$OUT_DIR/results.jsonl"
ERR_LOG="$OUT_DIR/errors.log"

# 用户对话池（覆盖主要 intent）
QUERIES=(
  "你好"
  "推荐一个游戏"
  "我余额还有多少"
  "今天天气怎么样"
  "记住我喜欢辣"
  "鼠标坏了"
  "充值有什么优惠"
  "薯片多少钱"
  "可以开发票吗"
  "声音怎么这么大"
)

echo "[stress] BASE_URL=$BASE_URL INTERVAL=${INTERVAL_SEC}s DURATION=${DURATION_SEC}s"
echo "[stress] OUT=$OUT_DIR"
echo "[stress] expected requests: $((DURATION_SEC / INTERVAL_SEC))"

START_TS=$(date +%s)
END_TS=$((START_TS + DURATION_SEC))
COUNT=0
ERRORS=0

while [ $(date +%s) -lt $END_TS ]; do
  COUNT=$((COUNT + 1))
  Q="${QUERIES[$((COUNT % ${#QUERIES[@]}))]}"
  CONV="stress-$(date +%s)-$COUNT"
  REQ_START=$(date +%s.%N)

  # 构造 payload 文件（避免 bash inline quoting 破坏 Python heredoc）
  PAYLOAD="$OUT_DIR/_tmp_payload.json"
  cat > "$PAYLOAD" <<EOF
{"inputs":{"site_id":"${SITE_ID}"},"query":"${Q}","user":"${PAPER_ID}-${MACHINE_ID}","response_mode":"blocking","conversation_id":"${CONV}"}
EOF

  HTTP_CODE=$(curl -sS -o "$OUT_DIR/_tmp_resp.json" -w "%{http_code}" \
    --max-time "$CURL_MAX_TIME" \
    -X POST "$BASE_URL/v1/chat-messages" \
    -H "Content-Type: application/json" \
    -H "Authorization: Bearer $TOKEN" \
    --data @"$PAYLOAD" 2>>"$ERR_LOG" || echo "000")

  REQ_END=$(date +%s.%N)
  LATENCY_MS=$(python3 -c "print(int(($REQ_END - $REQ_START) * 1000))")

  # 解析响应
  if [ "$HTTP_CODE" = "200" ]; then
    ANSWER_LEN=$(python3 -c "
import json
try:
  d = json.load(open('$OUT_DIR/_tmp_resp.json'))
  print(len(d.get('answer','') or ''))
except: print(0)
")
    INTENT=$(python3 -c "
import json
try:
  d = json.load(open('$OUT_DIR/_tmp_resp.json'))
  print(d.get('metadata',{}).get('intent','?'))
except: print('?')
")
    STATUS="ok"
  else
    ANSWER_LEN=0
    INTENT="?"
    STATUS="error"
    ERRORS=$((ERRORS + 1))
    cp "$OUT_DIR/_tmp_resp.json" "$OUT_DIR/errors/err-${COUNT}-${HTTP_CODE}.json" 2>/dev/null || true
  fi

  # 写 JSONL（每行一个 request 结果）
  echo "{\"ts\":$(date +%s),\"count\":$COUNT,\"query\":\"$Q\",\"http_code\":$HTTP_CODE,\"latency_ms\":$LATENCY_MS,\"answer_len\":$ANSWER_LEN,\"intent\":\"$INTENT\",\"status\":\"$STATUS\"}" >> "$JSONL"

  # 进度打印（每 10 次）
  if [ $((COUNT % 10)) -eq 0 ]; then
    echo "[stress] count=$COUNT errors=$ERRORS elapsed=$(( $(date +%s) - START_TS ))s"
  fi

  sleep "$INTERVAL_SEC"
done

rm -f "$OUT_DIR/_tmp_resp.json"
echo "[stress] ✅ done count=$COUNT errors=$ERRORS rate=$(python3 -c "print(f'{$ERRORS/$COUNT*100:.2f}%')" )"
echo "[stress] result: $JSONL"
