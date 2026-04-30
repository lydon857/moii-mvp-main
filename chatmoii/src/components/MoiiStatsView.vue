<script setup>
import { ref } from 'vue'
import { MOII_DATA } from '@/data/moiiData'

const tab = ref('matches')
const sparkData = [0.52, 0.48, 0.55, 0.61, 0.58, 0.63, 0.6, 0.65, 0.62, 0.67, 0.69, 0.67]

const overviewStats = [
  { l: '爆头率', v: '41%', d: '+6' },
  { l: '首杀率', v: '28%', d: '—' },
  { l: 'ADR', v: '178', d: '+12' },
]

// Generate sparkline SVG points
function sparkPoints(data, w = 100, h = 50) {
  const max = Math.max(...data)
  const min = Math.min(...data)
  const range = max - min || 1
  return data.map((v, i) => `${(i / (data.length - 1)) * w},${h - ((v - min) / range) * (h - 6) - 3}`).join(' ')
}
const pts = sparkPoints(sparkData)
</script>

<template>
  <div class="stats-view">
    <!-- Overview -->
    <div class="overview">
      <div class="eyebrow">战绩 · 2026 四月</div>
      <div class="overview-row">
        <div class="big-stat">67<span class="pct">%</span></div>
        <div class="delta">↑ 6.2% vs 三月</div>
      </div>
      <div class="sub-label">跨游戏综合胜率</div>
    </div>

    <!-- Sparkline -->
    <div class="sparkline-wrap">
      <svg width="100%" height="50" viewBox="0 0 100 50" preserveAspectRatio="none">
        <polyline :points="pts + ' 100,50 0,50'" fill="var(--moii-accent)" opacity="0.08" />
        <polyline :points="pts" fill="none" stroke="var(--moii-accent)" stroke-width="1.2" stroke-linejoin="round" stroke-linecap="round" />
      </svg>
    </div>

    <!-- Stat cards -->
    <div class="stat-cards">
      <div v-for="s in overviewStats" :key="s.l" class="stat-card">
        <div class="stat-label">{{ s.l }}</div>
        <div class="stat-row">
          <span class="stat-val">{{ s.v }}</span>
          <span class="stat-delta" :class="{ up: s.d.startsWith('+') }">{{ s.d }}</span>
        </div>
      </div>
    </div>

    <!-- Tabs -->
    <div class="tabs">
      <button v-for="t in [{ k: 'matches', l: '最近对局' }, { k: 'sources', l: '数据来源' }, { k: 'replay', l: 'AI 复盘' }]" :key="t.k" class="tab" :class="{ active: tab === t.k }" @click="tab = t.k">{{ t.l }}</button>
    </div>

    <!-- Matches -->
    <div v-if="tab === 'matches'" class="match-list">
      <div class="source-legend">
        <span>数据来源：</span>
        <span v-for="(s, k) in MOII_DATA.sources" :key="k" class="source-badge" :class="k">{{ s.icon }} {{ s.label }}</span>
      </div>
      <div v-for="m in MOII_DATA.matches" :key="m.id" class="match-card">
        <div class="match-bar" :class="{ win: m.result === '胜' }" />
        <div class="match-info">
          <div class="match-top">
            <span class="match-game">{{ m.game }}</span>
            <span class="match-map">{{ m.map }}</span>
            <span v-if="m.mvp" class="pill accent">MVP</span>
            <span class="source-badge" :class="m.source">{{ MOII_DATA.sources[m.source]?.icon }} {{ MOII_DATA.sources[m.source]?.label }}</span>
          </div>
          <div class="match-detail">{{ m.score !== '—' ? m.score + ' · ' : '' }}KDA {{ m.kda }} · {{ m.time }}</div>
        </div>
        <button class="action-btn">{{ m.source === 'cv' ? '看截图' : '回放' }}</button>
      </div>
    </div>

    <!-- AI Replay -->
    <div v-if="tab === 'replay'" class="replay-section">
      <div class="replay-card">
        <div class="replay-header">
          <div class="eyebrow accent">AI 管家观察</div>
          <span class="mono-small">近 10 局</span>
        </div>
        <div class="replay-body">
          <div class="replay-item">
            <div class="replay-tag accent">优势</div>
            近场 1v1 交战胜率 <span class="mono">72%</span>，您在狭窄空间的枪线意识突出。
          </div>
          <div class="replay-item">
            <div class="replay-tag amber">机会点</div>
            下包后独自换家 <span class="mono">5</span> 次，建议与队友同步 retake 节奏。
          </div>
          <div class="replay-item">
            <div class="replay-tag">建议</div>
            预约本周 Sanction 教练 1 小时，针对 Haven B 点 retake 专项。
          </div>
        </div>
      </div>
    </div>

    <!-- Sources -->
    <div v-if="tab === 'sources'" class="sources-section">
      <div class="sources-note">
        <div class="eyebrow accent">MOII 场馆级采集</div>
        <div class="sources-desc">您的机位已部署 AI 观察代理。对局结束后自动识别结算页、本地日志与 demo 文件，<span class="accent-text">不录屏、不读内存、不上传画面</span>。</div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.stats-view {
  display: flex;
  flex-direction: column;
  height: 100%;
  overflow-y: auto;
  scrollbar-width: thin;
}

