<script setup lang="ts">
import type { StaffTicket } from '../types'
import { formatTime } from '../util'
import TicketStatus from './TicketStatus.vue'
defineProps<{ tickets: StaffTicket[]; current?: string }>()
const emit = defineEmits<{ open: [no: string] }>()
</script>

<template>
  <div class="table-wrap">
    <table class="table">
      <thead><tr><th>工单号</th><th>订单</th><th>顾客</th><th>故障描述</th><th>状态</th><th>更新时间</th></tr></thead>
      <tbody>
        <tr v-for="t in tickets" :key="t.ticket_no" :class="{ on: t.ticket_no === current }">
          <td><button class="btn link num" type="button" @click="emit('open', t.ticket_no)">{{ t.ticket_no }}</button></td>
          <td>{{ t.order_id }}<br /><span class="muted small">{{ t.product_name }}</span></td>
          <td>{{ t.customer_name }}</td><td class="reason">{{ t.reason }}</td>
          <td><TicketStatus :status="t.status" :label="t.status_label" /></td><td class="num">{{ formatTime(t.updated_at) }}</td>
        </tr>
      </tbody>
    </table>
    <p v-if="!tickets.length" class="empty">没有符合条件的工单。</p>
  </div>
</template>

<style scoped>
.btn { padding: 0; min-height: 0; }
.on td { background: var(--mist); }
.reason { min-width: 140px; }
</style>
