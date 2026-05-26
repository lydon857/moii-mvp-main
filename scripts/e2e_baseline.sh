#!/usr/bin/env bash
# [MOII-270] E2E demo runbook 基线脚本
#
# 跑全套 demo 关键路径并生成基线 JSON 落 docs/baselines/e2e-baseline-<date>.json
# 后续每次跑可对比，作为「监测面板基线对比」的源数据。
#
# 用法：
#   ./scripts/e2e_baseline.sh                # 跑本地 docker 实例 (localhost:8100)
#   ./scripts/e2e_baseline.sh https://...    # 指定 base URL
#
# 必需 env：
#   LANGGRAPH_API_TOKEN — chat-messages 认证 token
#   SITE_ID            — 部署 site_id（默认 5009992233）
#   PAPER_ID           — demo 用户 paper_id（默认 000000007）

set -e

BASE_URL="${1:-http://localhost:8100}"
TOKEN="${LANGGRAPH_API_TOKEN:?LANGGRAPH_API_TOKEN env required}"
SITE_ID="${SITE_ID:-5009992233}"
PAPER_ID="${PAPER_ID:-000000007}"
MACHINE_ID="${MACHINE_ID:-PC017}"
DATE=$(date +%Y%m%d-%H%M%S)
OUT="${OUT_DIR:-docs/baselines}/e2e-baseline-${DATE}.json"

mkdir -p "$(dirname "$OUT")"

# ── 调一次 chat-messages，返 JSON 含 trace 信息 ──
chat() {
  local query="$1"
  local conv="$2"
  local mode="${3:-blocking}"
  # [陈洪印 review P2#1] -f：HTTP 4xx/5xx 时 curl 非 0 退出，防异常响应进 extract 生成空基线
  curl -fsS -X POST "$BASE_URL/v1/chat-messages" \
    -H "Content-Type: application/json" \
    -H "Authorization: Bearer $TOKEN" \
    -d "$(python3 -c "
import json
print(json.dumps({
  'inputs': {'site_id': '$SITE_ID'},
  'query': '$query',
  'user': '${PAPER_ID}-${MACHINE_ID}',
  'response_mode': '$mode',
  'conversation_id': '$conv',
}, ensure_ascii=False))
")"
}

extract() {
  python3 -c "
import json, sys
d = json.loads(sys.stdin.read())
print(json.dumps({
  'answer_len': len(d.get('answer','') or ''),
  'intent': d.get('metadata',{}).get('intent') or d.get('metadata',{}).get('app_id','?'),
  'action_flow_message': d.get('metadata',{}).get('action_flow_message',''),
  'trace_id': d.get('metadata',{}).get('trace_id',''),
  'tool_calls': d.get('metadata',{}).get('tool_calls',[]),
}, ensure_ascii=False))
"
}

echo "[baseline] BASE_URL=$BASE_URL"
echo "[baseline] OUT=$OUT"
echo "{"  > "$OUT"
echo "  \"meta\": {\"date\": \"$DATE\", \"base_url\": \"$BASE_URL\", \"site_id\": \"$SITE_ID\"}," >> "$OUT"
echo "  \"scenarios\": {" >> "$OUT"

# S1 同问异答：1 个 query 跑 2 次（不同 user / 同 query）
echo "  → S1 同问异答..."
{
  echo "    \"s1_policy_a\": $(chat '推荐一个游戏' 's1-pol-a' | extract),"
  echo "    \"s1_policy_b\": $(chat '推荐一个游戏' 's1-pol-b' | extract),"
} >> "$OUT"

# S2 主动关怀：余额低提醒（依赖测试库 mock 数据）
echo "  → S2 主动关怀..."
echo "    \"s2_care\": $(chat '我余额还有多少' 's2-care-1' | extract)," >> "$OUT"

# S3 故障 → 关怀 — 连续两次"声音"应触发 device_adjust_sound
echo "  → S3 device_adjust (2 turns)..."
{
  echo "    \"s3_turn1\": $(chat '今天声音怎么这么大' 's3-care-2' | extract),"
  echo "    \"s3_turn2\": $(chat '声音还是好响' 's3-care-2' | extract),"
} >> "$OUT"

# S4 反向训练：用户主动「记住」
echo "  → S4 反向训练..."
{
  echo "    \"s4_remember\": $(chat '记住我喜欢辣' 's4-rt-1' | extract),"
  echo "    \"s4_compound\": $(chat '记住我喜欢甜，再推荐零食' 's4-rt-2' | extract)"
} >> "$OUT"

echo "  }" >> "$OUT"
echo "}" >> "$OUT"

# 校验输出 JSON 合法
python3 -m json.tool "$OUT" > /dev/null
echo "[baseline] ✅ $OUT"
echo "[baseline] sizes:"
python3 -c "
import json
d = json.load(open('$OUT'))
for k,v in d['scenarios'].items():
  print(f'  {k}: answer_len={v[\"answer_len\"]}, intent={v[\"intent\"]}, action_flow={bool(v[\"action_flow_message\"])}')
"
