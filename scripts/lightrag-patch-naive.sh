#!/usr/bin/env bash
# Patch LightRAG container to disable entity extraction (naive-only mode).
#
# 背景：LightRAG 1.4.15 没提供禁用 entity extraction 的 flag/env，但 naive 查询
# 不需要图谱。本脚本 patch 容器内的 _process_extract_entities 方法，让它直接
# return [] —— ingest 只走 embedding，不调 LLM。
#
# 详见 docs/architecture/lightrag_naive_integration.md
#
# 用法：
#   bash scripts/lightrag-patch-naive.sh                  # 默认 moii-lightrag
#   bash scripts/lightrag-patch-naive.sh other-container  # 指定容器
#   CONTAINER=foo bash scripts/lightrag-patch-naive.sh    # 通过环境变量
#
# 行为：
#   - 幂等：已 patch 时直接退出（[skip]）
#   - 未启动：自动 docker start
#   - 应用后：重启容器、清 .pyc 缓存、等待 /health 200、验证 patch 仍在
#   - 失败时：非 0 退出码，方便 CI 捕获

set -euo pipefail

CONTAINER="${CONTAINER:-${1:-moii-lightrag}}"
SRC_PATH="/app/lightrag/lightrag.py"
MARK="PATCHED: naive-only mode"
HEALTH_URL="http://localhost:9621/health"
HEALTH_TIMEOUT_SEC=120

log() { echo "[lightrag-patch] $*"; }

wait_health() {
    local deadline=$(( $(date +%s) + HEALTH_TIMEOUT_SEC ))
    until curl -sf "$HEALTH_URL" >/dev/null 2>&1; do
        if [ "$(date +%s)" -ge "$deadline" ]; then
            log "ERROR: $HEALTH_URL did not return 200 within ${HEALTH_TIMEOUT_SEC}s"
            return 1
        fi
        sleep 2
    done
}

# 1. 容器存在性检查
if ! docker ps -a --format '{{.Names}}' | grep -qx "$CONTAINER"; then
    log "ERROR: container '$CONTAINER' not found"
    log "提示：先 docker run / docker compose up 起容器，再跑本脚本"
    exit 1
fi

# 2. 确保容器在跑
state=$(docker inspect -f '{{.State.Status}}' "$CONTAINER")
if [ "$state" != "running" ]; then
    log "container '$CONTAINER' state=$state, starting..."
    docker start "$CONTAINER" >/dev/null
    wait_health
fi

# 3. 幂等检查：如果 patch 已存在就跳过
if docker exec "$CONTAINER" grep -q "$MARK" "$SRC_PATH" 2>/dev/null; then
    log "[skip] patch already applied at $SRC_PATH"
    exit 0
fi

# 4. 应用 patch（用 Python regex 匹配方法签名，不依赖行号 — 更耐 LightRAG 升级）
log "applying patch to $SRC_PATH..."
docker exec -i "$CONTAINER" python3 - "$SRC_PATH" "$MARK" <<'PY'
import re
import sys

src_path, mark = sys.argv[1], sys.argv[2]
with open(src_path) as f:
    code = f.read()

# 已包含 mark：理论上前一步已检查，这里再防一次
if mark in code:
    print("[noop] mark already present", flush=True)
    sys.exit(0)

# 匹配 _process_extract_entities 方法签名（含多行参数）+ -> list: 之前的换行
pattern = re.compile(
    r"(async def _process_extract_entities\([\s\S]+?\) -> list:\n)",
)
replacement = r"\1        return []  # " + mark + "\n"
new_code, n = pattern.subn(replacement, code, count=1)
if n != 1:
    print(f"ERROR: pattern matched {n} times (expected 1) — LightRAG source may have changed", flush=True)
    sys.exit(2)

with open(src_path, "w") as f:
    f.write(new_code)
print("[ok] patch written", flush=True)
PY

# 5. 清 .pyc 缓存（防 Python 用 stale bytecode）
docker exec "$CONTAINER" bash -c 'find /app/lightrag -name __pycache__ -prune -exec rm -rf {} + 2>/dev/null || true'

# 6. 重启容器让 patch 生效
log "restarting container..."
docker restart "$CONTAINER" >/dev/null
wait_health

# 7. 验证
if docker exec "$CONTAINER" grep -q "$MARK" "$SRC_PATH"; then
    log "[ok] patch verified at $SRC_PATH (entity extraction disabled)"
else
    log "ERROR: patch verification failed — mark not found after restart"
    exit 3
fi
