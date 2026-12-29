<script setup lang="ts">
import { ref } from 'vue'
import type { Card, Live } from '../types'
import { formatTime, yuan } from '../util'
import ExchangeConfirm from './ExchangeConfirm.vue'
import TicketStatus from './TicketStatus.vue'
import TicketTimeline from './TicketTimeline.vue'

/** interactive：顾客端为 true；active：这张卡片属于最后一条机器人消息，仍可操作 */
defineProps<{ card: Card; live: Live; interactive: boolean; active: boolean }>()
const emit = defineEmits<{
  send: [text: string]; viewOrder: [id: string]; startExchange: [id: string, reason: string]; handoff: [reason: string, needs: string]; closeChat: []; refresh: []
}>()

const REASONS = ['单侧没有声音', '有杂音', '无法充电', '无法连接手机']
const reason = ref('')
</script>

<template>
  <ul v-if="card.type === 'products'" class="products">
    <li v-for="p in card.items" :key="p.id">
      <div class="line"><strong>{{ p.name }}</strong><span class="price num">{{ yuan(p.price_cents) }}</span></div>
      <p class="small">{{ p.summary }}</p>
      <p class="small muted">{{ [p.form, ...p.features.filter((f) => f !== p.form)].join('，') }}。库存 {{ p.stock }} 件</p>
    </li>
  </ul>

  <ul v-else-if="card.type === 'order_picker'" class="picker">
    <li v-for="o in card.orders" :key="o.id">
      <button type="button" :disabled="!interactive || !active" @click="card.purpose === 'exchange' ? emit('startExchange', o.id, '') : emit('viewOrder', o.id)">
        <strong>{{ o.id }}</strong><span>{{ o.product_name }}</span><span class="muted">{{ o.status_label }}</span>
      </button>
    </li>
  </ul>

  <section v-else-if="card.type === 'logistics'" class="box">
    <div class="line"><strong>{{ card.order.id }}，{{ card.order.product_name }}</strong><span class="tag solid">{{ card.order.status_label }}</span></div>
    <ol v-if="card.order.events?.length" class="track">
      <li v-for="(e, i) in card.order.events" :key="i"><span>{{ e.description }}</span><span class="muted small num">{{ formatTime(e.happened_at) }}，{{ e.location }}</span></li>
    </ol>
    <p class="muted small num">{{ card.order.carrier }}，更新于 {{ formatTime(card.order.updated_at) }}</p>
  </section>

  <div v-else-if="card.type === 'citations'" class="cites">
    <details v-for="(c, i) in card.items" :key="i">
      <summary>《{{ c.name }}》{{ c.version }}<template v-if="c.seq"> 第 {{ c.seq }} 段</template></summary>
      <blockquote><strong v-if="c.heading">{{ c.heading }}</strong>{{ c.content }}</blockquote>
    </details>
  </div>

  <form v-else-if="card.type === 'exchange_form' && interactive && active" class="box" @submit.prevent="emit('startExchange', card.order_id, reason.trim())">
    <h3>申请换货：{{ card.order_id }}，{{ card.product_name }}</h3>
    <div class="chips">
      <button v-for="r in REASONS" :key="r" type="button" class="chip" :aria-pressed="reason === r" @click="reason = r">{{ r }}</button>
    </div>
    <label class="field"><span>故障描述</span><input v-model="reason" class="input" maxlength="200" placeholder="例如：左耳没有声音" /></label>
    <button class="btn primary" type="submit" :disabled="reason.trim().length < 2">下一步，核对信息</button>
  </form>

  <ExchangeConfirm
    v-else-if="card.type === 'exchange_confirm'" :card="card" :request="live.requests[card.request_id]" :interactive="interactive"
    @refresh="emit('refresh')" @handoff="(r, n) => emit('handoff', r, n)"
  />

  <section v-else-if="card.type === 'ticket' && live.tickets[card.ticket_no]" class="box">
    <div class="line">
      <strong class="num">工单 {{ card.ticket_no }}</strong>
      <TicketStatus :status="live.tickets[card.ticket_no]!.status" :label="live.tickets[card.ticket_no]!.status_label" />
    </div>
    <p class="small">订单 {{ live.tickets[card.ticket_no]!.order_id }}，{{ live.tickets[card.ticket_no]!.reason }}</p>
    <details><summary class="small">处理记录</summary><TicketTimeline :events="live.tickets[card.ticket_no]!.events" /></details>
  </section>

  <div v-else-if="card.type === 'handoff_offer' && interactive && active">
    <button class="btn human" type="button" @click="emit('handoff', card.reason, card.needs)">转人工客服</button>
  </div>

  <div v-else-if="card.type === 'quick_replies' && interactive && active" class="chips">
    <button v-for="q in card.items" :key="q" type="button" class="chip" @click="emit('send', q)">{{ q }}</button>
  </div>

  <div v-else-if="card.type === 'close_offer' && interactive && active"><button class="btn" type="button" @click="emit('closeChat')">结束会话并评价</button></div>
</template>

<style scoped>
.line { display: flex; align-items: baseline; justify-content: space-between; gap: 12px; }
.box { display: grid; gap: 10px; padding: 14px 16px; border: 1px solid var(--line); border-radius: 12px; background: var(--surface); }
.products { border: 1px solid var(--line); border-radius: 12px; background: var(--surface); overflow: hidden; }
.products li { padding: 12px 16px; }
.products li + li { border-top: 1px solid var(--line-soft); }
.price { font-size: 18px; font-weight: 600; }
.picker { display: grid; gap: 8px; }
.picker button { width: 100%; display: grid; grid-template-columns: 56px 1fr auto; gap: 10px; align-items: baseline; text-align: left; padding: 11px 16px; border: 1px solid var(--line); border-radius: 10px; background: var(--surface); cursor: pointer; }
.picker button:hover:not(:disabled) { border-color: var(--ink); }
.picker button:disabled { cursor: default; }
.track li { position: relative; display: grid; padding: 0 0 10px 18px; font-size: 14px; }
.track li::before { content: ''; position: absolute; left: 0; top: 8px; width: 7px; height: 7px; border-radius: 50%; background: var(--line); }
.track li:first-child { font-weight: 500; }
.track li:first-child span:last-child { font-weight: 400; }
.track li:first-child::before { background: var(--ink); }
.track li:not(:last-child)::after { content: ''; position: absolute; left: 3px; top: 18px; bottom: -4px; width: 1px; background: var(--line); }
.cites { display: grid; gap: 6px; }
.cites details { font-size: 13.5px; }
summary { cursor: pointer; width: fit-content; color: var(--ai-ink); }
blockquote { margin: 6px 0 0; padding: 10px 14px; border-radius: 8px; background: var(--ai-wash); color: var(--ink); line-height: 1.7; }
blockquote strong { display: block; font-weight: 600; }
.box details[open] summary { margin-bottom: 8px; }
.chips { display: flex; flex-wrap: wrap; gap: 8px; }
.chip { padding: 5px 12px; border: 1px solid var(--line); border-radius: 999px; background: var(--surface); cursor: pointer; font-size: 14px; }
.chip:hover, .chip[aria-pressed='true'] { border-color: var(--ink); }
.chip[aria-pressed='true'] { background: var(--ink); color: #fff; }
form .btn { justify-self: start; }
</style>
