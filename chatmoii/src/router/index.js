import { createRouter, createWebHashHistory } from 'vue-router'
import MoiiShell from '@/components/MoiiShell.vue'

const routes = [
  { path: '/', component: MoiiShell },
]

export default createRouter({
  history: createWebHashHistory(),
  routes,
})
