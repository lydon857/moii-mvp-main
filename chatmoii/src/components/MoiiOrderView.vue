<script setup>
import { ref, reactive, computed } from 'vue'
import { MOII_DATA } from '@/data/moiiData'

const { menu, currentSession } = MOII_DATA
const activeCat = ref(0)
const cart = reactive({ m2: 1, m9: 1 })

function add(id) { cart[id] = (cart[id] || 0) + 1 }
function sub(id) {
  const n = (cart[id] || 0) - 1
  if (n <= 0) delete cart[id]
  else cart[id] = n
}

const total = computed(() => menu.flatMap(c => c.items).reduce((sum, i) => sum + (cart[i.id] || 0) * i.price, 0))
const count = computed(() => Object.values(cart).reduce((a, b) => a + b, 0))
</script>

<template>
  <div class="order-view">
    <!-- Header -->
    <div class="header">
      <div class="header-left">
        <div class="eyebrow">送达机位</div>
        <div class="seat">{{ currentSession.seat }}</div>
      </div>
      <span class="eta-pill">预计 6 分钟</span>
    </div>

    <!-- 8+ notice -->
    <div class="powered-notice">
      <span class="powered-label">POWERED BY</span>
      <span class="powered-tag">8+ 点单系统</span>
      <span class="powered-desc">MOII 只负责替你下单 · 支付与订单管理在 8+</span>
    </div>

    <!-- Menu body -->
    <div class="menu-body">
      <!-- Category rail -->
      <div class="cat-rail">
        <button v-for="(c, i) in menu" :key="c.cat" class="cat-btn" :class="{ active: activeCat === i }" @click="activeCat = i">{{ c.cat }}</button>
      </div>

      <!-- Items -->
      <div class="item-list">
        <div v-for="item in menu[activeCat].items" :key="item.id" class="item-card">
          <div class="item-info">
            <div class="item-name-row">
              <span class="item-name">{{ item.name }}</span>
              <span v-if="item.tag" class="pill accent">{{ item.tag }}</span>
            </div>
            <div class="item-price">¥{{ item.price }}</div>
          </div>
          <template v-if="!cart[item.id]">
            <button class="add-btn" @click="add(item.id)">+</button>
          </template>
          <div v-else class="qty-ctrl">
            <button class="qty-btn minus" @click="sub(item.id)">−</button>
            <span class="qty-num">{{ cart[item.id] }}</span>
            <button class="qty-btn plus" @click="add(item.id)">+</button>
          </div>
        </div>
      </div>
    </div>

    <!-- Checkout -->
    <div v-if="count > 0" class="checkout-bar">
      <div class="checkout-info">
        <div class="checkout-count">{{ count }} ITEMS</div>
        <div class="checkout-total">¥{{ total.toFixed(2) }}</div>
      </div>
      <button class="checkout-btn">给 8+ 下单 · 送 {{ currentSession.seat }}</button>
    </div>
  </div>
</template>

<style scoped>
.order-view {
  display: flex;
  flex-direction: column;
  height: 100%;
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

.seat {
  font-family: var(--moii-font-mono);
  font-size: 16px;
  color: var(--moii-accent);
  margin-top: 3px;
  letter-spacing: 0.05em;
}

.eta-pill {
  display: inline-flex;
  padding: 4px 10px;
  border-radius: 999px;
  font-family: var(--moii-font-mono);
  font-size: 15px;
  color: var(--moii-text1);
  border: 1px solid var(--moii-line);
}

.powered-notice {
  margin: 10px 16px 0;
  padding: 6px 10px;
  display: flex;
  align-items: center;
  gap: 6px;
  background: rgba(255,255,255,0.02);
  border: 1px dashed var(--moii-line);
  border-radius: 6px;
}

.powered-label {
  font-family: var(--moii-font-mono);
  font-size: 15px;
  color: var(--moii-text2);
  letter-spacing: 0.1em;
}

.powered-tag {
  font-family: var(--moii-font-mono);
  font-size: 15px;
  color: var(--moii-text1);
  letter-spacing: 0.08em;
  padding: 1px 6px;
  background: rgba(255,255,255,0.04);
  border-radius: 3px;
}

.powered-desc {
  font-size: 15px;
  color: var(--moii-text2);
  margin-left: auto;
}

/* Menu body */
.menu-body {
  flex: 1;
  display: flex;
  overflow: hidden;
}

.cat-rail {
  width: 72px;
  border-right: 1px solid var(--moii-line);
  padding: 10px 0;
  display: flex;
  flex-direction: column;
}

.cat-btn {
  background: transparent;
  border: none;
  border-left: 2px solid transparent;
  color: var(--moii-text1);
  font-size: 15px;
  font-family: var(--moii-font-ui);
  padding: 12px 0;
  cursor: pointer;
  text-align: center;
}

.cat-btn.active {
  background: var(--moii-bg2);
  border-left-color: var(--moii-accent);
  color: var(--moii-text0);
}

.item-list {
  flex: 1;
  overflow-y: auto;
  padding: 12px;
  display: flex;
  flex-direction: column;
  gap: 8px;
  scrollbar-width: thin;
}

.item-card {
  display: grid;
  grid-template-columns: 1fr auto;
  gap: 10px;
  align-items: center;
  padding: 10px 12px;
  background: var(--moii-bg2);
  border: 1px solid var(--moii-line);
  border-radius: 8px;
}

.item-name-row {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-bottom: 4px;
}

.item-name { font-size: 15px; color: var(--moii-text0); }
.item-price { font-family: var(--moii-font-mono); font-size: 15px; color: var(--moii-text1); }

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

.add-btn {
  width: 28px;
  height: 28px;
  background: var(--moii-accent);
  border: none;
  border-radius: 6px;
  cursor: pointer;
  color: #05070B;
  font-size: 16px;
  display: flex;
  align-items: center;
  justify-content: center;
}

.qty-ctrl {
  display: flex;
  align-items: center;
  gap: 8px;
}

.qty-btn {
  width: 24px;
  height: 24px;
  border-radius: 4px;
  cursor: pointer;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 15px;
}

.qty-btn.minus {
  background: var(--moii-bg3);
  border: 1px solid var(--moii-line);
  color: var(--moii-text0);
}

.qty-btn.plus {
  background: var(--moii-accent);
  border: none;
  color: #05070B;
}

.qty-num {
  font-family: var(--moii-font-mono);
  font-size: 15px;
  color: var(--moii-text0);
  min-width: 14px;
  text-align: center;
}

/* Checkout */
.checkout-bar {
  border-top: 1px solid var(--moii-line);
  padding: 10px 14px;
  display: flex;
  align-items: center;
  gap: 10px;
  background: var(--moii-bg1);
}

.checkout-info { flex: 1; }

.checkout-count {
  font-family: var(--moii-font-mono);
  font-size: 15px;
  color: var(--moii-text2);
  letter-spacing: 0.1em;
}

.checkout-total {
  font-family: var(--moii-font-mono);
  font-size: 18px;
  color: var(--moii-accent);
}

.checkout-btn {
  background: var(--moii-accent);
  color: #05070B;
  border: none;
  border-radius: 8px;
  font-family: var(--moii-font-ui);
  font-size: 15px;
  font-weight: 500;
  padding: 8px 14px;
  cursor: pointer;
}
</style>
