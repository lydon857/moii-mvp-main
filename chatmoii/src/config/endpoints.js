/**
 * endpoints.js — 服务端口统一管理
 *
 * 读取优先级：localStorage（运行时覆盖） > .env.local（构建时） > 内置默认值
 * 运行时修改后自动持久化到 localStorage，刷新后仍生效。
 *
 * 使用：
 *   import { config, setConfig, resetConfig } from '@/config/endpoints'
 *   config.baseUrl        // 当前生效的服务地址
 *   config.token          // 当前 Token
 *   setConfig({ baseUrl: 'http://新地址:8100' })
 *   resetConfig()         // 还原为 .env.local 默认值
 */

import { reactive } from 'vue'

const STORAGE_KEY = 'chatmoii_server_config'

// ── 构建时默认值（来自 .env.local）────────────────────────────────
const ENV_DEFAULTS = {
  baseUrl: '',
  token:   '49467e64ac00630253f4688726502955b628d5164202cfbf65f797f809276126',
}

// ── 从 localStorage 读取运行时覆盖 ───────────────────────────────
function loadStored() {
  try {
    const raw = localStorage.getItem(STORAGE_KEY)
    return raw ? JSON.parse(raw) : {}
  } catch {
    return {}
  }
}

// ── 响应式配置对象（全局单例）────────────────────────────────────
export const config = reactive({ ...ENV_DEFAULTS, ...loadStored() })

/**
 * 更新配置，传入需要修改的字段，自动持久化
 * @param {{ baseUrl?: string, token?: string, uploadUrl?: string }} partial
 */
export function setConfig(partial) {
  Object.assign(config, partial)
  localStorage.setItem(STORAGE_KEY, JSON.stringify({ ...config }))
}

/**
 * 还原为 .env.local 默认值，清除 localStorage 覆盖
 */
export function resetConfig() {
  Object.assign(config, ENV_DEFAULTS)
  localStorage.removeItem(STORAGE_KEY)
}
