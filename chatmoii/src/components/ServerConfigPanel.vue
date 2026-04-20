<!--
  ServerConfigPanel.vue — 服务端口运行时管理面板

  Props:
    show  Boolean — 是否显示
  Emits:
    close — 关闭面板

  功能：
    - 展示 / 修改 baseUrl、uploadUrl、token
    - 保存后立即生效（无需重启），持久化到 localStorage
    - 重置还原 .env.local 默认值
    - 连接测试：GET /health 验证地址是否可达
-->
<script setup>
import { ref, watch } from 'vue'
import { config, setConfig, resetConfig } from '@/config/endpoints'

const props = defineProps({ show: Boolean })
const emit  = defineEmits(['close'])

// 本地草稿，保存时才写入 config
const draft = ref({ ...config })

// 面板打开时同步最新 config
watch(() => props.show, (val) => {
  if (val) draft.value = { ...config }
})

function handleSave() {
  setConfig({ ...draft.value })
  emit('close')
}

function handleReset() {
  resetConfig()
  draft.value = { ...config }
}

// ── 连接测试 ──────────────────────────────────────────
const testStatus = ref('')   // '' | 'testing' | 'ok' | 'fail'

async function handleTest() {
  testStatus.value = 'testing'
  try {
    const res = await fetch(`${draft.value.baseUrl}/health`, { signal: AbortSignal.timeout(5000) })
    testStatus.value = res.ok ? 'ok' : 'fail'
  } catch {
    testStatus.value = 'fail'
  }
}
</script>

<template>
  <Transition name="panel">
    <div v-if="show" class="overlay" @click.self="emit('close')">
      <div class="panel">
        <div class="panel-header">
          <span class="panel-title">服务配置</span>
          <button class="panel-close" @click="emit('close')">×</button>
        </div>

        <div class="panel-body">

          <!-- LangGraph 地址 -->
          <label class="field-label">LangGraph 服务地址</label>
          <input
            v-model="draft.baseUrl"
            class="field-input"
            placeholder="http://192.168.3.119:8100"
            spellcheck="false"
          />

          <!-- Token -->
          <label class="field-label">Bearer Token</label>
          <input
            v-model="draft.token"
            class="field-input token-input"
            placeholder="留空使用默认 Token"
            spellcheck="false"
          />

          <!-- 连接测试 -->
          <div class="test-row">
            <button class="btn btn-ghost" @click="handleTest" :disabled="testStatus === 'testing'">
              {{ testStatus === 'testing' ? '测试中...' : '连接测试' }}
            </button>
            <span v-if="testStatus === 'ok'"   class="test-ok">✓ 连接正常</span>
            <span v-if="testStatus === 'fail'"  class="test-fail">✗ 无法连接</span>
          </div>
        </div>

        <div class="panel-footer">
          <button class="btn btn-ghost" @click="handleReset">还原默认</button>
          <button class="btn btn-primary" @click="handleSave">保存</button>
        </div>
      </div>
    </div>
  </Transition>
</template>

<style scoped>
.overlay {
  position: fixed;
  inset: 0;
  background: rgba(0, 0, 0, 0.45);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 999;
}

.panel {
  width: 320px;
  background: #fff;
  border-radius: 14px;
  box-shadow: 0 16px 48px rgba(0,0,0,0.25);
  overflow: hidden;
}

.panel-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 14px 16px 10px;
  border-bottom: 1px solid #f0f0f0;
}

.panel-title {
  font-size: 15px;
  font-weight: 700;
  color: #1a1a1a;
}

.panel-close {
  width: 26px;
  height: 26px;
  border: none;
  background: none;
  font-size: 18px;
  color: #999;
  cursor: pointer;
  border-radius: 50%;
  display: flex;
  align-items: center;
  justify-content: center;
  transition: background 0.15s;
}
.panel-close:hover { background: #f5f5f5; color: #555; }

.panel-body {
  padding: 14px 16px;
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.field-label {
  font-size: 12px;
  color: #888;
  margin-top: 6px;
}

.field-input {
  width: 100%;
  padding: 8px 10px;
  border: 1px solid #e0e0e0;
  border-radius: 8px;
  font-size: 13px;
  color: #1a1a1a;
  outline: none;
  transition: border-color 0.15s;
}
.field-input:focus { border-color: #6c63ff; }

.token-input {
  font-family: monospace;
  font-size: 11px;
  color: #555;
}

.test-row {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-top: 4px;
}

.test-ok   { font-size: 12px; color: #4caf50; }
.test-fail { font-size: 12px; color: #f44336; }

.panel-footer {
  display: flex;
  gap: 8px;
  justify-content: flex-end;
  padding: 10px 16px 14px;
  border-top: 1px solid #f0f0f0;
}

.btn {
  padding: 7px 16px;
  border-radius: 8px;
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
  border: none;
  transition: opacity 0.15s;
}
.btn:disabled { opacity: 0.5; cursor: not-allowed; }

.btn-ghost {
  background: #f5f5f5;
  color: #555;
}
.btn-ghost:hover { background: #ebebeb; }

.btn-primary {
  background: #6c63ff;
  color: #fff;
}
.btn-primary:hover { opacity: 0.88; }

/* 进出动画 */
.panel-enter-active, .panel-leave-active { transition: opacity 0.18s, transform 0.18s; }
.panel-enter-from, .panel-leave-to { opacity: 0; transform: scale(0.96); }
</style>
