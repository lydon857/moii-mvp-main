<script setup>
import { ref } from 'vue'
import { MOII_DATA } from '@/data/moiiData'

const tab = ref('me')
const { user, currentSession, teammates, tournaments, coaches } = MOII_DATA

const menuItems = [
  { icon: '🎁', l: '我的优惠券', v: '3 张可用' },
  { icon: '🕐', l: '历史账单', v: '12 笔' },
  { icon: '🔔', l: '通知偏好', v: '语音 + 文字' },
]
</script>

<template>
  <div class="profile-view">
    <!-- Header with gradient -->
    <div class="profile-header">
      <div class="header-glow" />
      <div class="user-row">
        <div class="user-avatar">{{ user.avatar }}</div>
        <div class="user-info">
          <div class="user-name-row">
            <span class="user-name">{{ user.name }}</span>
            <span class="pill accent">{{ user.vip }}</span>
          </div>
          <div class="user-sub">{{ user.title }} · {{ user.rank }}</div>
        </div>
      </div>

      <!-- Account info -->
      <div class="account-label">
        <span class="eyebrow">账户 · 来自 8+</span>
        <span class="account-note">· MOII 只读取，不持有您的钱包</span>
      </div>

      <div class="stat-grid">
        <div v-for="s in [{ l: '余额', v: '¥' + user.balance.toFixed(2), cta: '充值' }, { l: '积分', v: user.points.toLocaleString(), cta: '兑换' }, { l: '本月时长', v: user.hoursThisMonth + 'h' }]" :key="s.l" class="stat-card">
          <div class="stat-label">{{ s.l }}</div>
          <div class="stat-val">{{ s.v }}</div>
          <div v-if="s.cta" class="stat-cta">{{ s.cta }} →</div>
        </div>
      </div>

      <!-- Current session -->
      <div class="session-card">
        <div class="session-header">
          <div class="eyebrow accent">正在进行 · {{ currentSession.seat }}</div>
          <span class="elapsed-pill">
            <span class="live-dot" />
            {{ currentSession.elapsed }}
          </span>
        </div>
        <div class="session-body">
          {{ currentSession.game }} · {{ currentSession.zone }}<br />
          {{ currentSession.rig }}
        </div>
      </div>
    </div>

    <!-- Tabs -->
    <div class="tabs">
      <button v-for="t in [{ k: 'me', l: '我的' }, { k: 'squad', l: '找队友' }, { k: 'events', l: '赛事' }, { k: 'coach', l: '陪练' }]" :key="t.k" class="tab" :class="{ active: tab === t.k }" @click="tab = t.k">{{ t.l }}</button>
    </div>

    <!-- Me tab -->
    <div class="tab-content">
      <template v-if="tab === 'me'">
        <!-- Memory entry -->
        <div class="memory-entry">
          <div class="memory-icon">◉</div>
          <div class="memory-info">
            <div class="memory-title">管家备忘录</div>
            <div class="memory-sub">14 条长期记忆 · AI 管家关于您的理解</div>
          </div>
          <span class="arrow">→</span>
        </div>

        <!-- Menu items -->
        <div v-for="r in menuItems" :key="r.l" class="menu-row">
          <div class="menu-icon">{{ r.icon }}</div>
          <div class="menu-label">{{ r.l }}</div>
          <div class="menu-val">{{ r.v }}</div>
          <span class="arrow">→</span>
        </div>
      </template>

      <!-- 找队友 Tab -->
      <template v-if="tab === 'squad'">
        <div class="eyebrow">店内正在找队友</div>
        <div v-for="p in teammates" :key="p.id" class="teammate-card">
          <div class="teammate-avatar">{{ p.avatar }}</div>
          <div class="teammate-info">
            <div class="teammate-name-row">
              <span class="teammate-name">{{ p.name }}</span>
              <span class="pill mute">{{ p.rank }}</span>
            </div>
            <div class="teammate-detail">{{ p.game }} · {{ p.seat }} · "{{ p.note }}"</div>
          </div>
          <button class="primary-btn">邀请</button>
        </div>
      </template>

      <!-- 赛事 Tab -->
      <template v-if="tab === 'events'">
        <div v-for="t in tournaments" :key="t.id" class="tournament-card">
          <div class="tournament-top">
            <div class="tournament-info">
              <div class="tournament-name">{{ t.name }}</div>
              <div class="tournament-meta">{{ t.date }} · 奖池 {{ t.prize }}</div>
            </div>
            <span class="pill" :class="t.status === '报名中' ? 'accent' : 'mute'">{{ t.status }}</span>
          </div>
          <div class="tournament-bottom">
            <div class="tournament-bar-wrap">
              <div class="bar-bg">
                <div class="bar-fill" :style="{ width: (t.slots !== '—' ? (parseInt(t.slots) / parseInt(t.slots.split('/')[1])) * 100 : 0) + '%' }" />
              </div>
              <div class="tournament-slots">席位 {{ t.slots }}</div>
            </div>
            <button class="primary-btn" :class="{ disabled: t.status !== '报名中' }" :disabled="t.status !== '报名中'">
              {{ t.status === '报名中' ? '报名' : '待开放' }}
            </button>
          </div>
        </div>
      </template>

      <!-- 陪练 Tab -->
      <template v-if="tab === 'coach'">
        <div v-for="c in coaches" :key="c.id" class="coach-card">
          <div class="coach-left">
            <div class="coach-name-row">
              <span class="coach-name">{{ c.name }}</span>
              <span class="pill accent">★ {{ c.rating }}</span>
            </div>
            <div class="coach-tag">{{ c.tag }}</div>
            <div class="coach-avail">最近档期 · {{ c.avail }}</div>
          </div>
          <div class="coach-right">
            <div class="coach-price">¥{{ c.price }}</div>
            <div class="coach-unit">/ 小时</div>
            <button class="primary-btn">预约</button>
          </div>
        </div>
      </template>
    </div>
  </div>
