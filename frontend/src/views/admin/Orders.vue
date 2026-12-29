<script setup lang="ts">
import { ref, watch } from 'vue'
import { api, messageOf } from '../../api'
import Modal from '../../components/Modal.vue'
import { toast } from '../../toast'
import type { AdminOrder } from '../../types'
import { formatTime, yuan } from '../../util'

const STATUS = [['', '全部'], ['pending', '待发货'], ['shipping', '运输中'], ['signed', '已签收'], ['canceled', '已取消']]
const status = ref('')
const keyword = ref('')
const orders = ref<AdminOrder[]>([])
const current = ref<AdminOrder>()

async function load() { orders.value = await api.get<AdminOrder[]>(`/admin/orders?status=${status.value}&q=${encodeURIComponent(keyword.value)}`) }
watch([status, keyword], load, { immediate: true })
async function change(to: string) {
  try {
    const r = await api.patch<{ status_label: string }>(`/admin/orders/${current.value!.id}`, { status: to })
    toast(`模拟订单 ${current.value!.id} 已改为“${r.status_label}”`)
    current.value = undefined
    await load()
  } catch (e) { toast(messageOf(e), true) }
}
</script>

<template>
  <div>
    <div class="filter">
      <label class="field"><span>状态</span><select v-model="status" class="input"><option v-for="[v, l] in STATUS" :key="v" :value="v">{{ l }}</option></select></label>
      <label class="field"><span>订单编号</span><input v-model="keyword" class="input" type="search" placeholder="例如 A102" /></label>
    </div>
    <div class="panel table-wrap">
      <table class="table">
        <thead><tr><th>订单</th><th>商品</th><th>顾客</th><th class="right">金额</th><th>状态</th><th>更新时间</th><th>工单</th></tr></thead>
        <tbody>
          <tr v-for="o in orders" :key="o.id">
            <td><button class="btn link" type="button" @click="current = o">{{ o.id }}</button></td><td>{{ o.product_name }}</td><td>{{ o.customer_name }}</td><td class="right num">{{ yuan(o.amount_cents) }}</td>
            <td>{{ o.status_label }}</td><td class="num">{{ formatTime(o.updated_at) }}</td><td class="num">{{ o.ticket_no ?? '无' }}</td>
          </tr>
        </tbody>
      </table>
      <p v-if="!orders.length" class="empty">没有符合条件的订单。</p>
    </div>
    <Modal v-if="current" :title="`订单 ${current.id}`" @close="current = undefined">
      <p>{{ current.product_name }}，{{ current.carrier }} <span class="num">{{ current.tracking_no }}</span></p>
      <ol class="events"><li v-for="(e, i) in current.events" :key="i"><span class="num muted small">{{ formatTime(e.happened_at) }}</span> {{ e.description }}</li></ol>
      <p v-if="!current.events.length" class="muted small">没有物流记录。</p>
      <div class="sim">
        <h3>修改模拟订单状态</h3>
        <p class="small muted">用来演示“确认换货前订单状态变化”时，系统会停止提交并转人工。</p>
        <div><button v-for="[v, l] in STATUS.slice(1).filter(([v]) => v !== current!.status)" :key="v" class="btn small" type="button" @click="change(v!)">改为{{ l }}</button></div>
      </div>
    </Modal>
  </div>
</template>

<style scoped>
.filter { display: flex; flex-wrap: wrap; gap: 12px; margin-bottom: 14px; }
.field { width: 180px; }
td .btn { padding: 0; min-height: 0; }
.events { display: grid; gap: 4px; font-size: 14px; }
.sim { padding-top: 14px; border-top: 1px solid var(--line); display: grid; gap: 6px; }
.sim div { display: flex; flex-wrap: wrap; gap: 6px; }
</style>
