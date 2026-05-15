#!/usr/bin/env bash
# T2 #98：MOII 5/31 demo 测试用户重置脚本
#
# 流程：
#   1. 读 .env 拿 DB 凭证
#   2. 跑 scripts/demo-seed.sql（事务包，失败回滚）
#   3. 打印验收摘要
#
# 用法：
#   bash scripts/demo-reset.sh           # 默认走 docker exec
#   FORCE_HOST=1 bash scripts/demo-reset.sh   # 强制走宿主 psql（连 5433）
#
# 退出码：0 成功 / 1 .env 读不到 / 2 psql 失败 / 3 验收数量不符 / 4 memory 表不存在

set -euo pipefail

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# ENV_FILE 可用 MOII_ENV_FILE 覆盖（worktree 跑无 .env 时指向主 worktree）
ENV_FILE="${MOII_ENV_FILE:-${PROJECT_ROOT}/.env}"
SEED_SQL="${PROJECT_ROOT}/scripts/demo-seed.sql"

# ── Step 1：读 .env ─────────────────────────────────────
if [[ ! -f "$ENV_FILE" ]]; then
    echo "❌ .env 不在 ${ENV_FILE}，先 cp .env.example .env 并填好"
    exit 1
fi

# review #98 P1：项目 .env / compose 用 DB_USERNAME 作为 Postgres 用户变量
# （docker-compose.yaml:878 POSTGRES_USER: ${DB_USERNAME:-postgres}），不是 DB_USER。
# 优先读 DB_USERNAME；兼容历史 DB_USER 作为 fallback；都缺时默认 postgres。
DB_USER="$(grep -E '^DB_USERNAME=' "$ENV_FILE" | head -1 | cut -d= -f2- || true)"
if [[ -z "$DB_USER" ]]; then
    DB_USER="$(grep -E '^DB_USER=' "$ENV_FILE" | head -1 | cut -d= -f2- || true)"
fi
DB_USER="${DB_USER:-postgres}"
DB_PASSWORD="$(grep -E '^DB_PASSWORD=' "$ENV_FILE" | head -1 | cut -d= -f2- || true)"
DB_NAME="${DB_NAME_OVERRIDE:-moii}"

if [[ -z "${DB_PASSWORD:-}" ]]; then
    echo "❌ .env 缺 DB_PASSWORD"
    exit 1
fi

# ── Step 2：选执行路径（docker exec vs 宿主 psql）────────
USE_DOCKER="${USE_DOCKER:-auto}"
if [[ "${FORCE_HOST:-0}" == "1" ]]; then
    USE_DOCKER="no"
elif [[ "$USE_DOCKER" == "auto" ]]; then
    if docker ps --format '{{.Names}}' 2>/dev/null | grep -q '^moii-db-postgres$'; then
        USE_DOCKER="yes"
    else
        USE_DOCKER="no"
    fi
fi

run_psql() {
    if [[ "$USE_DOCKER" == "yes" ]]; then
        docker exec -i -e PGPASSWORD="$DB_PASSWORD" moii-db-postgres \
            psql -U "$DB_USER" -d "$DB_NAME" -v ON_ERROR_STOP=1 "$@"
    else
        PGPASSWORD="$DB_PASSWORD" \
            psql -h "${DB_HOST_HOST:-127.0.0.1}" -p "${DB_PORT_HOST:-5433}" \
            -U "$DB_USER" -d "$DB_NAME" -v ON_ERROR_STOP=1 "$@"
    fi
}

# ── Step 3：memory_* 表存在性前置检查 ────────────────────
# review #98 P1：seed.sql 写 memory_facts / memory_fact_log / memory_profiles，
# 这三张表不在 postgres-init/*.sql 或 api-server/apps/memory/ddl.py 里，由
# langgraph-server/core/db_pool.py:_ensure_memory_tables() 在 langgraph-moii 启动
# 时兜底创建。clean DB 只起 db_postgres 直接跑本脚本会因表不存在而失败。
# 这里前置检查，缺表就提示先起 langgraph-moii 让它建表，不静默继续。
REQUIRED_TABLES=("memory_facts" "memory_fact_log" "memory_profiles")
echo "▶ 检查 memory 表存在性 ..."
MISSING=()
for tbl in "${REQUIRED_TABLES[@]}"; do
    EXISTS="$(run_psql -t -A -c "SELECT to_regclass('public.${tbl}') IS NOT NULL;")"
    if [[ "$EXISTS" != "t" ]]; then
        MISSING+=("$tbl")
    fi
