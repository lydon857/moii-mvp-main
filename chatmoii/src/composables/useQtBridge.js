import { ref, onMounted } from 'vue'

// 模块级单例：整个 Vue 应用只创建一个 QWebChannel 实例
const qtBridge = ref(null)
const computerName = ref('')
const asrTexts = ref([])   // 实时 ASR 识别文本列表
let _initialized = false

// ── 一次性识别结果回调队列 ──────────────────────────────────
let _asrResolve = null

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
          if (asrTexts.value.length > 20) asrTexts.value.shift()
        } else if (event === 'asrResult') {
          // 一次性识别结果（录音转文字）
          console.log('[Qt Bridge] asrResult =', data)
          if (_asrResolve) {
            _asrResolve(data)
            _asrResolve = null
          }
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

  /**
   * 发送 PCM 音频给 Qt sherpa-onnx 识别，返回 Promise<string>
   * @param {string} pcmBase64 - PCM Int16 16kHz 单声道，base64 编码
   */
  function transcribeViaQt(pcmBase64) {
    return new Promise((resolve, reject) => {
      _asrResolve = resolve
      sendDataToQt({ type: 4, data: { audio: pcmBase64 } })
      // 超时保护 30s
      setTimeout(() => {
        if (_asrResolve === resolve) {
          _asrResolve = null
          reject(new Error('Qt ASR 超时'))
        }
      }, 30000)
    })
  }

  return { qtBridge, computerName, asrTexts, sendDataToQt, transcribeViaQt }
}
