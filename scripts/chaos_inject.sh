#!/usr/bin/env bash
# [MOII-272] chaos 注入脚本 — 模拟 DB / Redis / LLM 故障，验证服务自愈能力
#
# 每 INTERVAL 触发一种故障，N 秒后恢复，记录恢复时间到 chaos.log。
#
# 用法：
#   ./scripts/chaos_inject.sh                              # 默认 每 4h 一种
#   INTERVAL_SEC=240 DURATION_SEC=1800 ./scripts/chaos_inject.sh  # 30min 内每 4min 注入
#   CHAOS_TYPES=db,redis ./scripts/chaos_inject.sh         # 只注入 db / redis
#
# 故障类型：
#   db    — docker stop postgres 1min 后 start
#   redis — docker stop redis 1min 后 start
#   llm   — 不实际注入（需 mock；本地 deepseek 跑实际请求有自己超时）

set -e

INTERVAL_SEC="${INTERVAL_SEC:-14400}"   # 4h
DURATION_SEC="${DURATION_SEC:-86400}"   # 24h
DOWNTIME_SEC="${DOWNTIME_SEC:-60}"      # 故障持续 60s
CHAOS_TYPES="${CHAOS_TYPES:-db,redis}"  # 注入类型 csv

OUT_DIR="${OUT_DIR:-volumes/stress/chaos-$(date +%Y%m%d-%H%M%S)}"
mkdir -p "$OUT_DIR"
LOG="$OUT_DIR/chaos.log"

echo "[chaos] INTERVAL=${INTERVAL_SEC}s DURATION=${DURATION_SEC}s DOWNTIME=${DOWNTIME_SEC}s TYPES=$CHAOS_TYPES" | tee -a "$LOG"

# fail-safe：脚本异常退出/Ctrl-C/kill 时把已 stop 的容器拉起来
CURRENT_STOPPED=""
cleanup() {
  if [ -n "$CURRENT_STOPPED" ]; then
    echo "[$(date +'%H:%M:%S')] chaos.cleanup: docker start $CURRENT_STOPPED (trap)" | tee -a "$LOG"
    docker start "$CURRENT_STOPPED" > /dev/null 2>&1 || true
    CURRENT_STOPPED=""
  fi
}
trap cleanup EXIT INT TERM

# 解析 chaos types csv → array
IFS=',' read -ra TYPES <<< "$CHAOS_TYPES"

inject_db() {
  echo "[$(date +'%H:%M:%S')] chaos.db: docker stop moii-db-postgres ${DOWNTIME_SEC}s" | tee -a "$LOG"
  T0=$(date +%s)
  CURRENT_STOPPED="moii-db-postgres"
  docker stop moii-db-postgres > /dev/null 2>&1 || true
  sleep "$DOWNTIME_SEC"
  docker start moii-db-postgres > /dev/null 2>&1 || true
  CURRENT_STOPPED=""
  T1=$(date +%s)
  echo "[$(date +'%H:%M:%S')] chaos.db: recovered duration=$((T1-T0))s" | tee -a "$LOG"
}

inject_redis() {
  echo "[$(date +'%H:%M:%S')] chaos.redis: docker stop redis ${DOWNTIME_SEC}s" | tee -a "$LOG"
  T0=$(date +%s)
  CURRENT_STOPPED="moii-redis-1"
  docker stop moii-redis-1 > /dev/null 2>&1 || true
  sleep "$DOWNTIME_SEC"
  docker start moii-redis-1 > /dev/null 2>&1 || true
  CURRENT_STOPPED=""
  T1=$(date +%s)
  echo "[$(date +'%H:%M:%S')] chaos.redis: recovered duration=$((T1-T0))s" | tee -a "$LOG"
}

inject_llm() {
  # 真 LLM 超时由部署端 timeout 配置 + circuit breaker 自动处理
  # chaos 模式下不主动注入（避免影响真实业务）
  echo "[$(date +'%H:%M:%S')] chaos.llm: skipped (依赖部署端 timeout + circuit breaker 自动测试)" | tee -a "$LOG"
}

START_TS=$(date +%s)
END_TS=$((START_TS + DURATION_SEC))
ROUND=0

while [ $(date +%s) -lt $END_TS ]; do
  ROUND=$((ROUND + 1))
  CHAOS_TYPE="${TYPES[$(( (ROUND - 1) % ${#TYPES[@]} ))]}"

  case "$CHAOS_TYPE" in
    db)    inject_db ;;
    redis) inject_redis ;;
    llm)   inject_llm ;;
    *)     echo "[chaos] unknown type=$CHAOS_TYPE" | tee -a "$LOG" ;;
  esac

  # 下一次注入前先等
  sleep "$INTERVAL_SEC"
done

echo "[chaos] ✅ done rounds=$ROUND log=$LOG"
