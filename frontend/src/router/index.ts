import { createRouter, createWebHistory } from 'vue-router'

import Overview from '@/views/Overview.vue'
import LockHandoverView from '@/views/LockHandoverView.vue'
import WorkbenchView from '@/views/WorkbenchView.vue'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'overview', component: Overview },
    // 过闸欠费交割有独立看板页，须放在通用模块路由之前
    { path: '/lock_handover', name: 'lock_handover', component: LockHandoverView },
    { path: '/:moduleKey', name: 'module', component: WorkbenchView, props: true },
  ],
})

export default router
