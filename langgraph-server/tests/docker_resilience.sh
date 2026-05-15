#!/bin/bash
# Docker 韧性验证脚本（需在宿主机运行）
# 用法: bash tests/docker_resilience.sh

set -euo pipefail

CONTAINER="moii-langgraph-bot8p"
PASS=0
FAIL=0

check() {
    local name="$1"
    local result="$2"
    if [ "$result" = "PASS" ]; then
        echo "[PASS] $name"
        PASS=$((PASS + 1))
    else
        echo "[FAIL] $name"
        FAIL=$((FAIL + 1))
    fi
}

echo "=== Docker 韧性验证 ==="
echo "容器: $CONTAINER"
echo ""

# 1. 容器是否运行
echo "--- 1. 容器状态 ---"
if docker ps --format '{{.Names}}' | grep -q "^${CONTAINER}$"; then
    check "容器正在运行" "PASS"
else
    check "容器正在运行" "FAIL"
    echo "容器未运行，跳过后续检查"
    exit 1
fi

# 2. 健康检查端点
echo ""
echo "--- 2. 健康检查端点 ---"
HEALTH_CODE=$(docker exec "$CONTAINER" curl -s -o /dev/null -w '%{http_code}' http://localhost:8000/health 2>/dev/null || echo "000")
if [ "$HEALTH_CODE" = "200" ]; then
    check "/health 返回 200" "PASS"
else
    check "/health 返回 200 (实际: $HEALTH_CODE)" "FAIL"
fi

# 3. 关键环境变量
echo ""
echo "--- 3. 关键环境变量 ---"
for var in BOT8P_API_TOKEN MENU_API_URL UPSTREAM_AUTH_USERNAME; do
    val=$(docker exec "$CONTAINER" printenv "$var" 2>/dev/null || echo "")
    if [ -n "$val" ]; then
        check "$var 已设置" "PASS"
    else
        check "$var 已设置" "FAIL"
    fi
done

# 4. 内存基线
echo ""
echo "--- 4. 内存基线 ---"
MEM=$(docker stats "$CONTAINER" --no-stream --format '{{.MemUsage}}' 2>/dev/null || echo "N/A")
echo "  内存使用: $MEM"
check "内存基线采集" "PASS"

# 5. 进程数
echo ""
echo "--- 5. 进程健康 ---"
PROC_COUNT=$(docker exec "$CONTAINER" sh -c 'ps aux | grep -c "[p]ython"' 2>/dev/null || echo "0")
if [ "$PROC_COUNT" -gt 0 ]; then
    check "Python 进程存在 ($PROC_COUNT 个)" "PASS"
else
    check "Python 进程存在" "FAIL"
fi

# 6. 依赖可用性
echo ""
echo "--- 6. 关键依赖 ---"
docker exec "$CONTAINER" python -c "
import sys
missing = []
for mod in ['fastapi', 'httpx', 'langchain_core', 'asyncpg']:
    try:
        __import__(mod)
    except ImportError:
        missing.append(mod)
if missing:
    print('MISSING: ' + ', '.join(missing))
    sys.exit(1)
print('ALL_OK')
" 2>/dev/null
if [ $? -eq 0 ]; then
    check "关键 Python 依赖完整" "PASS"
else
    check "关键 Python 依赖完整" "FAIL"
fi

# 汇总
echo ""
echo "=== 结果汇总 ==="
echo "通过: $PASS"
echo "失败: $FAIL"
echo "总计: $((PASS + FAIL))"

if [ "$FAIL" -gt 0 ]; then
    exit 1
fi
