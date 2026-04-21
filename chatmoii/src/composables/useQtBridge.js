import { ref, onMounted } from 'vue'

/**
 * 共享 Qt WebChannel Bridge
 * 在任意组件中调用，自动初始化并复用
 */
export function useQtBridge() {
  const qtBridge = ref(null)

  onMounted(() => {
    if (typeof QWebChannel !== 'undefined' && typeof qt !== 'undefined') {
      new QWebChannel(qt.webChannelTransport, (channel) => {
        qtBridge.value = channel.objects.bridge
      })
    }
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

  return { qtBridge, sendDataToQt, getComputerName }
}
