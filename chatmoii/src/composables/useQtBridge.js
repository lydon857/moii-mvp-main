import { ref, onMounted } from 'vue'

// 模块级单例：整个 Vue 应用只创建一个 QWebChannel 实例
const qtBridge = ref(null)
const computerName = ref('')
const isDialogueMode = ref(false)   // Qt 唤醒词触发后进入对话模式
const asrText = ref('')             // 对话模式下最新一句 ASR 识别文本
let _asrCallbacks = []              // ASR 文本回调列表
let _initialized = false

export function useQtBridge() {
  onMounted(() => {
    if (_initialized) return
    if (typeof QWebChannel === 'undefined' || typeof qt === 'undefined') {
      console.log('[Qt Bridge] QWebChannel not available (non-Qt env)')
      return
    }
    _initialized = true
    new QWebChannel(qt.webChannelTransport, (channel) => {
      const bridge = channel.objects.bridge
      qtBridge.value = bridge
      window.qtBridge = bridge  // 供非组件代码（如 useRecorder）访问

      // 监听 Qt 主动推送的事件（信号机制，不走 execCallbacks，可靠）
      bridge.pushToJS.connect((event, data) => {
        if (event === 'computerName') {
          computerName.value = data
          console.log('[Qt Bridge] computerName =', data)
        } else if (event === 'chatOpen') {
          console.log('[Qt Bridge] chatOpen → 建立 WS')
          _asrCallbacks.forEach(cb => cb({ event: 'chatOpen', text: '' }))
        } else if (event === 'chatClose') {
          isDialogueMode.value = false
          console.log('[Qt Bridge] chatClose → 断开 WS')
          _asrCallbacks.forEach(cb => cb({ event: 'chatClose', text: '' }))
        } else if (event === 'wakeUp') {
          isDialogueMode.value = true
          console.log('[Qt Bridge] 唤醒词触发，进入对话模式')
          _asrCallbacks.forEach(cb => cb({ event: 'wakeUp', text: '' }))
        } else if (event === 'asrText') {
          asrText.value = data
          console.log('[Qt Bridge] ASR 文本:', data)
          _asrCallbacks.forEach(cb => cb({ event: 'asrText', text: data }))
        }
      })
    })
  })

  function sendDataToQt(payload) {
    const str = typeof payload === 'string' ? payload : JSON.stringify(payload)
    if (qtBridge.value && typeof qtBridge.value.sendData === 'function') {
      qtBridge.value.sendData(str)
    } else {
      console.log('[Qt Bridge] sendData:', str)
    }
  }

  /** 注册 ASR 事件回调，返回取消函数 */
  function onAsrEvent(cb) {
    _asrCallbacks.push(cb)
    return () => {
      _asrCallbacks = _asrCallbacks.filter(fn => fn !== cb)
    }
  }

  return { qtBridge, computerName, isDialogueMode, asrText, sendDataToQt, onAsrEvent }
}