.eyebrow {
  font-family: var(--moii-font-mono);
  font-size: 15px;
  letter-spacing: 0.16em;
  text-transform: uppercase;
  color: var(--moii-text1);
}

.eyebrow.accent { color: var(--moii-accent); }

.overview {
  padding: 14px 16px 0;
}

.overview-row {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  margin-top: 6px;
}

.big-stat {
  font-family: var(--moii-font-mono);
  font-size: 30px;
  color: var(--moii-text0);
  letter-spacing: 0.02em;
}

.pct {
  color: var(--moii-text2);
  font-size: 16px;
}

.delta {
  font-family: var(--moii-font-mono);
  font-size: 15px;
  color: var(--moii-accent);
}

.sub-label {
  font-size: 15px;
  color: var(--moii-text1);
  margin-top: 2px;
}

.sparkline-wrap {
  padding: 10px 16px 0;
}

.stat-cards {
  padding: 12px 16px 0;
  display: grid;
  grid-template-columns: 1fr 1fr 1fr;
  gap: 8px;
}

.stat-card {
  padding: 10px 12px;
  background: var(--moii-bg2);
  border: 1px solid var(--moii-line);
  border-radius: 8px;
}

.stat-label {
  font-family: var(--moii-font-mono);
  font-size: 15px;
  color: var(--moii-text2);
  letter-spacing: 0.1em;
}

.stat-row {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  margin-top: 4px;
}

.stat-val {
  font-family: var(--moii-font-mono);
  font-size: 18px;
  color: var(--moii-text0);
}

.stat-delta {
  font-family: var(--moii-font-mono);
  font-size: 15px;
  color: var(--moii-text2);
}

.stat-delta.up {
  color: var(--moii-accent);
}

/* Tabs */
.tabs {
  padding: 14px 16px 6px;
  display: flex;
  gap: 4px;
  border-bottom: 1px solid var(--moii-line);
  margin-top: 4px;
}

.tab {
  background: transparent;
  border: none;
  border-bottom: 2px solid transparent;
  color: var(--moii-text1);
  font-size: 15px;
  font-family: var(--moii-font-ui);
  padding: 6px 10px;
  margin-bottom: -1px;
  cursor: pointer;
}

.tab.active {
  border-bottom-color: var(--moii-accent);
  color: var(--moii-text0);
}

/* Source legend & badge */
.source-legend {
  display: flex;
  gap: 6px;
  flex-wrap: wrap;
  padding: 6px 0 2px;
  font-size: 15px;
  color: var(--moii-text2);
  align-items: center;
}

.source-badge {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  padding: 1px 5px;
  border-radius: 3px;
  font-family: var(--moii-font-mono);
  font-size: 15px;
  letter-spacing: 0.08em;
  line-height: 1;
  white-space: nowrap;
}

