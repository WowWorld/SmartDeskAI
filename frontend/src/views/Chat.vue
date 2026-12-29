<script setup lang="ts">
import { computed, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ApiError, api, messageOf } from '../api'
import MessageList from '../components/MessageList.vue'
import Modal from '../components/Modal.vue'
import ModeTag from '../components/ModeTag.vue'
import TicketStatus from '../components/TicketStatus.vue'
import { session, signOut } from '../session'
import { toast } from '../toast'
import type { ChatState, Conversation, Message, Order } from '../types'
import { formatTime, usePolling } from '../util'

const router = useRouter()
const state = reactive<ChatState>({ conversation: null, messages: [], tickets: {}, requests: {} })
const orders = ref<Order[]>([])
const draft = ref('')
const busy = ref(false)
const closing = ref(false)
const resolved = ref<boolean | null>(null)
const rating = ref<number | null>(null)
const ended = ref(false)
const failed = ref<{ content: string; id: string; action?: Action } | null>(null)
interface Action { type: 'view_order' | 'start_exchange'; order_id: string; reason?: string }

const STARTERS = ['跑步用，预算 300 元以内', '我的耳机到哪了？', '已经签收了，有一边没声音还能换吗？']
const lastId = () => state.messages.at(-1)?.id ?? 0
const who = computed(() => {
  const s = state.conversation?.state
  if (s === 'human') return `${state.conversation?.agent_name}正在为您服务`
  if (s === 'waiting') return '正在等待人工客服'
  return 'AI 助手在线'
})

function apply(next: ChatState) {
  if (next.conversation?.id !== state.conversation?.id) state.messages = []
  const known = new Set(state.messages.map((m) => m.id))
  state.messages.push(...next.messages.filter((m: Message) => !known.has(m.id)))
  state.conversation = next.conversation
  state.tickets = next.tickets
  state.requests = next.requests
}

async function refresh() {
  try {
    apply(await api.get<ChatState>(`/customer/conversation?after=${lastId()}`))
  } catch (e) {
    if (e instanceof ApiError && e.status === 401) { session.customer = null; await router.push('/') }
  }
}
const loadOrders = async () => { orders.value = await api.get<Order[]>('/customer/orders') }
usePolling(refresh, 2000)
usePolling(loadOrders, 15000)

async function send(content: string, action?: Action, id: string = crypto.randomUUID()) {
  content = content.trim()
  if (!content || busy.value) return
  busy.value = true
  failed.value = null
  ended.value = false
  try {
    apply(await api.post<ChatState>(`/customer/messages?after=${lastId()}`, { content, client_msg_id: id, action }))
    draft.value = ''
  } catch (e) {
    failed.value = { content, id, action } // 用同一编号重发，不会重复处理
    toast(messageOf(e), true)
  } finally { busy.value = false }
}
const retry = () => failed.value && send(failed.value.content, failed.value.action, failed.value.id)
const viewOrder = (id: string) => send(`查询订单 ${id}`, { type: 'view_order', order_id: id })
const startExchange = (id: string, reason: string) =>
  send(reason ? `${id} 申请换货，原因：${reason}` : `为订单 ${id} 申请换货`, { type: 'start_exchange', order_id: id, reason })

async function act(path: string, body: unknown = {}) {
  try { apply(await api.post<ChatState>(path, body)) } catch (e) { toast(messageOf(e), true) }
}
const handoff = (reason = '', needs = '') => act('/customer/conversation/handoff', { reason: reason.slice(0, 80), needs: needs.slice(0, 120) })

async function finish() {
  try {
    await api.post<{ conversation: Conversation }>('/customer/conversation/close', { resolved: resolved.value, rating: rating.value })
    Object.assign(state, { conversation: null, messages: [], requests: {} })
    closing.value = false
    ended.value = true
    resolved.value = rating.value = null
  } catch (e) { toast(messageOf(e), true) }
}
async function leave() { await signOut('customer'); await router.push('/') }
function onEnter(e: KeyboardEvent) { if (!e.isComposing) { e.preventDefault(); send(draft.value) } }
</script>

