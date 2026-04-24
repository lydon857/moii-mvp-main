import { ref, onMounted } from 'vue'

// 模块级单例：整个 Vue 应用只创建一个 QWebChannel 实例
const qtBridge = ref(null)
const computerName = ref('')
const asrTexts = ref([])   // 实时 ASR 识别文本列表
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
        } else if (event === 'asrText') {
          asrTexts.value.push(data)
          if (asrTexts.value.length > 20) asrTexts.value.shift()  // 最多保留 20 条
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

  return { qtBridge, computerName, asrTexts, sendDataToQt }
}
