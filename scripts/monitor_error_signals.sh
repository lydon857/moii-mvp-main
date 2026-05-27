#!/usr/bin/env bash
# [MOII-271] MOII 错误日志巡检脚本
#
# dev team 日常巡检一键跑：算 4 个错误信号当下值（错误率 / LLM 超时 / DB pool / Redis），
# 超阈值的行用 [WARN]/[ALERT] 标，结果同时落 volumes/monitor/<date>.log。
#
# 用法：
#   ./scripts/monitor_error_signals.sh                 # 拍一次照
#   WATCH=1 ./scripts/monitor_error_signals.sh         # 每 60s 跑一次直到 Ctrl-C
#   WATCH=1 WATCH_INTERVAL=300 ...                     # 每 5 min（灰度期）
#
# 阈值（参考 docs/ops/MOII_错误日志监测_runbook.md §2）：
#   err_rate     > 1%       (5 min 窗)
#   llm_timeout  > 10/min   (1 min 窗)
#   db_active    >= 0.9 * max_connections
#   redis_ping   != PONG    (连续 3 次)

set -uo pipefail

LANGGRAPH_CT="${LANGGRAPH_CT:-moii-langgraph-moii}"
DB_CT="${DB_CT:-moii-db-postgres}"
REDIS_CT="${REDIS_CT:-moii-redis-1}"

ERR_RATE_THRESHOLD="${ERR_RATE_THRESHOLD:-1.0}"      # %
LLM_TIMEOUT_THRESHOLD="${LLM_TIMEOUT_THRESHOLD:-10}"  # 次/min
DB_POOL_RATIO_THRESHOLD="${DB_POOL_RATIO_THRESHOLD:-0.9}"

WATCH="${WATCH:-0}"
WATCH_INTERVAL="${WATCH_INTERVAL:-60}"

LOG_DIR="${LOG_DIR:-volumes/monitor}"
mkdir -p "$LOG_DIR"
LOG_FILE="$LOG_DIR/$(date +%Y-%m-%d).log"

# ANSI 色码（落 log 时去掉）
C_RESET=$'\033[0m'
C_WARN=$'\033[33m'
C_ALERT=$'\033[31m'
C_OK=$'\033[32m'

emit() {
  local level="$1"; shift
  local msg="$*"
  local ts
  ts="$(date +'%H:%M:%S')"
  local color="$C_OK"
  case "$level" in
    WARN)  color="$C_WARN" ;;
    ALERT) color="$C_ALERT" ;;
  esac
  printf "${color}[%s] %-5s %s${C_RESET}\n" "$ts" "$level" "$msg"
  printf "[%s] %-5s %s\n" "$ts" "$level" "$msg" >> "$LOG_FILE"
}

# 1) 错误率（5 min 窗，docker logs grep）
check_err_rate() {
  local err_n total_n rate ref
  if ! docker ps --format '{{.Names}}' 2>/dev/null | grep -q "^${LANGGRAPH_CT}$"; then
    emit WARN "err_rate skip: container '$LANGGRAPH_CT' 不存在 / 未运行"
    return
  fi
  err_n=$(docker logs "$LANGGRAPH_CT" --since 5m 2>&1 \
    | grep -cE "ERROR|Exception|Traceback" || true)
  total_n=$(docker logs "$LANGGRAPH_CT" --since 5m 2>&1 \
    | grep -cE "POST /v1/chat-messages" || true)
  if [ "$total_n" -eq 0 ]; then
    emit OK "err_rate=n/a (无请求样本, 5m 窗)"
    return
  fi
  rate=$(python3 -c "print(round(${err_n}/${total_n}*100, 2))")
  ref="docs/ops/MOII_故障定位_SOP.md §4.1"
  if python3 -c "import sys; sys.exit(0 if ${rate}>${ERR_RATE_THRESHOLD} else 1)"; then
    emit ALERT "err_rate=${rate}% threshold=${ERR_RATE_THRESHOLD}% (5m, err=${err_n}/total=${total_n})  ↪ ref: ${ref}"
  else
    emit OK "err_rate=${rate}% threshold=${ERR_RATE_THRESHOLD}% (5m, err=${err_n}/total=${total_n})"
  fi
}