done
if (( ${#MISSING[@]} > 0 )); then
    echo "❌ 缺表：${MISSING[*]}"
    echo ""
    echo "  这些表由 langgraph-server/core/db_pool.py:_ensure_memory_tables() 启动时建。"
    echo "  请先起 langgraph-moii 等它完成表初始化（看到 'memory tables ensured' 日志），再跑本脚本："
    echo "    docker compose up -d langgraph-moii"
    echo "    docker compose logs -f langgraph-moii | grep -i 'memory tables'"
    exit 4
fi
echo "  3 张 memory 表齐"
echo ""

# ── Step 4：执行 seed ───────────────────────────────────
echo "▶ 通过 $([ "$USE_DOCKER" = "yes" ] && echo 'docker exec' || echo '宿主 psql:5433') 跑 demo-seed.sql"
echo "  目标库：$DB_NAME / 用户：$DB_USER"
echo ""

if ! run_psql < "$SEED_SQL"; then
    echo "❌ psql 执行失败（事务已回滚）"
    exit 2
fi

# ── Step 5：验收 — A/B 两用户都在 + 每用户 ≥9 条 fact ──────
# review #98 P2：仅遍历 GROUP BY 结果会漏掉"用户完全缺失"场景（0 行不进 loop）。
# 改成先声明期望 paper_id 集合，再按集合判存在 + 计数。
echo ""
echo "▶ 验收 — A/B 用户存在 + 每用户 ≥9 条 fact"

EXPECT_PER_USER=9
EXPECTED_PAPERS=("CARD_DEMO_A_M" "CARD_DEMO_B_F")

COUNTS="$(run_psql -t -A -c "
    SELECT paper_id || ':' || COUNT(*) FROM memory_facts
    WHERE paper_id IN ('CARD_DEMO_A_M','CARD_DEMO_B_F')
    GROUP BY paper_id ORDER BY paper_id;
")"

declare -A FOUND
for row in $COUNTS; do
    pid="${row%:*}"
    cnt="${row#*:}"
    FOUND["$pid"]="$cnt"
done

FAIL=0
for pid in "${EXPECTED_PAPERS[@]}"; do
    if [[ -z "${FOUND[$pid]:-}" ]]; then
        echo "  ❌ ${pid}: 0 条（用户缺失 — seed 未生效）"
        FAIL=$((FAIL+1))
        continue
    fi
    cnt="${FOUND[$pid]}"
    if (( cnt >= EXPECT_PER_USER )); then
        echo "  ✅ ${pid}: ${cnt} 条（≥ ${EXPECT_PER_USER}）"
    else
        echo "  ❌ ${pid}: ${cnt} 条（< ${EXPECT_PER_USER}）"
        FAIL=$((FAIL+1))
    fi
done

if (( FAIL > 0 )); then
    echo ""
    echo "❌ 验收失败 — 上面 $FAIL 个用户检查不通过"
    exit 3
fi

echo ""
echo "🎉 demo seed 完成。当前消费链路状态（W1 5/12）："
echo ""
echo "  ✅ memory_facts 落库（本脚本验收通过）"
echo "  ❌ T3 #99 未开工：memory.get_facts handler 未上线"
echo "  ❌ T4 #100 未开工：food.py 没 _personalize_filter"
echo "  ❌ T6 #101 未开工：dispatcher 没改 _personalized_greeting"
echo "  ⚠️  intake.py:_facts_to_summary allow-list 仅认 7 个 legacy key"
echo "      （不含 sex/age_range/account_level/area_name 4 个 demographics）"
echo ""
echo "  ⇒ 现在 curl /v1/chat-messages：A/B 用户回复一致（预期，非 bug）"
echo ""
echo "  T4 落地后：A/B 问'吃什么' Top-3 出现差异（A 高蛋白 / B 低脂）"
echo "  T6 落地后：首条问候带画像 hint（A: CS2 通宵 / B: 原神 下午）"
echo ""
echo "下一步："
echo "   1) 起 langgraph 让 profile_generator 后台跑生成 memory_profiles："
echo "      docker compose up -d langgraph-moii"
echo "   2) 等 T3/T4/T6 合 main 后再跑 demo runbook 验差异（执行清单 §五 V3/V4）"
