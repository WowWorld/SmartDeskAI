<script setup lang="ts">
import { ref, watch } from 'vue'
import { api } from '../../api'
import type { ToolLog } from '../../types'
import { formatTime, usePolling } from '../../util'

const TOOL: Record<string, string> = { search_products: '查询商品', list_orders: '列出订单', get_logistics: '查询物流', search_policy: '检索政策', check_exchange: '核对换货资格', start_exchange: '生成确认卡', list_tickets: '查询工单', llm_chat: '调用模型', dify_answer: '调用 Dify', connection_test: '连接测试', bot_error: '处理出错' }
const failed = ref(false)
const tool = ref('')
const logs = ref<ToolLog[]>()
const load = async () => { logs.value = await api.get<ToolLog[]>(`/admin/logs?only_failed=${failed.value}&tool=${tool.value}`) }
usePolling(load, 5000)
watch([failed, tool], load)
const tokens = (l: ToolLog) => { const n = l.usage?.total_tokens; return typeof n === 'number' ? `${n} tokens` : '无' }
</script>

<template>
  <div>
    <div class="filter">
      <label class="field"><span>工具</span><select v-model="tool" class="input"><option value="">全部</option><option v-for="(l, k) in TOOL" :key="k" :value="k">{{ l }}</option></select></label>
      <label class="check"><input v-model="failed" type="checkbox" /> 只看失败</label>
    </div>
    <div class="panel table-wrap">
      <table class="table">
        <thead><tr><th>时间</th><th>请求编号</th><th>工具</th><th>结果</th><th class="right">耗时</th><th>用量</th><th>会话</th></tr></thead>
        <tbody>
          <tr v-for="l in logs" :key="l.id">
            <td class="num nowrap">{{ formatTime(l.created_at) }}</td><td class="num small">{{ l.request_id }}</td><td class="nowrap">{{ TOOL[l.tool] ?? l.tool }}<br /><span class="muted small">{{ l.mode === 'live' ? '真实 AI' : '离线' }}</span></td>
            <td><span class="tag" :class="{ bad: !l.success }">{{ l.success ? '成功' : '失败' }}</span> <span class="small">{{ l.detail }}</span></td>
            <td class="right num nowrap">{{ l.duration_ms }} 毫秒</td><td class="small nowrap">{{ tokens(l) }}</td><td><RouterLink v-if="l.conversation_id" class="num" :to="`/admin/conversations/${l.conversation_id}`">#{{ l.conversation_id }}</RouterLink></td>
          </tr>
        </tbody>
      </table>
      <p v-if="logs && !logs.length" class="empty">{{ failed ? '没有失败的调用。' : '还没有调用记录。顾客发送消息后会出现在这里。' }}</p>
    </div>
    <p class="small muted note">日志写入前已抹去手机号、邮箱、证件号与密钥。</p>
  </div>
</template>

<style scoped>
.filter { display: flex; align-items: end; gap: 18px; margin-bottom: 14px; }
.field { width: 180px; }
.check { padding-bottom: 6px; }
.nowrap { white-space: nowrap; }
.note { margin-top: 10px; }
</style>
