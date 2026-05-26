#!/usr/bin/env bash
# [MOII-272] 监测脚本 — 每 60s 采样容器资源 + 错误率，写 metrics.jsonl
#
# 监测维度：
# - 容器 stats: CPU % / mem usage / mem limit
# - Pod 重启次数: docker ps restart count
# - chat-messages 错误率: 从 stress jsonl 反推 5min 滚动窗
# - p95 latency: 同上 (rolling 5min)

set -e

DURATION_SEC="${DURATION_SEC:-86400}"
INTERVAL_SEC="${INTERVAL_SEC:-60}"
STRESS_DIR="${STRESS_DIR:-volumes/stress}"
OUT_DIR="${OUT_DIR:-$STRESS_DIR/monitor-$(date +%Y%m%d-%H%M%S)}"
mkdir -p "$OUT_DIR"
METRICS="$OUT_DIR/metrics.jsonl"

CONTAINERS=(
  moii-langgraph-moii
  moii-langgraph-bot8p
  moii-db-postgres
  moii-redis-1
  moii-lightrag
)

echo "[monitor] INTERVAL=${INTERVAL_SEC}s DURATION=${DURATION_SEC}s STRESS_DIR=$STRESS_DIR"
echo "[monitor] OUT=$METRICS"

START_TS=$(date +%s)
END_TS=$((START_TS + DURATION_SEC))

while [ $(date +%s) -lt $END_TS ]; do
  TS=$(date +%s)

  # 各容器 stats（一次性 docker stats --no-stream）
  STATS_JSON=$(docker stats --no-stream --format "{{json .}}" "${CONTAINERS[@]}" 2>/dev/null | python3 -c "
import json, sys
out = []
for line in sys.stdin:
  try:
    d = json.loads(line)
    out.append({
      'name': d.get('Name',''),
      'cpu_pct': float((d.get('CPUPerc','0%') or '0%').rstrip('%')),
      'mem_usage': d.get('MemUsage',''),
      'mem_pct': float((d.get('MemPerc','0%') or '0%').rstrip('%')),
    })
  except: pass
print(json.dumps(out))
" 2>/dev/null || echo '[]')

  # 重启次数（docker inspect RestartCount）
  RESTARTS=$(python3 -c "
import subprocess, json
counts = {}
for c in '${CONTAINERS[@]}'.split():
  try:
    r = subprocess.check_output(['docker','inspect','--format','{{.RestartCount}}',c]).strip().decode()
    counts[c] = int(r)
  except: counts[c] = 0
print(json.dumps(counts))
")

  # stress jsonl 5min 滚动窗错误率 + p95
  RECENT_METRICS=$(python3 -c "
import json, glob, os
import statistics
# 找最新 stress jsonl
files = sorted(glob.glob('$STRESS_DIR/*/results.jsonl'), key=os.path.getmtime, reverse=True)
if not files:
  print(json.dumps({'count':0,'error_rate':0,'p95_ms':0}))
else:
  cutoff = $TS - 300  # 5min 窗
  rows = []
  with open(files[0]) as f:
    for line in f:
      try:
        r = json.loads(line)
        if r.get('ts',0) >= cutoff:
          rows.append(r)
      except: pass
  if not rows:
    print(json.dumps({'count':0,'error_rate':0,'p95_ms':0}))
  else:
    err = sum(1 for r in rows if r.get('status') != 'ok')
    latencies = sorted(r.get('latency_ms',0) for r in rows)
    p95_idx = int(len(latencies) * 0.95)
    p95 = latencies[p95_idx] if latencies else 0
    print(json.dumps({
      'count': len(rows),
      'error_rate': round(err / len(rows) * 100, 2) if rows else 0,
      'p95_ms': p95,
    }))
")

  echo "{\"ts\":$TS,\"stats\":$STATS_JSON,\"restarts\":$RESTARTS,\"window_5min\":$RECENT_METRICS}" >> "$METRICS"

  # 进度
  python3 -c "
import json
m = json.loads('''$RECENT_METRICS''')
print(f'[monitor t=$TS] count={m[\"count\"]} err_rate={m[\"error_rate\"]}% p95={m[\"p95_ms\"]}ms')
"

  sleep "$INTERVAL_SEC"
done

echo "[monitor] ✅ done $METRICS"
