import { createRouter, createWebHistory } from 'vue-router'
import { homeOf, loadSession, session } from './session'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', component: () => import('./views/Entry.vue'), meta: { title: '选择角色' } },
    { path: '/chat', component: () => import('./views/Chat.vue'), meta: { role: 'customer', title: '在线客服' } },
    {
      path: '/desk', component: () => import('./views/StaffShell.vue'), meta: { role: 'agent' },
      children: [
        { path: '', component: () => import('./views/desk/Conversations.vue'), meta: { title: '会话' } },
        { path: 'tickets', component: () => import('./views/desk/Tickets.vue'), meta: { title: '工单' } },
      ],
    },
    {
      path: '/admin', component: () => import('./views/StaffShell.vue'), meta: { role: 'admin' },
      children: [
        { path: '', component: () => import('./views/admin/Dashboard.vue'), meta: { title: '运营看板' } },
        { path: 'reports', component: () => import('./views/admin/Reports.vue'), meta: { title: '经营日报' } },
        { path: 'products', component: () => import('./views/admin/Products.vue'), meta: { title: '商品' } },
        { path: 'orders', component: () => import('./views/admin/Orders.vue'), meta: { title: '订单' } },
        { path: 'tickets', component: () => import('./views/admin/Tickets.vue'), meta: { title: '工单' } },
        { path: 'knowledge', component: () => import('./views/admin/Knowledge.vue'), meta: { title: '知识库' } },
        { path: 'agent', component: () => import('./views/admin/AgentSettings.vue'), meta: { title: '智能体配置' } },
        { path: 'logs', component: () => import('./views/admin/Logs.vue'), meta: { title: '调用日志' } },
        { path: 'demo', component: () => import('./views/admin/DemoTools.vue'), meta: { title: '演示工具' } },
        { path: 'conversations/:id', component: () => import('./views/admin/MaskedConversation.vue'), meta: { title: '脱敏会话' } },
      ],
    },
    { path: '/:rest(.*)', redirect: '/' },
  ],
})

router.beforeEach(async (to) => {
  if (!session.meta) await loadSession().catch(() => undefined)
  const need = to.matched.find((r) => r.meta.role)?.meta.role
  if (need === 'customer' && !session.customer) return '/'
  if ((need === 'agent' || need === 'admin') && session.staff?.role !== need) return session.staff ? homeOf(session.staff) : '/'
})
router.afterEach((to) => { document.title = `${to.meta.title ?? ''} - 智客 AI` })

export default router
