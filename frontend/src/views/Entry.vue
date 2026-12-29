<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRouter } from 'vue-router'
import { api, messageOf } from '../api'
import ModeTag from '../components/ModeTag.vue'
import { homeOf, session, signedIn } from '../session'
import type { User } from '../types'

const router = useRouter()
const username = ref('')
const password = ref('')
const error = ref('')
const busy = ref(false)
const customers = computed(() => session.meta?.demo_accounts.filter((a) => a.role === 'customer') ?? [])
const staff = computed(() => session.meta?.demo_accounts.filter((a) => a.role !== 'customer') ?? [])

async function enter(task: Promise<User>) {
  busy.value = true
  error.value = ''
  try {
    const user = await task
    signedIn(user)
    await router.push(homeOf(user))
  } catch (e) { error.value = messageOf(e) } finally { busy.value = false }
}
const demo = (name: string) => enter(api.post<User>('/demo-login', { username: name }))
const login = () => enter(api.post<User>('/login', { username: username.value, password: password.value }))
</script>

<template>
  <main class="entry">
    <header>
      <p class="brand">智客 AI</p>
      <ModeTag />
    </header>

    <section class="hero">
      <h1>AI 先接待，拿不准的交给人。</h1>
      <p>回声耳机店的客服演示。选耳机、查物流、问政策、申请换货，都在一个会话里完成。</p>
      <!-- 接力条：产品的核心就是这条线在谁手里 -->
      <ol class="relay" aria-label="一次会话的接力过程">
        <li class="ai"><b>AI 接待</b><span>推荐、查单、引用政策</span></li>
        <li class="human"><b>人工接管</b><span>看得到问过什么、查到什么</span></li>
        <li class="ai"><b>归还 AI</b><span>继续跟进工单进度</span></li>
      </ol>
    </section>

    <section v-if="customers.length" class="roles">
      <div>
        <h2>以顾客身份进入</h2>
        <button v-for="a in customers" :key="a.username" type="button" :disabled="busy" @click="demo(a.username)"><b>{{ a.label }}</b><span>{{ a.note }}</span></button>
      </div>
      <div>
        <h2>以店铺员工身份进入</h2>
        <button v-for="a in staff" :key="a.username" type="button" :disabled="busy" @click="demo(a.username)"><b>{{ a.label }}</b><span>{{ a.note }}</span></button>
      </div>
      <p class="small muted wide">顾客端和员工端的登录互相独立，可以各开一个标签页对照演示。</p>
    </section>

    <p v-if="error" class="error-text" role="alert">{{ error }}</p>

    <details class="login" :open="!customers.length">
      <summary>用账号密码登录</summary>
      <form @submit.prevent="login">
        <label class="field"><span>账号</span><input v-model="username" class="input" autocomplete="username" required /></label>
        <label class="field"><span>密码</span><input v-model="password" class="input" type="password" autocomplete="current-password" required /></label>
        <button class="btn primary" type="submit" :disabled="busy">登录</button>
      </form>
    </details>
  </main>
</template>

<style scoped>
.entry { width: min(880px, 100%); margin: 0 auto; padding: 28px 24px 64px; display: grid; gap: 40px; }
header { display: flex; justify-content: space-between; align-items: center; }
.brand { font-size: 17px; font-weight: 600; }
h1 { font-size: clamp(30px, 6vw, 46px); line-height: 1.25; letter-spacing: -0.01em; margin-top: 12px; }
.hero > p { margin-top: 14px; font-size: 17px; color: var(--ink-2); max-width: 36em; text-wrap: balance; }
.relay { display: grid; grid-template-columns: 5fr 3fr 4fr; margin-top: 36px; }
.relay li { display: grid; gap: 2px; padding: 18px 12px 0 0; position: relative; font-size: 14px; color: var(--ink-2); }
.relay li::before { content: ''; position: absolute; top: 0; left: 0; right: 0; height: 6px; background: var(--ai); }
.relay li.human::before { background: var(--human); }
.relay li:first-child::before { border-radius: 3px 0 0 3px; }
.relay li:last-child::before { border-radius: 0 3px 3px 0; }
.relay li + li::after { content: ''; position: absolute; top: -4px; left: -7px; width: 14px; height: 14px; border-radius: 50%; background: var(--mist); border: 3px solid var(--ink); }
.relay b { color: var(--ink); font-size: 15px; font-weight: 600; }
.roles { display: grid; grid-template-columns: 1fr 1fr; gap: 28px; }
.roles > div { display: grid; gap: 10px; align-content: start; }
.roles .wide { grid-column: 1 / -1; margin-top: -8px; }
.roles button { display: grid; gap: 1px; text-align: left; padding: 13px 16px; border: 1px solid var(--line); border-radius: 10px; background: var(--surface); cursor: pointer; }
.roles button:hover { border-color: var(--ink); }
.roles b { font-weight: 600; }
.roles button span { font-size: 13.5px; color: var(--ink-3); }
.login summary { cursor: pointer; color: var(--ink-2); font-size: 14px; }
.login form { display: flex; flex-wrap: wrap; align-items: end; gap: 12px; margin-top: 12px; }
.login .field { width: 200px; }
@media (max-width: 640px) {
  .entry { padding: 20px 18px 48px; gap: 32px; }
  .roles { grid-template-columns: 1fr; }
  .relay { margin-top: 28px; }
  .relay li { font-size: 12.5px; }
}
</style>