.source-badge.api, .source-badge.mobile { color: var(--moii-accent); border: 1px solid var(--moii-accent); }
.source-badge.cv { color: oklch(82% 0.17 75); border: 1px solid oklch(82% 0.17 75); }
.source-badge.voice { color: var(--moii-text2); border: 1px solid var(--moii-line); opacity: 0.7; }

/* Match list */
.match-list {
  padding: 10px 16px 16px;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.match-card {
  background: var(--moii-bg2);
  border: 1px solid var(--moii-line);
  border-radius: 8px;
  padding: 10px 12px;
  display: grid;
  grid-template-columns: 4px 1fr auto;
  gap: 10px;
  align-items: center;
}

.match-bar {
  width: 3px;
  height: 42px;
  border-radius: 2px;
  background: var(--moii-text3);
}

.match-bar.win {
  background: var(--moii-accent);
  box-shadow: 0 0 6px var(--moii-accent);
}

.match-top {
  display: flex;
  gap: 6px;
  align-items: center;
  margin-bottom: 3px;
  flex-wrap: wrap;
}

.match-game { font-size: 15px; color: var(--moii-text0); }
.match-map { font-family: var(--moii-font-mono); font-size: 15px; color: var(--moii-text2); letter-spacing: 0.06em; }

.pill {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 2px 8px;
  border-radius: 999px;
  font-family: var(--moii-font-mono);
  font-size: 15px;
  letter-spacing: 0.04em;
  white-space: nowrap;
}

.pill.accent {
  background: color-mix(in oklch, var(--moii-accent) 12%, transparent);
  color: var(--moii-accent);
  border: 1px solid color-mix(in oklch, var(--moii-accent) 30%, transparent);
}

.match-detail {
  font-family: var(--moii-font-mono);
  font-size: 15px;
  color: var(--moii-text1);
  letter-spacing: 0.04em;
}

.action-btn {
  background: transparent;
  border: 1px solid color-mix(in oklch, var(--moii-accent) 40%, transparent);
  color: var(--moii-accent);
  font-family: var(--moii-font-ui);
  font-size: 15px;
  padding: 8px 14px;
  border-radius: 8px;
  cursor: pointer;
}

.action-btn:hover {
  filter: brightness(1.08);
  transform: translateY(-1px);
}

/* Replay */
.replay-section { padding: 10px 16px 16px; }

.replay-card {
  background: var(--moii-bg2);
  border: 1px solid var(--moii-line);
  border-radius: 10px;
  overflow: hidden;
}

.replay-header {
  padding: 10px 12px;
  border-bottom: 1px solid var(--moii-line);
  display: flex;
  justify-content: space-between;
}

.mono-small {
  font-family: var(--moii-font-mono);
  font-size: 15px;
  color: var(--moii-text2);
  letter-spacing: 0.1em;
}

.replay-body {
  padding: 12px;
  font-size: 15px;
  color: var(--moii-text0);
  line-height: 1.7;
}

.replay-item { margin-bottom: 10px; }

.replay-tag {
  font-family: var(--moii-font-mono);
  font-size: 15px;
  color: var(--moii-text1);
  margin-bottom: 4px;
  letter-spacing: 0.08em;
}

.replay-tag.accent { color: var(--moii-accent); }
.replay-tag.amber { color: oklch(82% 0.17 75); }
.mono { font-family: var(--moii-font-mono); }

/* Sources */
.sources-section { padding: 10px 16px 16px; }

.sources-note {
  padding: 10px 12px;
  background: linear-gradient(135deg, color-mix(in oklch, var(--moii-accent) 10%, transparent), transparent);
  border: 1px solid color-mix(in oklch, var(--moii-accent) 35%, transparent);
  border-radius: 10px;
}

.sources-desc {
  font-size: 15px;
  color: var(--moii-text0);
  margin-top: 4px;
  line-height: 1.6;
}

.accent-text { color: var(--moii-accent); }
</style>
