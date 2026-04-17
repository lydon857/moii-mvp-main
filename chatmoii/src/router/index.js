import { createRouter, createWebHashHistory } from 'vue-router'
import VoiceAssistant from '@/components/VoiceAssistant.vue'
import TextInputPanel from '@/components/TextInputPanel.vue'

const routes = [
  { path: '/',     component: VoiceAssistant },
  { path: '/chat', component: TextInputPanel  },
]

export default createRouter({
  history: createWebHashHistory(),
  routes,
})
