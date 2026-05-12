<script setup>
import { ref } from 'vue'
import { MOII_DATA } from '@/data/moiiData'

const tab = ref('pulse')
const { currentSession, zones, happening } = MOII_DATA

const happeningIcons = {
  live: '🏆',
  squad: '🎮',
  pro: '✨',
}
</script>

<template>
  <div class="map-view">
    <!-- Header -->
    <div class="header">
      <div class="header-left">
        <div class="eyebrow">场内雷达 · LIVE</div>
        <div class="location">
          您在 <span class="accent mono">{{ currentSession.seat }}</span> · {{ currentSession.zone }}
        </div>
      </div>
      <span class="elapsed-pill">
        <span class="live-dot" />
        {{ currentSession.elapsed }}
      </span>
    </div>

    <!-- Tabs -->
    <div class="tabs">
      <button v-for="t in [{ k: 'pulse', l: '动态' }, { k: 'friends', l: '朋友' }, { k: 'nearby', l: '邻座' }, { k: 'swap', l: '换位' }]" :key="t.k" class="tab" :class="{ active: tab === t.k }" @click="tab = t.k">{{ t.l }}</button>
    </div>

    <div class="content">
      <!-- Pulse tab -->
      <template v-if="tab === 'pulse'">
        <div class="section">
          <div class="eyebrow">此刻正在发生</div>
          <div class="event-list">
            <div v-for="h in happening" :key="h.id" class="event-card">
              <div class="event-icon" :class="h.kind">{{ happeningIcons[h.kind] }}</div>
              <div class="event-info">
                <div class="event-title">{{ h.title }}</div>
                <div class="event-sub">{{ h.sub }}</div>
              </div>
              <button class="cta-btn">{{ h.cta }}</button>
            </div>
          </div>
        </div>

        <div class="section">
          <div class="section-header">
            <div class="eyebrow">各区客流</div>
            <span class="hint">取餐 / 起身路线参考</span>
          </div>
          <div class="zone-list">
            <div v-for="z in zones" :key="z.id" class="zone-row" :class="{ mine: z.name === currentSession.zone }">
              <div class="zone-id">{{ z.id }}</div>
              <div class="zone-detail">
                <div class="zone-name-row">
                  <span class="zone-name">{{ z.name }}</span>
                  <span v-if="z.name === currentSession.zone" class="pill accent">您在这里</span>
                </div>
                <div class="bar-bg">
                  <div class="bar-fill" :class="{ hot: z.density > 0.75 }" :style="{ width: (z.density * 100) + '%' }" />
                </div>
              </div>
              <div class="zone-pct" :class="{ hot: z.density > 0.75 }">{{ Math.round(z.density * 100) }}%</div>
            </div>
          </div>
        </div>
      </template>

      <!-- Other tabs placeholder -->
      <div v-if="tab !== 'pulse'" class="placeholder">
        <div class="placeholder-text">{{ tab === 'friends' ? '朋友列表' : tab === 'nearby' ? '附近可拼桌' : '换位建议' }}</div>
        <div class="placeholder-sub">功能开发中</div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.map-view {
  display: flex;
  flex-direction: column;
  height: 100%;
  overflow: hidden;
}

.eyebrow {
  font-family: var(--moii-font-mono);
  font-size: 15px;
  letter-spacing: 0.16em;
  text-transform: uppercase;
  color: var(--moii-text1);
}

.header {
  padding: 14px 16px 10px;
  border-bottom: 1px solid var(--moii-line);
  display: flex;
  justify-content: space-between;
  align-items: flex-end;
}

.location {
  font-size: 15px;
  color: var(--moii-text0);
  margin-top: 4px;
  font-weight: 500;
}

.accent { color: var(--moii-accent); }
.mono { font-family: var(--moii-font-mono); letter-spacing: 0.05em; }

.elapsed-pill {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 4px 10px;
  border-radius: 999px;
  font-family: var(--moii-font-mono);
  font-size: 15px;
  letter-spacing: 0.04em;
  color: var(--moii-danger);
  background: color-mix(in oklch, var(--moii-danger) 14%, transparent);
  border: 1px solid color-mix(in oklch, var(--moii-danger) 30%, transparent);
}

.live-dot {
  width: 5px;
  height: 5px;
  border-radius: 99px;
  background: var(--moii-danger);
  box-shadow: 0 0 6px var(--moii-danger);
}

