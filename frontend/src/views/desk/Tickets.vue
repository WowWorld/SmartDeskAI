<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { api, messageOf } from '../../api'
import Modal from '../../components/Modal.vue'
import TicketFilter from '../../components/TicketFilter.vue'
import TicketStatus from '../../components/TicketStatus.vue'
import TicketTable from '../../components/TicketTable.vue'
import TicketTimeline from '../../components/TicketTimeline.vue'
import { toast } from '../../toast'
import type { StaffTicket, TicketStatus as Status } from '../../types'
import { usePolling } from '../../util'

const route = useRoute()
const status = ref('')
const keyword = ref('')
const tickets = ref<StaffTicket[]>([])
const openNo = ref<string>((route.query.no as string) ?? '')
const note = ref('')
const busy = ref(false)
const current = computed(() => tickets.value.find((t) => t.ticket_no === openNo.value))
const LABEL: Partial<Record<Status, string>> = { processing: '开始处理', done: '标记完成', closed: '关闭工单' }

const load = async () => { tickets.value = await api.get<StaffTicket[]>(`/desk/tickets?status=${status.value}&q=${encodeURIComponent(keyword.value)}`) }
usePolling(load, 4000)
watch([status, keyword], load)

async function move(to: Status) {
  if (to === 'closed' && !note.value.trim()) return toast('关闭工单需要填写原因', true)
  busy.value = true
  try {
    const next = await api.post<StaffTicket>(`/desk/tickets/${openNo.value}/transition`, { to, note: note.value })
    note.value = ''
    toast(`工单已更新为“${next.status_label}”`)
    status.value = ''
    await load()
  } catch (e) { toast(messageOf(e), true) } finally { busy.value = false }
}
</script>

<template>
  <div>
    <TicketFilter v-model:status="status" v-model:keyword="keyword" />
    <div class="panel"><TicketTable :tickets="tickets" :current="openNo" @open="(no) => { openNo = no; note = '' }" /></div>

    <Modal v-if="current" :title="`工单 ${current.ticket_no}`" @close="openNo = ''">
      <dl>
        <div><dt>状态</dt><dd><TicketStatus :status="current.status" :label="current.status_label" /></dd></div>
        <div><dt>顾客</dt><dd>{{ current.customer_name }}</dd></div>
        <div><dt>订单</dt><dd>{{ current.order_id }}，{{ current.product_name }}</dd></div>
        <div><dt>故障</dt><dd>{{ current.reason }}</dd></div>
        <div><dt>依据</dt><dd>{{ current.policy_ref }}</dd></div>
        <div v-if="current.conversation_id"><dt>会话</dt><dd><RouterLink :to="`/desk?id=${current.conversation_id}`">查看关联会话</RouterLink></dd></div>
      </dl>
      <div><h3 class="log">处理记录</h3><TicketTimeline :events="current.events" /></div>
      <form v-if="current.next.length" @submit.prevent>
        <label class="field"><span>说明（顾客可见，关闭时必填）</span><textarea v-model="note" class="input" rows="2" maxlength="300" /></label>
        <div class="acts">
          <button v-for="to in [...current.next].reverse()" :key="to" type="button" class="btn" :class="to === 'closed' ? 'danger' : 'primary'" :disabled="busy" @click="move(to)">{{ LABEL[to] }}</button>
        </div>
      </form>
    </Modal>
  </div>
</template>

<style scoped>
dl { display: grid; gap: 6px; }
dl div { display: grid; grid-template-columns: 48px 1fr; }
dt { color: var(--ink-3); }
.log { margin-bottom: 8px; }
form { display: grid; gap: 10px; }
.acts { display: flex; gap: 8px; }
</style>