<template>
  <div class="layout">
    <main class="chat">
      <header>
        <div class="title">
          <h1>回声耳机店</h1>
          <p class="who" :class="state.conversation?.state ?? 'bot'" role="status">{{ who }}</p>
        </div>
        <ModeTag />
      </header>

      <MessageList
        :messages="state.messages" :live="state" :busy="busy && state.conversation?.state !== 'human' && state.conversation?.state !== 'waiting'" interactive perspective="customer"
        @send="send" @view-order="viewOrder" @start-exchange="startExchange" @handoff="handoff" @close-chat="closing = true" @refresh="refresh"
      >
        <section v-if="!state.messages.length" class="welcome">
          <h2>{{ ended ? '会话已结束，感谢您的反馈。' : `${session.customer?.display_name}，您好。` }}</h2>
          <p>{{ ended ? '有新问题可以直接在下面输入。' : '我可以帮您选耳机、查物流、解答售后政策，或申请换货。可以这样问：' }}</p>
          <ul v-if="!ended"><li v-for="s in STARTERS" :key="s"><button type="button" @click="send(s)">{{ s }}</button></li></ul>
        </section>
      </MessageList>

      <footer>
        <div v-if="state.conversation?.state === 'waiting'" class="queue"><span>排队中，AI 已暂停回复。</span><button class="btn small" type="button" @click="act('/customer/conversation/cancel-handoff')">取消排队</button></div>
        <div v-if="failed" class="queue bad"><span>消息没有发送成功。</span><button class="btn small" type="button" @click="retry">重新发送</button></div>
        <form @submit.prevent="send(draft)">
          <label class="sr-only" for="draft">输入消息</label>
          <textarea id="draft" v-model="draft" class="input" rows="1" maxlength="500" placeholder="输入您的问题" @keydown.enter.exact="onEnter" />
          <button class="btn primary" type="submit" :disabled="busy || !draft.trim()">发送</button>
        </form>
        <div class="tools">
          <button v-if="!state.conversation || state.conversation.state === 'bot'" class="btn link" type="button" @click="handoff()">转人工客服</button>
          <button v-if="state.conversation" class="btn link" type="button" @click="closing = true">结束会话</button>
          <button class="btn link leave" type="button" @click="leave">退出</button>
        </div>
      </footer>
    </main>

    <aside>
      <section>
        <h2>我的订单</h2>
        <ul>
          <li v-for="o in orders" :key="o.id">
            <div class="line"><strong>{{ o.id }}</strong><span class="tag">{{ o.status_label }}</span></div>
            <p class="small">{{ o.product_name }}</p>
            <div class="acts">
              <button class="btn small" type="button" :disabled="busy" @click="viewOrder(o.id)">查物流</button>
              <button v-if="o.status === 'signed'" class="btn small" type="button" :disabled="busy" @click="startExchange(o.id, '')">申请换货</button>
            </div>
          </li>
        </ul>
      </section>
      <section>
        <h2>我的工单</h2>
        <p v-if="!Object.keys(state.tickets).length" class="muted small">还没有工单。</p>
        <ul>
          <li v-for="t in state.tickets" :key="t.ticket_no">
            <div class="line"><strong class="num">{{ t.ticket_no }}</strong><TicketStatus :status="t.status" :label="t.status_label" /></div>
            <p class="small">订单 {{ t.order_id }}，{{ t.reason }}</p>
            <p class="small muted num">{{ formatTime(t.updated_at) }}更新</p>
          </li>
        </ul>
      </section>
    </aside>

    <Modal v-if="closing" title="结束会话" @close="closing = false">
      <fieldset>
        <legend>您的问题解决了吗？</legend>
        <div class="choices">
          <button type="button" class="btn" :aria-pressed="resolved === true" @click="resolved = true">已解决</button>
          <button type="button" class="btn" :aria-pressed="resolved === false" @click="resolved = false">没有解决</button>
        </div>
      </fieldset>
      <fieldset>
        <legend>给这次服务打分（可不选）</legend>
        <div class="choices">
          <button v-for="n in 5" :key="n" type="button" class="btn" :aria-pressed="rating === n" @click="rating = rating === n ? null : n">{{ n }} 分</button>
        </div>
      </fieldset>
      <button class="btn primary" type="button" @click="finish">结束会话</button>
    </Modal>
  </div>
</template>

<style scoped>
.layout { height: 100dvh; display: grid; grid-template: minmax(0, 1fr) / minmax(0, 1fr) 300px; max-width: 1080px; margin: 0 auto; }
.chat { display: grid; grid-template-rows: auto minmax(0, 1fr) auto; background: var(--surface); min-width: 0; }
header { display: flex; align-items: center; justify-content: space-between; gap: 12px; padding: 14px 20px; border-bottom: 1px solid var(--line-soft); }
h1 { font-size: 17px; }
.who { font-size: 13px; color: var(--ai-ink); }
.who.human { color: var(--human-ink); }
.who.waiting { color: var(--ink-2); }
.welcome { padding: 12px 0 0 28px; display: grid; gap: 10px; }
.welcome h2 { font-size: 22px; }
.welcome ul { display: grid; gap: 8px; justify-items: start; margin-top: 6px; }
.welcome button { padding: 9px 16px; border: 1px solid var(--line); border-radius: 12px 12px 4px 12px; background: var(--surface); cursor: pointer; text-align: left; }
.welcome button:hover { border-color: var(--ink); }
footer { padding: 10px 20px max(10px, env(safe-area-inset-bottom)); border-top: 1px solid var(--line-soft); display: grid; gap: 6px; }
footer form { display: grid; grid-template-columns: 1fr auto; gap: 8px; align-items: end; }
footer textarea { min-height: 40px; max-height: 120px; field-sizing: content; resize: none; }
footer form .btn { min-height: 40px; }
.tools { display: flex; gap: 4px; margin-left: -6px; }
.tools .btn { min-height: 30px; font-size: 13.5px; }
.leave { margin-left: auto; color: var(--ink-3); }
.queue { display: flex; align-items: center; justify-content: space-between; font-size: 13.5px; color: var(--ink-2); }
.queue.bad { color: var(--bad); }
aside { padding: 18px 20px; overflow-y: auto; display: grid; gap: 28px; align-content: start; }
aside h2 { font-size: 15px; margin-bottom: 8px; }
aside li { padding: 12px 0; border-top: 1px solid var(--line); display: grid; gap: 4px; }
.line { display: flex; justify-content: space-between; align-items: center; }
.acts { display: flex; gap: 6px; margin-top: 4px; }
fieldset { border: 0; padding: 0; margin: 0; display: grid; gap: 8px; }
legend { padding: 0 0 6px; font-size: 14px; }
.choices { display: flex; flex-wrap: wrap; gap: 8px; }
[aria-pressed='true'] { background: var(--ink); color: #fff; border-color: var(--ink); }
@media (max-width: 820px) {
  .layout { grid-template-columns: minmax(0, 1fr); }
  aside { display: none; }
  header, footer { padding-inline: 14px; }
}
</style>