.tabs {
  padding: 6px 10px 0;
  display: flex;
  gap: 2px;
  border-bottom: 1px solid var(--moii-line);
}

.tab {
  background: transparent;
  border: none;
  border-bottom: 2px solid transparent;
  color: var(--moii-text1);
  font-size: 15px;
  font-family: var(--moii-font-ui);
  padding: 8px 12px;
  margin-bottom: -1px;
  cursor: pointer;
}

.tab.active {
  border-bottom-color: var(--moii-accent);
  color: var(--moii-text0);
}

.content {
  flex: 1;
  overflow-y: auto;
  padding: 12px 16px 16px;
}

.section { margin-bottom: 14px; }

.section-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 8px;
}

.hint {
  font-family: var(--moii-font-mono);
  font-size: 15px;
  color: var(--moii-text2);
  letter-spacing: 0.08em;
}

/* Events */
.event-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin-top: 8px;
}

.event-card {
  display: grid;
  grid-template-columns: auto 1fr auto;
  gap: 10px;
  align-items: center;
  padding: 10px 12px;
  background: var(--moii-bg2);
  border: 1px solid var(--moii-line);
  border-radius: 8px;
}

.event-icon {
  width: 32px;
  height: 32px;
  border-radius: 6px;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 15px;
}

.event-icon.live { background: color-mix(in oklch, var(--moii-danger) 16%, transparent); }
.event-icon.squad { background: color-mix(in oklch, var(--moii-accent) 14%, transparent); }
.event-icon.pro { background: color-mix(in oklch, oklch(82% 0.17 75) 14%, transparent); }

.event-title { font-size: 15px; color: var(--moii-text0); margin-bottom: 3px; }
.event-sub { font-family: var(--moii-font-mono); font-size: 15px; color: var(--moii-text1); letter-spacing: 0.04em; }

.cta-btn {
  background: transparent;
  border: 1px solid color-mix(in oklch, var(--moii-accent) 40%, transparent);
  color: var(--moii-accent);
  font-family: var(--moii-font-ui);
  font-size: 15px;
  padding: 8px 14px;
  border-radius: 8px;
  cursor: pointer;
}

/* Zones */
.zone-list {
  display: flex;
  flex-direction: column;
  gap: 5px;
}

.zone-row {
  display: grid;
  grid-template-columns: 30px 1fr auto;
  align-items: center;
  gap: 10px;
  padding: 6px 10px;
  border-radius: 5px;
  border: 1px solid transparent;
}

.zone-row.mine {
  background: color-mix(in oklch, var(--moii-accent) 6%, transparent);
  border-color: color-mix(in oklch, var(--moii-accent) 20%, transparent);
}

.zone-id {
  font-family: var(--moii-font-mono);
  font-size: 15px;
  color: var(--moii-text2);
}

.zone-row.mine .zone-id { color: var(--moii-accent); }

.zone-name-row {
  display: flex;
  gap: 6px;
  align-items: center;
  margin-bottom: 3px;
}

.zone-name { font-size: 15px; color: var(--moii-text0); }

.pill.accent {
  display: inline-flex;
  padding: 2px 8px;
  border-radius: 999px;
  font-family: var(--moii-font-mono);
  font-size: 15px;
  background: color-mix(in oklch, var(--moii-accent) 12%, transparent);
  color: var(--moii-accent);
  border: 1px solid color-mix(in oklch, var(--moii-accent) 30%, transparent);
}

.bar-bg {
  height: 4px;
  background: rgba(255, 255, 255, 0.06);
  border-radius: 2px;
  overflow: hidden;
}

.bar-fill {
  height: 100%;
  background: var(--moii-accent);
  box-shadow: 0 0 8px var(--moii-accent);
  transition: width 0.5s cubic-bezier(.2,.8,.2,1);
  border-radius: 2px;
}

.bar-fill.hot {
  background: var(--moii-danger);
  box-shadow: 0 0 8px var(--moii-danger);
}

.zone-pct {
  font-family: var(--moii-font-mono);
  font-size: 15px;
  color: var(--moii-text1);
  letter-spacing: 0.08em;
  min-width: 34px;
  text-align: right;
}

.zone-pct.hot { color: var(--moii-danger); }

.placeholder {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  height: 200px;
  gap: 8px;
}

.placeholder-text { font-size: 15px; color: var(--moii-text1); }
.placeholder-sub { font-family: var(--moii-font-mono); font-size: 15px; color: var(--moii-text2); letter-spacing: 0.1em; }
</style>