</template>

<style scoped>
.profile-view {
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

.profile-header {
  padding: 14px 16px 0;
  position: relative;
}

.header-glow {
  position: absolute;
  top: 0;
  left: 0;
  right: 0;
  height: 80px;
  background: linear-gradient(180deg, color-mix(in oklch, var(--moii-accent) 10%, transparent), transparent);
  pointer-events: none;
}

.user-row {
  display: flex;
  gap: 12px;
  align-items: center;
  position: relative;
}

.user-avatar {
  width: 48px;
  height: 48px;
  background: linear-gradient(135deg, var(--moii-accent), color-mix(in oklch, var(--moii-accent) 40%, #05070B));
  border: 1px solid color-mix(in oklch, var(--moii-accent) 50%, transparent);
  border-radius: 10px;
  display: flex;
  align-items: center;
  justify-content: center;
  font-family: var(--moii-font-mono);
  font-size: 16px;
  color: #05070B;
  font-weight: 600;
}

.user-name-row {
  display: flex;
  align-items: center;
  gap: 6px;
}

.user-name { font-size: 15px; color: var(--moii-text0); }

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

.user-sub {
  font-family: var(--moii-font-mono);
  font-size: 15px;
  color: var(--moii-text1);
  margin-top: 3px;
  letter-spacing: 0.06em;
}

.account-label {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-top: 14px;
  margin-bottom: 6px;
}

.account-note {
  font-family: var(--moii-font-mono);
  font-size: 15px;
  color: var(--moii-text2);
  letter-spacing: 0.06em;
}

.stat-grid {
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

.stat-val {
  font-family: var(--moii-font-mono);
  font-size: 15px;
  color: var(--moii-text0);
  margin-top: 3px;
}

.stat-cta {
  font-family: var(--moii-font-mono);
  font-size: 15px;
  color: var(--moii-accent);
  margin-top: 4px;
  cursor: pointer;
}

/* Current session */
.session-card {
  margin-top: 12px;
  background: var(--moii-bg2);
  border: 1px solid var(--moii-line);
  border-radius: 10px;
  overflow: hidden;
}

.session-header {
  padding: 10px 12px;
  display: flex;
  justify-content: space-between;
  align-items: center;
  border-bottom: 1px solid var(--moii-line);
}

.elapsed-pill {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 4px 10px;
  border-radius: 999px;
  font-family: var(--moii-font-mono);
  font-size: 15px;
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

.session-body {
  padding: 10px 12px;
  font-size: 15px;
  color: var(--moii-text1);
  line-height: 1.6;
  font-family: var(--moii-font-mono);
  letter-spacing: 0.02em;
}

/* Tabs */
.tabs {
  padding: 14px 16px 6px;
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
  padding: 6px 10px;
  margin-bottom: -1px;
  cursor: pointer;
}

.tab.active {
  border-bottom-color: var(--moii-accent);
  color: var(--moii-text0);
}

.tab-content {
  padding: 12px 16px 16px;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

/* Memory entry */
.memory-entry {
  padding: 12px 14px;
  background: linear-gradient(135deg, color-mix(in oklch, var(--moii-accent) 14%, transparent), transparent);
  border: 1px solid color-mix(in oklch, var(--moii-accent) 35%, transparent);
  border-radius: 10px;
  cursor: pointer;
  display: grid;
  grid-template-columns: auto 1fr auto;
  gap: 12px;
  align-items: center;
}

.memory-icon {
  width: 32px;
  height: 32px;
  border-radius: 8px;
  background: color-mix(in oklch, var(--moii-accent) 20%, #05070B);
  border: 1px solid color-mix(in oklch, var(--moii-accent) 50%, transparent);
  display: flex;
  align-items: center;
  justify-content: center;
  color: var(--moii-accent);
  font-size: 15px;
}

.memory-title { font-size: 15px; color: var(--moii-text0); margin-bottom: 2px; }

.memory-sub {
  font-family: var(--moii-font-mono);
  font-size: 15px;
  color: var(--moii-text1);
  letter-spacing: 0.02em;
}

.arrow { color: var(--moii-accent); font-size: 15px; }

/* Menu rows */
.menu-row {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 12px 14px;
  background: var(--moii-bg2);
  border: 1px solid var(--moii-line);
  border-radius: 8px;
  cursor: pointer;
}

.menu-icon {
  width: 28px;
  height: 28px;
  background: var(--moii-bg3);
  border-radius: 6px;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 15px;
}

.menu-label { flex: 1; font-size: 15px; color: var(--moii-text0); }
.menu-val { font-family: var(--moii-font-mono); font-size: 15px; color: var(--moii-text1); }

/* ── 找队友 Tab ── */
.teammate-card {
  padding: 12px;
  background: var(--moii-bg2);
  border: 1px solid var(--moii-line);
  border-radius: 10px;
  display: grid;
  grid-template-columns: auto 1fr auto;
  gap: 10px;
  align-items: center;
}

.teammate-avatar {
  width: 40px;
  height: 40px;
  border-radius: 10px;
  background: linear-gradient(135deg, color-mix(in oklch, var(--moii-accent) 40%, #05070B), #05070B);
  border: 1px solid color-mix(in oklch, var(--moii-accent) 25%, transparent);
  display: flex;
  align-items: center;
  justify-content: center;
  font-family: var(--moii-font-mono);
  font-size: 15px;
  color: var(--moii-accent);
}

.teammate-name-row {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-bottom: 3px;
}

.teammate-name { font-size: 15px; color: var(--moii-text0); }

.teammate-detail {
  font-family: var(--moii-font-mono);
  font-size: 15px;
  color: var(--moii-text1);
  margin-top: 3px;
  letter-spacing: 0.04em;
}

/* ── 赛事 Tab ── */
.tournament-card {
  padding: 12px;
  background: var(--moii-bg2);
  border: 1px solid var(--moii-line);
  border-radius: 10px;
}

.tournament-top {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
}

.tournament-name { font-size: 15px; color: var(--moii-text0); margin-bottom: 4px; }

.tournament-meta {
  font-family: var(--moii-font-mono);
  font-size: 15px;
  color: var(--moii-text1);
  letter-spacing: 0.04em;
}

.tournament-bottom {
  margin-top: 10px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}

.tournament-bar-wrap { flex: 1; }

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

.tournament-slots {
  font-family: var(--moii-font-mono);
  font-size: 15px;
  color: var(--moii-text2);
  margin-top: 4px;
  letter-spacing: 0.06em;
}

/* ── 陪练 Tab ── */
.coach-card {
  padding: 12px;
  background: var(--moii-bg2);
  border: 1px solid var(--moii-line);
  border-radius: 10px;
  display: grid;
  grid-template-columns: 1fr auto;
  gap: 10px;
}

.coach-name-row {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-bottom: 4px;
}

.coach-name { font-size: 15px; color: var(--moii-text0); }

.coach-tag {
  font-family: var(--moii-font-mono);
  font-size: 15px;
  color: var(--moii-text1);
  letter-spacing: 0.04em;
}

.coach-avail {
  font-family: var(--moii-font-mono);
  font-size: 15px;
  color: var(--moii-text2);
  margin-top: 6px;
  letter-spacing: 0.06em;
}

.coach-right {
  text-align: right;
  display: flex;
  flex-direction: column;
  align-items: flex-end;
  justify-content: space-between;
}

.coach-price {
  font-family: var(--moii-font-mono);
  font-size: 16px;
  color: var(--moii-accent);
}

.coach-unit {
  font-family: var(--moii-font-mono);
  font-size: 15px;
  color: var(--moii-text2);
  letter-spacing: 0.1em;
}

/* ── Shared: primary button ── */
.primary-btn {
  background: var(--moii-accent);
  color: #05070B;
  border: none;
  border-radius: 8px;
  font-family: var(--moii-font-ui);
  font-size: 15px;
  font-weight: 500;
  padding: 8px 14px;
  cursor: pointer;
  letter-spacing: 0.02em;
  white-space: nowrap;
}

.primary-btn:hover {
  filter: brightness(1.08);
  transform: translateY(-1px);
}

.primary-btn.disabled {
  background: var(--moii-bg3);
  color: var(--moii-text2);
  cursor: not-allowed;
}

/* ── Shared: pill variants ── */
.pill.mute {
  display: inline-flex;
  padding: 2px 8px;
  border-radius: 999px;
  font-family: var(--moii-font-mono);
  font-size: 15px;
  background: transparent;
  color: var(--moii-text2);
  border: 1px solid var(--moii-line);
  letter-spacing: 0.04em;
  white-space: nowrap;
}
</style>
