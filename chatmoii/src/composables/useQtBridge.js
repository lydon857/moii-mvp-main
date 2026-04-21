import { ref, onMounted } from 'vue'

// 模块级单例：整个 Vue 应用只创建一个 QWebChannel 实例
const qtBridge = ref(null)
const computerName = ref('')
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
      qtBridge.value = channel.objects.bridge
      qtBridge.value.getComputerName((name) => {
        computerName.value = name
        console.log('[Qt Bridge] computerName =', name)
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

  function getComputerName() {
    return new Promise((resolve) => {
      if (qtBridge.value && typeof qtBridge.value.getComputerName === 'function') {
        qtBridge.value.getComputerName((name) => resolve(name))
      } else {
        console.log('[Qt Bridge] getComputerName not available')
        resolve('')
      }
    })
  }

  return { qtBridge, computerName, sendDataToQt, getComputerName }
}
