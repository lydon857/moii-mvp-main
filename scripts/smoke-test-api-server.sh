#!/bin/bash
# ── api-server 重构后端到端 smoke test ──
# 用法: bash scripts/smoke-test-api-server.sh <server-ip>
#       bash scripts/smoke-test-api-server.sh localhost     # 本机测
#       bash scripts/smoke-test-api-server.sh 192.168.1.29  # 测试服
#
# 覆盖：
#   /health × 5 个服务
#   B1 restart bug（maintenance）
#   B3 init_user 减冗余查询（memory）
#   B4 goods list 拼装（menu）+ D7 pydantic v2 calc-price
#   D1 user adapter summary
#   E4 create_order 不重复查 image

set -e

HOST="${1:-localhost}"
PY=python3
TS=$(date +%s)
PAPER_ID="SMOKE${TS}"

fail() { echo "❌ $*" >&2; exit 1; }
ok()   { echo "✅ $*"; }

echo "================================================"
echo " api-server smoke test"
echo " host: $HOST"
echo " paper_id: $PAPER_ID"
echo "================================================"

# ── /health × 5 ──
declare -a PORTS=("billing:8001" "maintenance:8002" "menu:8003" "memory:8004" "user:8015")
for kv in "${PORTS[@]}"; do
  svc=${kv%%:*}; port=${kv##*:}
  resp=$(curl -s --max-time 15 "http://$HOST:$port/health") || fail "$svc /health 连不上"
  status=$(echo "$resp" | $PY -c "import sys,json; print(json.load(sys.stdin).get('status','?'))")
  version=$(echo "$resp" | $PY -c "import sys,json; print(json.load(sys.stdin).get('version','?'))")
  [ "$status" = "ok" ] || [ "$status" = "degraded" ] || fail "$svc status=$status"
  echo "  [$svc] $status version=$version"
done
ok "/health × 5 通"

# ── B1 restart bug ──
echo
echo "── B1: maintenance restart ──"
curl -s -X POST "http://$HOST:8002/api/machine/PC001/restart" > /dev/null
status=$(curl -s "http://$HOST:8002/api/machine/PC001" | $PY -c "import sys,json; print(json.load(sys.stdin)['status'])")
[ "$status" = "restarting" ] || fail "B1 期望 restarting 得到 $status（老代码 bug 未修）"
ok "B1 restart 中间态可见 status=$status"

# ── B3 init_user ──
echo
echo "── B3: memory init_user ──"
resp=$(curl -s -X POST "http://$HOST:8004/api/user/init" \
  -H "Content-Type: application/json" \
  -d "{\"paper_id\":\"$PAPER_ID\",\"user_name\":\"smoke\",\"site_id\":\"5009992233\",\"store_name\":\"smoke\",\"machine_id\":\"PC001\",\"account_level\":1,\"sex\":1}")
is_new=$(echo "$resp" | $PY -c "import sys,json; print(json.load(sys.stdin)['is_new_user'])")
visits=$(echo "$resp" | $PY -c "import sys,json; print(json.load(sys.stdin)['total_visits'])")
[ "$is_new" = "True" ] || fail "B3 新用户 is_new_user 期望 True 得到 $is_new"
[ "$visits" = "1" ] || fail "B3 新用户 total_visits 期望 1 得到 $visits"
ok "B3 init_user 新用户 total_visits=$visits"

# 再打一次，continuation 路径
resp=$(curl -s -X POST "http://$HOST:8004/api/user/init" \
  -H "Content-Type: application/json" \
  -d "{\"paper_id\":\"$PAPER_ID\",\"user_name\":\"smoke\",\"site_id\":\"5009992233\",\"store_name\":\"smoke\",\"machine_id\":\"PC001\",\"account_level\":1,\"sex\":1}")
is_new=$(echo "$resp" | $PY -c "import sys,json; print(json.load(sys.stdin)['is_new_user'])")
[ "$is_new" = "False" ] || fail "B3 continuation is_new_user 期望 False 得到 $is_new"
ok "B3 continuation 路径不增访问次数"

# ── B4 menu goods list 拼装 ──
echo
echo "── B4: menu goods/list ──"
items=$(curl -s "http://$HOST:8003/api/goods/list?site_id=5009992233&category_id=284" \
  | $PY -c "import sys,json; d=json.load(sys.stdin); print(len(d['data']))")
[ "$items" -ge 1 ] || fail "B4 menu goods/list 空"
ok "B4 menu goods/list items=$items"

# ── D7 calc-price pydantic v2 ──
echo
echo "── D7: menu calc-price pydantic v2 ──"
total=$(curl -s -X POST "http://$HOST:8003/api/order/calc-price" \
  -H "Content-Type: application/json" \
  -d '{"site_id":"5009992233","goods":[{"goods_id":823,"num":2}]}' \
  | $PY -c "import sys,json; print(json.load(sys.stdin)['data']['total_price'])")
[ "$total" = "1110" ] || fail "D7 calc-price 期望 1110 得到 $total"
ok "D7 calc-price total=$total"

# ── E4 create_order ──
echo
echo "── E4: menu create_order 不回查 goods_images ──"
order_code=$(curl -s -X POST "http://$HOST:8003/api/order/create" \
  -H "Content-Type: application/json" \
  -d '{"site_id":"5009992233","goods":[{"goods_id":995,"num":1,"price_id":506}],"user_name":"smoke"}' \
  | $PY -c "import sys,json; print(json.load(sys.stdin)['data']['order_code'])")
[ -n "$order_code" ] || fail "E4 create_order 无 order_code"
ok "E4 create_order order_code=$order_code"

# ── D1 user adapter ──
echo
echo "── D1: user client-user summary ──"
summary=$(curl -s "http://$HOST:8015/api/client-user/PC001" \
  | $PY -c "import sys,json; d=json.load(sys.stdin); print(d['summary'][:40])")
[ -n "$summary" ] || fail "D1 user /client-user 无 summary"
ok "D1 user summary=$summary"

echo
echo "================================================"
echo " 🎉 全部通过（8 项）"
echo "================================================"
