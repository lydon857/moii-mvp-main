#!/usr/bin/env bash
# 把 langgraph-server/docs 下 4 份店长权威 .md 推到 lightrag-bot8p。
# bot8p 实例端口避让 main 分支 lightrag(9621)，固定 9622。
# 用法:
#   ./import_docs.sh                         # 默认 http://localhost:9622，无鉴权
#   ./import_docs.sh http://host:port        # 自定义地址
#   ./import_docs.sh http://host:port APIKEY # 启用了 LIGHTRAG_API_KEY_BOT8P 时

set -euo pipefail

LIGHTRAG_URL="${1:-http://localhost:9622}"
LIGHTRAG_KEY="${2:-${LIGHTRAG_API_KEY_BOT8P:-${LIGHTRAG_API_KEY:-}}}"

DOCS_DIR="$(cd "$(dirname "$0")/../docs" && pwd)"
FILES=(
  "计费与会员规则.md"
  "团购核销规则.md"
  "故障排查.md"
  "用户端操作指南.md"
)

echo "→ LightRAG: ${LIGHTRAG_URL}"
echo "→ 源目录:   ${DOCS_DIR}"

# 健康检查（最多等 60s，给冷启动留 buffer）
health_check() {
  if [[ -n "${LIGHTRAG_KEY}" ]]; then
    curl -sSf -H "X-API-Key: ${LIGHTRAG_KEY}" "${LIGHTRAG_URL}/health" >/dev/null 2>&1
  else
    curl -sSf "${LIGHTRAG_URL}/health" >/dev/null 2>&1
  fi
}

for i in $(seq 1 12); do
  if health_check; then
    echo "✓ LightRAG 健康"
    break
  fi
  if [[ $i -eq 12 ]]; then
    echo "✗ LightRAG 健康检查 60s 超时，确认服务已启动: docker compose ps lightrag-bot8p"
    exit 1
  fi
  sleep 5
done

post_text() {
  local body="$1"
  if [[ -n "${LIGHTRAG_KEY}" ]]; then
    curl -sS -X POST "${LIGHTRAG_URL}/documents/text" \
      -H "Content-Type: application/json" \
      -H "X-API-Key: ${LIGHTRAG_KEY}" \
      -d "${body}"
  else
    curl -sS -X POST "${LIGHTRAG_URL}/documents/text" \
      -H "Content-Type: application/json" \
      -d "${body}"
  fi
}

for f in "${FILES[@]}"; do
  src="${DOCS_DIR}/${f}"
  if [[ ! -f "${src}" ]]; then
    echo "⚠ 跳过：${src} 不存在"
    continue
  fi

  echo "↑ 推送 ${f}"
  # LightRAG 1.4+ /documents/text 用 file_source 把文件名落到每个 chunk 的 file_path，
  # 让 /query (only_need_context=true) 的 Document Chunks 段返回真实来源文件名。
  body=$(jq -Rs --arg src "${f}" '{text: ., file_source: $src}' < "${src}")
  resp=$(post_text "${body}")
  echo "  ← ${resp}"
done

echo
echo "✓ 已推送，可查看处理状态: curl ${LIGHTRAG_URL}/documents"
echo "  全部进入 processed 后即可用 bot8p 验证 knowledge skill"
