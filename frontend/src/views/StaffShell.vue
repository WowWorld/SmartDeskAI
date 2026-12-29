<script setup lang="ts">
import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import ModeTag from '../components/ModeTag.vue'
import { session, signOut } from '../session'

const router = useRouter()
const route = useRoute()
const links = computed(() =>
  session.staff?.role === 'admin'
    ? [['/admin', '运营看板'], ['/admin/reports', '经营日报'], ['/admin/products', '商品'], ['/admin/orders', '订单'], ['/admin/tickets', '工单'], ['/admin/knowledge', '知识库'], ['/admin/agent', '智能体配置'], ['/admin/logs', '调用日志'], ['/admin/demo', '演示工具']]
    : [['/desk', '会话'], ['/desk/tickets', '工单']],
)
async function leave() { await signOut('staff'); await router.push('/') }
</script>

<template>
  <div class="shell">
    <nav aria-label="主导航">
      <p class="brand">智客 AI</p>
      <div class="links"><RouterLink v-for="[to, label] in links" :key="to" :to="to!" :class="{ on: route.path === to }">{{ label }}</RouterLink></div>
      <div class="me"><span>{{ session.staff?.display_name }}</span><button type="button" @click="leave">退出</button></div>
    </nav>
    <main>
      <header><h1>{{ route.meta.title }}</h1><ModeTag /></header>
      <RouterView />
    </main>
  </div>
</template>

<style scoped>
.shell { height: 100dvh; display: grid; grid-template: minmax(0, 1fr) / 176px minmax(0, 1fr); overflow: hidden; }
nav { display: flex; flex-direction: column; gap: 18px; padding: 20px 12px; background: var(--ink); color: #c7d5d4; }
.brand { padding: 0 10px; color: #fff; font-weight: 600; font-size: 17px; }
.links { display: grid; gap: 2px; }
.links a { padding: 7px 10px; border-radius: 7px; color: inherit; text-decoration: none; font-size: 14.5px; white-space: nowrap; }
.links a:hover { color: #fff; }
.links a.on { background: #2a4446; color: #fff; }
nav :focus-visible { outline-color: #fff; }
.me { margin-top: auto; display: flex; justify-content: space-between; align-items: center; padding: 0 10px; font-size: 13.5px; }
.me button { border: 0; background: none; color: inherit; cursor: pointer; padding: 4px; text-decoration: underline; text-underline-offset: 3px; }
main { display: grid; grid-template: auto minmax(0, 1fr) / minmax(0, 1fr); min-width: 0; min-height: 0; }
header { display: flex; align-items: center; justify-content: space-between; gap: 12px; padding: 18px 28px 14px; }
main > :deep(:last-child) { overflow-y: auto; padding: 0 28px 32px; }
@media (max-width: 820px) {
  .shell { grid-template: auto minmax(0, 1fr) / minmax(0, 1fr); }
  nav { flex-direction: row; align-items: center; padding: 8px 10px; overflow-x: auto; gap: 8px; }
  .links { display: flex; }
  .me { margin-left: auto; gap: 8px; white-space: nowrap; }
  header { padding: 12px 16px; }
  main > :deep(:last-child) { padding: 0 16px 24px; }
}
</style>
