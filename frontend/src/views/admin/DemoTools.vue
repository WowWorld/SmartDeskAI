<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { api, messageOf } from '../../api'
import Modal from '../../components/Modal.vue'
import { session } from '../../session'
import { toast } from '../../toast'

interface Faults { ticket_submit: 'none' | 'after_write' | 'before_write'; order_query: boolean; report: boolean }
const router = useRouter()
const faults = ref<Faults>()
const asking = ref(false)
const word = ref('')
const busy = ref(false)
onMounted(async () => { faults.value = await api.get<Faults>('/admin/faults') })

async function save() {
  try { faults.value = await api.put<Faults>('/admin/faults', faults.value); toast('已设置，触发一次后自动恢复正常') } catch (e) { toast(messageOf(e), true); faults.value = await api.get<Faults>('/admin/faults') }
}
async function reset() {
  busy.value = true
  try {
    const r = await api.post<{ message: string }>('/admin/reset', { confirm: word.value })
    session.staff = session.customer = null
    toast(r.message)
    await router.push('/')
  } catch (e) { toast(messageOf(e), true) } finally { busy.value = false }
}
</script>

<template>
  <div class="page">
    <section v-if="faults" class="panel">
      <h2>故障模拟</h2>
      <p class="small muted">只在离线演示模式可用。每个故障触发一次后自动恢复，方便演示“失败后重试成功”。</p>
      <fieldset @change="save">
        <legend>提交换货工单时</legend>
        <label><input v-model="faults.ticket_submit" type="radio" value="none" /> 正常</label>
        <label><input v-model="faults.ticket_submit" type="radio" value="after_write" /> 工单已写入，但响应超时</label>
        <label><input v-model="faults.ticket_submit" type="radio" value="before_write" /> 工单未写入，响应超时</label>
      </fieldset>
      <fieldset @change="save">
        <legend>其他</legend>
        <label><input v-model="faults.order_query" type="checkbox" /> 下一次物流查询失败</label>
        <label><input v-model="faults.report" type="checkbox" /> 下一次生成日报失败</label>
      </fieldset>
    </section>
    <section class="panel">
      <h2>重置演示数据</h2>
      <p class="small">清空所有会话、工单、日志、日报，以及对商品、知识库和智能体配置的修改，恢复到基准数据。此操作不能撤销。</p>
      <button class="btn danger" type="button" @click="asking = true">重置演示数据</button>
    </section>
    <Modal v-if="asking" title="确认重置演示数据" @close="asking = false; word = ''">
      <form @submit.prevent="reset">
        <label class="field"><span>输入“重置”两个字继续</span><input v-model="word" class="input" autocomplete="off" /></label>
        <button class="btn danger primary" type="submit" :disabled="word !== '重置' || busy">{{ busy ? '正在重置' : '重置演示数据' }}</button>
      </form>
    </Modal>
  </div>
</template>

<style scoped>
.page { display: grid; gap: 16px; max-width: 720px; align-content: start; }
.panel { display: grid; gap: 12px; justify-items: start; }
fieldset { border: 0; padding: 0; margin: 0; display: grid; gap: 6px; }
legend { font-weight: 500; padding: 0 0 6px; }
input { accent-color: var(--ink); }
form { display: grid; gap: 12px; }
form .btn { justify-self: start; }
</style>
