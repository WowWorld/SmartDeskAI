<script setup lang="ts">
import { computed, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ApiError, api, messageOf } from '../../api'
import MessageList from '../../components/MessageList.vue'
import TicketStatus from '../../components/TicketStatus.vue'
import { toast } from '../../toast'
import type { DeskDetail, DeskItem } from '../../types'
import { formatTime, usePolling } from '../../util'

type Tab = 'waiting' | 'mine' | 'history'
const TABS: [Tab, string][] = [['waiting', '待接管'], ['mine', '我的会话'], ['history', '接待过的']]
const EMPTY = { waiting: '没有等待人工的会话。顾客转人工后会出现在这里。', mine: '您还没有接管会话。', history: '还没有接待记录。' }
const route = useRoute()
const router = useRouter()
const tab = ref<Tab>('waiting')
const items = ref<DeskItem[]>([])
const counts = reactive({ waiting: 0, mine: 0 })
const current = ref<number | null>(Number(route.query.id) || null)
const detail = ref<DeskDetail | null>(null)
const draft = ref('')
const busy = ref(false)
const conv = computed(() => detail.value?.conversation)

async function loadList() {
  const data = await api.get<{ items: DeskItem[]; counts: typeof counts }>(`/desk/conversations?tab=${tab.value}`)
  items.value = data.items
  Object.assign(counts, data.counts)
}
function merge(next: DeskDetail) {
  const old = detail.value
  if (old && old.conversation.id === next.conversation.id) {
    const known = new Set(old.messages.map((m) => m.id))
    next.messages = [...old.messages, ...next.messages.filter((m) => !known.has(m.id))]
  }
  detail.value = next
}
async function loadDetail() {
  if (!current.value) return
  const id = current.value
  const after = conv.value?.id === id ? (detail.value?.messages.at(-1)?.id ?? 0) : 0
  try {
    const next = await api.get<DeskDetail>(`/desk/conversations/${id}?after=${after}`)
    if (current.value === id) merge(next)
  } catch (e) {
    if (e instanceof ApiError && e.status === 403) { current.value = null; detail.value = null }
  }
}
usePolling(async () => {
  try { await loadList() } catch (e) { if (e instanceof ApiError && e.status === 401) await router.push('/') }
  await loadDetail()
}, 2000)

async function pick(id: number) { current.value = id; detail.value = null; draft.value = ''; await loadDetail() }
async function switchTab(t: Tab) { tab.value = t; await loadList() }
async function act(action: 'takeover' | 'return') {
  busy.value = true
  try {
    merge(await api.post<DeskDetail>(`/desk/conversations/${current.value}/${action}`))
    toast(action === 'takeover' ? '已接管，AI 停止自动回复' : '已归还给 AI')
    await switchTab(action === 'takeover' ? 'mine' : 'history')
  } catch (e) { toast(messageOf(e), true); await loadList() } finally { busy.value = false }
}
async function reply() {
  const content = draft.value.trim()
  if (!content || busy.value) return
  busy.value = true
  try {
    merge(await api.post<DeskDetail>(`/desk/conversations/${current.value}/reply?after=${detail.value?.messages.at(-1)?.id ?? 0}`, { content }))
    draft.value = ''
  } catch (e) { toast(messageOf(e), true) } finally { busy.value = false }
}
function onEnter(e: KeyboardEvent) { if (!e.isComposing) { e.preventDefault(); reply() } }
</script>

<template>
  <div class="desk">
    <section class="list" aria-label="会话列表">
      <div class="tabs" role="tablist">
        <button v-for="[key, label] in TABS" :key="key" type="button" role="tab" :aria-selected="tab === key" @click="switchTab(key)">
          {{ label }}<span v-if="key !== 'history' && counts[key]" class="num count">{{ counts[key] }}</span>
        </button>
      </div>
      <p v-if="!items.length" class="empty small">{{ EMPTY[tab] }}</p>
      <ul>
        <li v-for="i in items" :key="i.id">
          <button type="button" :class="[i.state, { on: i.id === current }]" @click="pick(i.id)">
            <span class="line"><strong>{{ i.customer_name }}</strong><time class="muted small num">{{ formatTime(i.updated_at) }}</time></span>
            <span class="last">{{ i.last_message ?? '还没有消息' }}</span>
            <span class="small muted">{{ i.handoff_reason || i.state_label }}</span>
          </button>
        </li>
      </ul>
    </section>

    <section v-if="detail && conv" class="talk">
      <header>
        <div><h2>{{ conv.customer_name }}</h2><p class="small" :class="conv.state">{{ conv.state_label }}</p></div>
        <button v-if="conv.state === 'waiting' || conv.state === 'bot'" class="btn primary" type="button" :disabled="busy" @click="act('takeover')">接管会话</button>
        <button v-else-if="conv.state === 'human'" class="btn" type="button" :disabled="busy" @click="act('return')">归还给 AI</button>
      </header>
      <MessageList :messages="detail.messages" :live="detail" perspective="staff" />
      <form v-if="conv.state === 'human'" @submit.prevent="reply">
        <label class="sr-only" for="reply">回复顾客</label>
        <textarea id="reply" v-model="draft" class="input" rows="2" maxlength="1000" placeholder="回复顾客，回车发送" @keydown.enter.exact="onEnter" />
        <button class="btn primary" type="submit" :disabled="busy || !draft.trim()">发送</button>
      </form>
      <p v-else class="hint small muted">{{ conv.state === 'closed' ? '会话已结束。' : conv.state === 'waiting' ? '接管后可以回复。排队期间 AI 不会回复顾客。' : '当前由 AI 接待，接管后可以回复。' }}</p>
    </section>
    <p v-else class="empty talk-empty">选择一个会话查看历史消息和订单。</p>

    <aside v-if="detail && conv" class="context">
      <section v-if="conv.brief.needs || conv.handoff_reason">
        <h2>交接说明</h2>
        <dl>
          <dt>转人工原因</dt><dd>{{ conv.handoff_reason || '顾客尚未转人工' }}</dd>
          <template v-if="conv.brief.question"><dt>顾客最后问</dt><dd>{{ conv.brief.question }}</dd></template>
          <template v-if="conv.brief.facts?.length"><dt>系统已查到</dt><dd><ul><li v-for="f in conv.brief.facts" :key="f">{{ f }}</li></ul></dd></template>
          <template v-if="conv.brief.needs"><dt>需要您判断</dt><dd class="needs">{{ conv.brief.needs }}</dd></template>
        </dl>
      </section>
      <section>
        <h2>顾客订单</h2>
        <ul class="orders"><li v-for="o in detail.orders" :key="o.id"><strong>{{ o.id }}</strong><span class="tag">{{ o.status_label }}</span><p class="small">{{ o.product_name }}，{{ formatTime(o.updated_at) }}更新</p></li></ul>
      </section>
      <section v-if="Object.keys(detail.tickets).length">
        <h2>关联工单</h2>
        <ul class="orders">
          <li v-for="t in detail.tickets" :key="t.ticket_no">
            <RouterLink class="num" :to="`/desk/tickets?no=${t.ticket_no}`">{{ t.ticket_no }}</RouterLink><TicketStatus :status="t.status" :label="t.status_label" /><p class="small">{{ t.reason }}</p>
          </li>
        </ul>
      </section>
    </aside>
  </div>