# 2) LLM 超时（1 min 窗）
check_llm_timeout() {
  local n ref
  if ! docker ps --format '{{.Names}}' 2>/dev/null | grep -q "^${LANGGRAPH_CT}$"; then
    emit WARN "llm_timeout skip: container '$LANGGRAPH_CT' 不存在"
    return
  fi
  n=$(docker logs "$LANGGRAPH_CT" --since 1m 2>&1 \
    | grep -cE "LLM timeout|llm_timeout|deepseek.*timeout|ReadTimeout|httpx.*Timeout" || true)
  ref="docs/ops/MOII_错误日志监测_runbook.md §2.2"
  if [ "$n" -gt "$LLM_TIMEOUT_THRESHOLD" ]; then
    emit ALERT "llm_timeout=${n}/min threshold=${LLM_TIMEOUT_THRESHOLD}/min  ↪ ref: ${ref}"
  else
    emit OK "llm_timeout=${n}/min threshold=${LLM_TIMEOUT_THRESHOLD}/min"
  fi
}

# 3) DB 连接池
check_db_pool() {
  local sql out active total max_conn ratio ref
  if ! docker ps --format '{{.Names}}' 2>/dev/null | grep -q "^${DB_CT}$"; then
    emit WARN "db_pool skip: container '$DB_CT' 不存在"
    return
  fi
  sql="SELECT count(*) FILTER (WHERE state='active') AS active, count(*) AS total, current_setting('max_connections')::int AS max_conn FROM pg_stat_activity;"
  out=$(docker exec "$DB_CT" psql -U postgres -d moii -t -A -F'|' -c "$sql" 2>/dev/null || true)
  if [ -z "$out" ]; then
    emit WARN "db_pool skip: psql 查询失败（DB 可能未起 / moii db 不存在）"
    return
  fi
  active=$(echo "$out" | cut -d'|' -f1)
  total=$(echo "$out" | cut -d'|' -f2)
  max_conn=$(echo "$out" | cut -d'|' -f3)
  ratio=$(python3 -c "print(round(${active}/${max_conn}, 3))")
  ref="docs/ops/MOII_错误日志监测_runbook.md §2.3"
  if python3 -c "import sys; sys.exit(0 if ${ratio}>=${DB_POOL_RATIO_THRESHOLD} else 1)"; then
    emit ALERT "db_pool active=${active}/${max_conn} ratio=${ratio} (threshold>=${DB_POOL_RATIO_THRESHOLD})  ↪ ref: ${ref}"
  else
    emit OK "db_pool active=${active}/${max_conn} ratio=${ratio} (total=${total})"
  fi
}

# 4) Redis 健康
check_redis() {
  local pong mem dbsize ref
  if ! docker ps --format '{{.Names}}' 2>/dev/null | grep -q "^${REDIS_CT}$"; then
    emit WARN "redis skip: container '$REDIS_CT' 不存在"
    return
  fi
  pong=$(docker exec "$REDIS_CT" redis-cli ping 2>/dev/null || echo "FAIL")
  mem=$(docker exec "$REDIS_CT" redis-cli info memory 2>/dev/null | awk -F: '/^used_memory_human:/{print $2}' | tr -d '\r' || echo "?")
  dbsize=$(docker exec "$REDIS_CT" redis-cli dbsize 2>/dev/null || echo "?")
  ref="docs/ops/MOII_错误日志监测_runbook.md §2.4"
  if [ "$pong" != "PONG" ]; then
    emit ALERT "redis ping=${pong} (期望 PONG)  ↪ ref: ${ref}"
  else
    emit OK "redis ping=PONG mem=${mem} dbsize=${dbsize}"
  fi
}

run_once() {
  emit OK "── monitor round @ $(date +'%Y-%m-%d %H:%M:%S') ──"
  check_err_rate
  check_llm_timeout
  check_db_pool
  check_redis
  echo
}

if [ "$WATCH" = "1" ]; then
  emit OK "watch mode: interval=${WATCH_INTERVAL}s, Ctrl-C 退出"
  while true; do
    run_once
    sleep "$WATCH_INTERVAL"
  done
else
  run_once
fi
