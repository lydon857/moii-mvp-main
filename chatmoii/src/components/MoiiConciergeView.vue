<script setup>
import { ref, reactive } from 'vue'
import { MOII_DATA } from '@/data/moiiData'

const { billing, services, currentSession } = MOII_DATA
const lowBalance = billing.balance < 300
const called = reactive({})

function callService(id) {
  called[id] = true
  setTimeout(() => { delete called[id] }, 2400)
}
</script>

<template>
  <div class="concierge-view">
    <!-- Balance -->
    <div class="balance-section">
      <div class="eyebrow">账户余额</div>
      <div class="balance-row">
        <span class="balance-amount" :class="{ low: lowBalance }">¥{{ billing.balance.toFixed(2) }}</span>
        <span v-if="lowBalance" class="pill accent">建议续费</span>
      </div>
      <div class="balance-sub">按 ¥{{ billing.rate }}/h · 预计还可游戏 {{ billing.hoursLeft }}h</div>

      <div class="recharge-btns">
        <button class="btn primary">
          <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">
            <rect x="9" y="3" width="6" height="12" rx="3" />
            <path d="M5 11a7 7 0 0014 0M12 18v3" />
          </svg>
          语音充值
        </button>
        <button class="btn ghost">扫码充值</button>
      </div>

      <div class="quick-amounts">
        <button v-for="v in [100, 300, 500, 1000]" :key="v" class="amount-btn">¥{{ v }}</button>
      </div>
    </div>

    <!-- VIP Perks -->
    <div class="perks-card">
      <div class="perks-header">
        <div class="eyebrow accent">OBSIDIAN · 专属权益</div>
        <span class="perks-count">4 项可用</span>
      </div>
      <div class="perks-grid">
        <div v-for="p in billing.vipPerks" :key="p" class="perk-item">
          <svg width="11" height="11" viewBox="0 0 24 24" fill="none" stroke="var(--moii-accent)" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">
            <path d="M5 12l5 5 9-11" />
          </svg>
          {{ p }}
        </div>
      </div>
    </div>

    <!-- Services -->
    <div class="services-section">
      <div v-for="group in services" :key="group.id" class="service-group">
        <div class="service-header">
          <div class="eyebrow">{{ group.cat }}</div>
          <span class="seat-hint">→ {{ currentSession.seat }}</span>
        </div>
        <div class="service-list">
          <div v-for="s in group.items" :key="s.id" class="service-card">
            <div class="service-info">
              <div class="service-name-row">
                <span class="service-name">{{ s.name }}</span>
                <span v-if="s.vip" class="pill accent">VIP 免费</span>
              </div>
              <div v-if="s.desc" class="service-desc">{{ s.desc }}</div>
              <div class="service-meta">{{ s.eta }} · {{ s.vip ? '含于会员' : '免费' }}</div>
            </div>
            <span v-if="called[s.id]" class="called-badge">
              <svg width="10" height="10" viewBox="0 0 24 24" fill="none" stroke="var(--moii-accent)" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">
                <path d="M5 12l5 5 9-11" />
              </svg>
              已呼叫
            </span>
            <button v-else class="cta-btn" @click="callService(s.id)">呼叫</button>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.concierge-view {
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

/* Balance */
.balance-section { padding: 14px 16px 10px; }

.balance-row {
  display: flex;
  align-items: baseline;
  gap: 8px;
  margin-top: 6px;
}

.balance-amount {
  font-family: var(--moii-font-mono);
  font-size: 28px;
  color: var(--moii-text0);
  letter-spacing: 0.02em;
}

.balance-amount.low { color: oklch(82% 0.17 75); }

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

.balance-sub {
  font-family: var(--moii-font-mono);
  font-size: 15px;
  color: var(--moii-text2);
  margin-top: 4px;
  letter-spacing: 0.06em;
}

.recharge-btns {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 6px;
  margin-top: 12px;
}

.btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  padding: 8px 14px;
  border-radius: 8px;
  font-family: var(--moii-font-ui);
  font-size: 15px;
  font-weight: 500;
  cursor: pointer;
  border: none;
}

.btn.primary {
  background: var(--moii-accent);
  color: #05070B;
}

.btn.ghost {
  background: rgba(255,255,255,0.03);
  color: var(--moii-text0);
  border: 1px solid var(--moii-line);
}

.quick-amounts {
  display: flex;
  gap: 6px;
  margin-top: 8px;
}

.amount-btn {
  flex: 1;
  background: transparent;
  border: 1px solid var(--moii-line);
  color: var(--moii-text0);
  font-family: var(--moii-font-mono);
  font-size: 15px;
  padding: 8px 0;
  border-radius: 6px;
  cursor: pointer;
  letter-spacing: 0.04em;
}

.amount-btn:hover {
  border-color: var(--moii-line-strong);
  background: var(--moii-bg2);
}

/* Perks */
.perks-card {
  margin: 4px 16px 10px;
  background: linear-gradient(135deg, color-mix(in oklch, var(--moii-accent) 10%, var(--moii-bg2)), var(--moii-bg2));
  border: 1px solid var(--moii-line);
  border-radius: 10px;
  overflow: hidden;
}

.perks-header {
  padding: 10px 12px;
  display: flex;
  justify-content: space-between;
  align-items: center;
  border-bottom: 1px solid var(--moii-line);
}

.perks-count {
  font-family: var(--moii-font-mono);
  font-size: 15px;
  color: var(--moii-accent);
  letter-spacing: 0.08em;
}

.perks-grid {
  padding: 10px;
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 6px;
}

.perk-item {
  font-size: 15px;
  color: var(--moii-text0);
  padding: 6px 8px;
  background: rgba(255,255,255,0.02);
  border: 1px solid var(--moii-line);
  border-radius: 5px;
  display: flex;
  align-items: center;
  gap: 6px;
}

/* Services */
.services-section { padding: 6px 16px 16px; }

.service-group { margin-bottom: 14px; }

.service-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 8px;
}

.seat-hint {
  font-family: var(--moii-font-mono);
  font-size: 15px;
  color: var(--moii-text2);
  letter-spacing: 0.1em;
}

.service-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.service-card {
  display: grid;
  grid-template-columns: 1fr auto;
  gap: 10px;
  align-items: center;
  padding: 10px 12px;
  background: var(--moii-bg2);
  border: 1px solid var(--moii-line);
  border-radius: 8px;
}

.service-name-row {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-bottom: 3px;
}

.service-name { font-size: 15px; color: var(--moii-text0); }
.service-desc { font-size: 15px; color: var(--moii-text1); margin-bottom: 3px; }

.service-meta {
  font-family: var(--moii-font-mono);
  font-size: 15px;
  color: var(--moii-text2);
  letter-spacing: 0.06em;
}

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

.called-badge {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 4px 10px;
  border-radius: 999px;
  font-family: var(--moii-font-mono);
  font-size: 15px;
  background: color-mix(in oklch, var(--moii-accent) 12%, transparent);
  color: var(--moii-accent);
  border: 1px solid color-mix(in oklch, var(--moii-accent) 30%, transparent);
}
</style>
