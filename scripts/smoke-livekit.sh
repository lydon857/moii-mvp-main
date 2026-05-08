#!/usr/bin/env bash
# LiveKit 端到端 smoke：拿 token → 加 room → 推假音频 → 收 Agent 应答
#
# 用法:
#   export LIVEKIT_API_KEY=...
#   export LIVEKIT_API_SECRET=...
#   export LIVEKIT_URL=ws://localhost:7880        # 默认值，可不设
#   export LANGGRAPH_URL=http://localhost:8100    # 默认值
#   export LANGGRAPH_API_TOKEN=...                # 必填
#   ./scripts/smoke-livekit.sh
#
# 前置：服务端 LIVEKIT_ENABLED=true、`docker compose --profile livekit up -d` 已起。
set -eu

cd "$(dirname "$0")/.."

LANGGRAPH_URL="${LANGGRAPH_URL:-http://localhost:8100}"
LIVEKIT_URL="${LIVEKIT_URL:-ws://localhost:7880}"
SITE_ID="${SMOKE_SITE_ID:-store-smoke}"
MACHINE_NO="${SMOKE_MACHINE_NO:-PC999}"

log() { printf '\033[36m[smoke]\033[0m %s\n' "$*"; }
err() { printf '\033[31m[smoke]\033[0m %s\n' "$*" >&2; }

# ── 1. env 校验 ─────────────────────────────────────────
[ -n "${LANGGRAPH_API_TOKEN:-}" ] || { err "缺 LANGGRAPH_API_TOKEN"; exit 2; }
[ -n "${LIVEKIT_API_KEY:-}" ] || { err "缺 LIVEKIT_API_KEY（仅 token 校验/调试用，本地不实际签）"; }
[ -n "${LIVEKIT_API_SECRET:-}" ] || { err "缺 LIVEKIT_API_SECRET（仅 token 校验/调试用，本地不实际签）"; }

# ── 2. token 端点是否可达 ───────────────────────────────
log "ping token endpoint $LANGGRAPH_URL/v1/livekit/token"
http_code=$(curl -s -o /tmp/lk-token.json -w '%{http_code}' \
    -X POST "$LANGGRAPH_URL/v1/livekit/token" \
    -H "Authorization: Bearer $LANGGRAPH_API_TOKEN" \
    -H "Content-Type: application/json" \
    -d "{\"site_id\":\"$SITE_ID\",\"machine_no\":\"$MACHINE_NO\"}" || echo "000")

case "$http_code" in
    200) log "token 端点 OK" ;;
    503) err "token 端点 503：服务端 LIVEKIT_ENABLED=false，先打开"; exit 3 ;;
    400) err "token 端点 400：site_id/machine_no 校验失败 → $(cat /tmp/lk-token.json)"; exit 4 ;;
    500) err "token 端点 500：服务端缺凭证或签发失败 → $(cat /tmp/lk-token.json)"; exit 5 ;;
    000) err "token 端点连不上：langgraph-server 没起？($LANGGRAPH_URL)"; exit 6 ;;
    *)   err "token 端点意外 $http_code → $(cat /tmp/lk-token.json)"; exit 7 ;;
esac

# ── 3. python 依赖检查 ──────────────────────────────────
if ! python3 -c "import livekit" 2>/dev/null; then
    err "缺 python livekit 客户端：pip install livekit livekit-api"
    exit 8
fi

# ── 4. 跑实际 e2e ───────────────────────────────────────
exec python3 scripts/smoke_livekit.py \
    --token-endpoint "$LANGGRAPH_URL/v1/livekit/token" \
    --langgraph-token "$LANGGRAPH_API_TOKEN" \
    --site-id "$SITE_ID" \
    --machine-no "$MACHINE_NO" \
    --audio scripts/mic_record.wav \
    --timeout-sec 45
