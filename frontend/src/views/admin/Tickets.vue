<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { api } from '../../api'
import Modal from '../../components/Modal.vue'
import TicketFilter from '../../components/TicketFilter.vue'
import TicketStatus from '../../components/TicketStatus.vue'
import TicketTable from '../../components/TicketTable.vue'
import TicketTimeline from '../../components/TicketTimeline.vue'
import type { StaffTicket } from '../../types'

const status = ref('')
const keyword = ref('')
const tickets = ref<StaffTicket[]>([])
const openNo = ref('')
const current = computed(() => tickets.value.find((t) => t.ticket_no === openNo.value))
watch([status, keyword], async () => { tickets.value = await api.get<StaffTicket[]>(`/admin/tickets?status=${status.value}&q=${encodeURIComponent(keyword.value)}`) }, { immediate: true })
</script>

<template>
  <div>
    <TicketFilter v-model:status="status" v-model:keyword="keyword" />
    <div class="panel"><TicketTable :tickets="tickets" :current="openNo" @open="(no) => (openNo = no)" /></div>
    <Modal v-if="current" :title="`工单 ${current.ticket_no}`" @close="openNo = ''">
      <TicketStatus :status="current.status" :label="current.status_label" />
      <p>订单 {{ current.order_id }}，{{ current.product_name }}。{{ current.reason }}</p>
      <RouterLink v-if="current.conversation_id" :to="`/admin/conversations/${current.conversation_id}`">查看关联会话（已脱敏）</RouterLink>
      <TicketTimeline :events="current.events" />
      <p class="small muted">工单由客服在工作台处理，管理员只查看。</p>
    </Modal>
  </div>
</template>
