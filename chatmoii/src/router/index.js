import { createRouter, createWebHashHistory } from 'vue-router'
import MoiiShell from '@/components/MoiiShell.vue'
import VoiceAssistant from '@/components/VoiceAssistant.vue'
import TextInputPanel from '@/components/TextInputPanel.vue'

const routes = [
  { path: '/',          component: MoiiShell },
  // 旧 UI 保留，可通过 /#/voice 和 /#/chat 访问
  { path: '/voice',     component: VoiceAssistant },
  { path: '/chat',      component: TextInputPanel  },
]

export default createRouter({
  history: createWebHashHistory(),
  routes,
})
