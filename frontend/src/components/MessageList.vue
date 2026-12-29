<script setup lang="ts">
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import type { Live, Message } from '../types'
import { formatClock } from '../util'
import MessageCard from './MessageCard.vue'

const props = defineProps<{ messages: Message[]; live: Live; interactive?: boolean; perspective: 'customer' | 'staff'; busy?: boolean }>()
const emit = defineEmits<{
  send: [text: string]; viewOrder: [id: string]; startExchange: [id: string, reason: string]; handoff: [reason: string, needs: string]; closeChat: []; refresh: []
}>()

type Holder = 'ai' | 'queue' | 'human'
/** 接力条：每条消息由谁接待，由系统消息标出交接点。 */
const rows = computed(() => {
  let holder: Holder = 'ai'
  const lastBot = props.messages.findLast((m) => m.sender === 'bot')?.id
  return props.messages.map((m) => {
    if (m.intent === 'queue') holder = 'queue'
    if (m.intent === 'takeover') holder = 'human'
    if (m.intent === 'return') holder = 'ai'
    return { ...m, holder, active: m.id === lastBot }
  })
})

const box = ref<HTMLElement>()
const scrollDown = async () => { await nextTick(); if (box.value) box.value.scrollTop = box.value.scrollHeight }
onMounted(scrollDown)
watch(() => [props.messages.length, props.busy], scrollDown)
const senderLabel = (m: Message) => (m.sender === 'customer' ? '顾客' : m.sender === 'agent' ? m.sender_name : 'AI 助手')
</script>

<template>
  <div ref="box" class="stream" :class="perspective" tabindex="0" role="log" aria-label="会话消息">
    <slot />
    <div v-for="m in rows" :key="m.id" class="row" :class="[m.sender, m.holder, { relay: m.intent }]">
      <p v-if="m.sender === 'system'" class="notice">{{ m.content }}</p>
      <template v-else>
        <div class="who">
          <span v-if="!(perspective === 'customer' && m.sender === 'customer')">{{ senderLabel(m) }}</span>
          <time class="num" :datetime="m.created_at">{{ formatClock(m.created_at) }}</time>
        </div>
        <p class="text">{{ m.content }}</p>
      </template>
      <div v-if="m.cards.length" class="cards">
        <MessageCard
          v-for="(card, i) in m.cards" :key="i" :card="card" :live="live" :interactive="!!interactive" :active="m.active && m.holder === 'ai'"
          @send="(t) => emit('send', t)" @view-order="(id) => emit('viewOrder', id)" @start-exchange="(id, r) => emit('startExchange', id, r)"
          @handoff="(r, n) => emit('handoff', r, n)" @close-chat="emit('closeChat')" @refresh="emit('refresh')"
        />
      </div>
    </div>
    <div v-if="busy" class="row bot ai"><p class="text muted" role="status">正在查询</p></div>
  </div>
</template>

<style scoped>
.stream { overflow-y: auto; padding: 20px 20px 24px 0; outline-offset: -3px; }
.row { position: relative; padding: 8px 0 8px 28px; display: grid; justify-items: start; gap: 4px; }
/* 接力条 */
.row::before { content: ''; position: absolute; left: 10px; top: 0; bottom: 0; width: 4px; background: var(--ai); }
.row.human::before { background: var(--human); }
.row.queue::before { background: repeating-linear-gradient(var(--ink-3) 0 4px, transparent 4px 8px); }
.row:first-of-type::before { border-radius: 2px 2px 0 0; }
.row:last-child::before { border-radius: 0 0 2px 2px; }
.row.system { padding-block: 12px; }
/* 只有真正的交接才画节点，普通通知不画 */
.row.system.relay::after { content: ''; position: absolute; left: 6px; top: 17px; width: 12px; height: 12px; border-radius: 50%; border: 3px solid var(--ai); background: var(--surface); }
.row.system.human.relay::after { border-color: var(--human); }
.row.system.queue.relay::after { border-color: var(--ink-3); }
.notice { font-size: 13.5px; color: var(--ink-2); }
.who { display: flex; gap: 8px; font-size: 12.5px; color: var(--ink-3); }
.text { white-space: pre-wrap; overflow-wrap: anywhere; max-width: 38em; }
.agent .text { background: var(--human-wash); padding: 8px 14px; border-radius: 4px 12px 12px 12px; }
.cards { width: min(100%, 460px); display: grid; gap: 10px; margin-top: 6px; }
.customer .text { max-width: 30em; }
/* 顾客自己看时，本人消息靠右 */
.stream.customer .row.customer { justify-items: end; }
.stream.customer .row.customer .text { background: var(--ink); color: #fff; padding: 8px 14px; border-radius: 12px 12px 4px 12px; max-width: min(30em, 84%); }
.stream.staff .row.customer .text { background: var(--mist); padding: 8px 14px; border-radius: 4px 12px 12px 12px; }
</style>
