/**
 * useLightState.js — 5 灯 UI 状态机
 *
 * 把 agentState + asrState + wsState 映射到 5 个颜色态：
 *   grey   = idle       （空闲，asrState=idle && agentState=listening）
 *   blue   = listening  （用户说话中，asrState=recording）
 *   yellow = thinking   （agent 思考中）
 *   green  = speaking   （agent 播报中）
 *   red    = error      （ws 断开 || 服务端错误）
 *
 * 优先级：red > yellow > green > blue > grey
 *
 * 桌宠端 PetWidget 通过 QWebChannel 收到 lightState 变更，切换主图标颜色。
 */

import { computed, ref, watch } from 'vue'
import { wsState, agentState, httpFallback } from './useVoiceWs'
import { asrState } from './useXunfeiAsr'

// 服务端错误标记（error 事件置 true，ws 重新连上后自动清除）
export const hasServerError = ref(false)
// 本地 TTS 正在播放（服务端 speaking 状态可能已结束，但音频还在播）
export const ttsPlaying = ref(false)

export const lightState = computed(() => {
  // blue：用户正在说话（最高优先级，说话时不管其他状态）
  if (asrState.value === 'recording') return 'blue'
  // yellow：agent 思考中
  if (agentState.value === 'thinking') return 'yellow'
  // green：agent 播报中（服务端状态 or 本地 TTS 仍在播放）
  if (agentState.value === 'speaking' || ttsPlaying.value) return 'green'
  // red：服务端错误，或 ws 断开且未降级到 HTTP
  if (hasServerError.value || (wsState.value === 'disconnected' && !httpFallback.value)) return 'red'
  // grey：空闲
  return 'grey'
})

// ws 重新连上时自动清除错误
watch(wsState, (v) => {
  if (v === 'connected') hasServerError.value = false
})