</template>

<style scoped>
.desk { display: grid; grid-template: minmax(0, 1fr) / 250px minmax(0, 1fr) 270px; gap: 1px; background: var(--line-soft); padding: 0 !important; border-top: 1px solid var(--line-soft); overflow: hidden !important; }
.list, .talk, .context, .talk-empty { background: var(--surface); min-height: 0; }
.list { display: grid; grid-template-rows: auto auto 1fr; overflow-y: auto; align-content: start; }
.tabs { display: flex; padding: 8px 10px 0; gap: 2px; position: sticky; top: 0; background: var(--surface); border-bottom: 1px solid var(--line-soft); }
.tabs button { flex: 1; border: 0; background: none; padding: 8px 2px; cursor: pointer; font-size: 13.5px; color: var(--ink-3); border-bottom: 2px solid transparent; white-space: nowrap; }
.tabs button[aria-selected='true'] { color: var(--ink); font-weight: 600; border-color: var(--ink); }
.count { margin-left: 5px; }
.list li button { width: 100%; display: grid; gap: 1px; text-align: left; border: 0; border-left: 4px solid var(--line); border-bottom: 1px solid var(--line-soft); background: none; padding: 11px 14px 11px 12px; cursor: pointer; }
.list li button.human { border-left-color: var(--human); }
.list li button.bot { border-left-color: var(--ai); }
.list li button.waiting { border-left-color: var(--ink-3); }
.list li button.on { background: var(--mist); }
.line { display: flex; justify-content: space-between; gap: 8px; align-items: baseline; }
.last { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-size: 14px; }
.talk { display: grid; grid-template-rows: auto minmax(0, 1fr) auto; min-width: 0; }
.talk > header { display: flex; justify-content: space-between; align-items: center; padding: 10px 18px; border-bottom: 1px solid var(--line-soft); }
.human { color: var(--human-ink); }
.bot { color: var(--ai-ink); }
.list .human, .list .bot { color: inherit; }
.talk form { display: grid; grid-template-columns: 1fr auto; gap: 8px; align-items: end; padding: 12px 18px; border-top: 1px solid var(--line-soft); }
.hint { padding: 12px 18px; border-top: 1px solid var(--line-soft); }
.talk-empty { grid-column: 2 / -1; display: grid; place-items: center; }
.context { padding: 14px 18px; overflow-y: auto; display: grid; gap: 22px; align-content: start; }
.context h2 { font-size: 15px; margin-bottom: 6px; }
dt { font-size: 13px; color: var(--ink-3); margin-top: 8px; }
dd { font-size: 14px; overflow-wrap: anywhere; }
dd li { padding-left: 12px; position: relative; }
dd li::before { content: ''; position: absolute; left: 0; top: 10px; width: 5px; height: 1px; background: var(--ink-3); }
.needs { padding: 8px 10px; border-radius: 6px; background: var(--human-wash); color: var(--human-ink); margin-top: 3px; }
.orders li { display: grid; grid-template-columns: 1fr auto; gap: 2px 8px; padding: 9px 0; border-top: 1px solid var(--line-soft); }
.orders p { grid-column: 1 / -1; color: var(--ink-2); }
@media (max-width: 1080px) { .desk { grid-template: minmax(420px, 1fr) auto / 220px minmax(0, 1fr); overflow-y: auto !important; } .context { grid-column: 1 / -1; } }
@media (max-width: 680px) { .desk { grid-template: auto / 1fr; } .talk-empty { grid-column: auto; } .talk { height: 70dvh; } }
</style>
