<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import { ApiError, api, messageOf } from '../api'
import type { ExchangeConfirmCard, ExchangeRequest } from '../types'
import { formatTime } from '../util'

const props = defineProps<{ card: ExchangeConfirmCard; request?: ExchangeRequest; interactive: boolean }>()
const emit = defineEmits<{ refresh: []; handoff: [reason: string, needs: string] }>()

const CONFIRM_TIMEOUT = 5000
type Phase = 'idle' | 'submitting' | 'verifying' | 'unknown'
const phase = ref<Phase>('idle')
const error = ref('')
const path = `/customer/exchange-requests/${props.card.request_id}`

const root = ref<HTMLElement>()
const status = computed(() => props.request?.status ?? 'canceled')
const pending = computed(() => status.value === 'awaiting_confirm' || status.value === 'processing')
const verifying = computed(() => phase.value === 'verifying' || phase.value === 'unknown' || (phase.value === 'idle' && status.value === 'processing'))
const result = computed(() => {
  if (pending.value) return ''
  return { submitted: `已提交，工单号 ${props.request?.ticket_no ?? ''}`, canceled: '已取消，没有创建工单', conflict: '已停止自动提交，转人工处理', expired: '确认已超时，请重新申请' }[status.value as 'submitted'] ?? ''
})

// 卡片展开后保持在可见范围内
watch([phase, verifying], async () => { await nextTick(); root.value?.scrollIntoView({ block: 'nearest', behavior: 'smooth' }) })

async function confirm() {
  if (phase.value === 'submitting') return
  phase.value = 'submitting'
  error.value = ''
  try {
    await api.post(`${path}/confirm`, {}, CONFIRM_TIMEOUT)
    phase.value = 'idle'
  } catch (e) {
    if (e instanceof ApiError && e.uncertain) return verify()
    phase.value = 'idle'
    error.value = messageOf(e)
  }
  emit('refresh')
}

/** 超时后只按原请求编号回查，不新建申请。 */
async function verify() {
  phase.value = 'verifying'
  for (let attempt = 0; attempt < 3; attempt++) {
    await new Promise((r) => setTimeout(r, 1200))
    try {
      const found = await api.get<ExchangeRequest>(path)
      if (found.status !== 'processing' && found.status !== 'awaiting_confirm') {
        phase.value = 'idle'
        emit('refresh')
        return
      }
    } catch { /* 继续重试 */ }
  }
  phase.value = 'unknown'
  emit('refresh')
}

async function cancel() {
  error.value = ''
  try { await api.post(`${path}/cancel`) } catch (e) { error.value = messageOf(e) }
  emit('refresh')
}
</script>

<template>
  <section ref="root" class="confirm" :class="{ settled: !pending }" aria-label="换货申请确认">
    <h3>确认换货申请</h3>
    <dl>
      <div><dt>订单</dt><dd>{{ card.order_id }}，{{ card.product_name }}</dd></div>
      <div><dt>签收</dt><dd class="num">{{ formatTime(card.signed_at) }}，已过 {{ card.signed_days }} 天，期限 {{ card.exchange_days }} 天</dd></div>
      <div><dt>故障</dt><dd>{{ card.reason }}</dd></div>
      <div><dt>依据</dt><dd>{{ card.policy_ref }}</dd></div>
    </dl>
    <p v-if="error" class="error-text" role="alert">{{ error }}</p>
    <p v-if="result" class="result">{{ result }}</p>
    <template v-else-if="interactive">
      <div v-if="verifying" class="verify" role="status">
        <strong>等待核实</strong>
        <p class="small">{{ phase === 'verifying' ? '提交超时，正在按请求编号核对结果。请不要重新申请。' : '暂时无法确定是否已提交。用原编号重新核实不会产生第二张工单。' }}</p>
        <p class="small muted num">请求编号 {{ card.request_id }}</p>
        <div v-if="phase !== 'verifying'" class="actions">
          <button class="btn primary" type="button" @click="confirm">重新核实</button>
          <button class="btn" type="button" @click="emit('handoff', '换货申请提交结果不明', `请核实请求 ${card.request_id} 是否已建单`)">转人工客服</button>
        </div>
      </div>
      <div v-else class="actions">
        <button class="btn primary" type="button" :disabled="phase === 'submitting'" @click="confirm">{{ phase === 'submitting' ? '正在提交' : '确认提交' }}</button>
        <button class="btn" type="button" :disabled="phase === 'submitting'" @click="cancel">取消</button>
      </div>
    </template>
    <p v-else class="result">等待顾客确认</p>
  </section>
</template>

<style scoped>
.confirm { display: grid; gap: 12px; padding: 14px 16px; border: 1.5px solid var(--ink); border-radius: 12px; background: var(--surface); }
.confirm.settled { border: 1px solid var(--line); }
dl { display: grid; gap: 6px; font-size: 14px; }
dl div { display: grid; grid-template-columns: 40px 1fr; gap: 10px; }
dt { color: var(--ink-3); }
dd { overflow-wrap: anywhere; }
.actions { display: flex; flex-wrap: wrap; gap: 8px; }
.result { font-size: 14px; color: var(--ink-2); padding-top: 10px; border-top: 1px solid var(--line-soft); }
.verify { display: grid; gap: 6px; padding: 10px 12px; border-radius: 8px; background: var(--mist); }
.verify .actions { margin-top: 4px; }
</style>
