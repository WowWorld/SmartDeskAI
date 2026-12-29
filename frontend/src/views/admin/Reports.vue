<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { api, messageOf } from '../../api'
import { toast } from '../../toast'
import type { Report, ReportList } from '../../types'
import { beijingDay, formatTime, percent } from '../../util'

const SOURCE: Record<string, string> = { seed: '样本', manual: '手动', n8n: 'n8n' }
const list = ref<ReportList>()
const report = ref<Report>()
const day = ref(beijingDay(-1))
const busy = ref(false)

async function open(d: string) { report.value = await api.get<Report>(`/admin/reports/${d}`) }
async function load() {
  list.value = await api.get<ReportList>('/admin/reports')
  if (!report.value && list.value.reports[0]) await open(list.value.reports[0].report_date)
}
async function run(d = day.value) {
  busy.value = true
  try {
    report.value = await api.post<Report>('/admin/reports/run', { date: d })
    toast(report.value.revision > 1 ? `已更新 ${d} 的日报，仍只有一份` : `已生成 ${d} 的日报`)
  } catch (e) { toast(messageOf(e), true) } finally { busy.value = false; await load() }
}
onMounted(load)
</script>

<template>
  <div class="page">
    <div class="side">
      <section class="panel">
        <form @submit.prevent="run()">
          <label class="field"><span>汇总日期</span><input v-model="day" class="input" type="date" :max="beijingDay(-1)" /></label>
          <button class="btn primary" type="submit" :disabled="busy">{{ busy ? '正在生成' : '生成日报' }}</button>
        </form>
        <p class="small muted">n8n 每天 09:00 自动汇总前一天。这里可以手动生成或重跑。</p>
      </section>
      <section class="panel">
        <h2>日报</h2>
        <ul class="days">
          <li v-for="r in list?.reports" :key="r.report_date">
            <button type="button" :aria-pressed="report?.report_date === r.report_date" @click="open(r.report_date)"><b class="num">{{ r.report_date }}</b><span class="small muted">{{ r.stats.conversations }} 个会话，{{ SOURCE[r.source] ?? r.source }}</span></button>
          </li>
        </ul>
        <p v-if="list && !list.reports.length" class="muted small">还没有日报。</p>
      </section>
      <section class="panel">
        <h2>运行记录</h2>
        <ul class="runs">
          <li v-for="r in list?.runs.slice(0, 10)" :key="r.id">
            <p><span class="tag" :class="{ bad: !r.success }">{{ r.success ? '成功' : '失败' }}</span> <span class="num">{{ r.report_date }}</span></p>
            <p class="small muted num">{{ formatTime(r.started_at) }}，{{ SOURCE[r.source] ?? r.source }}</p>
            <template v-if="!r.success"><p class="small error-text">{{ r.error }}</p><button class="btn small" type="button" :disabled="busy" @click="run(r.report_date)">重跑</button></template>
          </li>
        </ul>
      </section>
    </div>

    <article v-if="report" class="panel report">
      <header><h2 class="num">{{ report.report_date }} 经营日报</h2><p class="small muted num">{{ formatTime(report.generated_at) }}生成，来源：{{ SOURCE[report.source] ?? report.source }}，第 {{ report.revision }} 次写入</p></header>
      <dl>
        <div><dt>咨询人数</dt><dd>{{ report.content.stats.visitors }}</dd></div><div><dt>会话量</dt><dd>{{ report.content.stats.conversations }}</dd></div>
        <div><dt>转人工</dt><dd>{{ report.content.stats.handoffs }}</dd></div><div><dt>AI 解决率</dt><dd>{{ percent(report.content.stats.resolution_rate) }}</dd></div>
      </dl>
      <section>
        <h3>高频问题</h3>
        <p v-if="!report.content.top_questions.length" class="muted small">当天没有咨询。</p>
        <ul class="rows"><li v-for="q in report.content.top_questions" :key="q.topic"><b>{{ q.topic }}</b><span class="num">{{ q.count }} 次</span>
          <div><p v-for="e in q.examples" :key="e" class="small">{{ e }}</p><p class="small">会话：<RouterLink v-for="id in q.conversation_ids" :key="id" class="ref num" :to="`/admin/conversations/${id}`">#{{ id }}</RouterLink></p></div></li></ul>
      </section>
      <section>
        <h3>潜在投诉</h3>
        <p v-if="!report.content.complaints.length" class="muted small">当天没有发现投诉风险。</p>
        <ul class="rows"><li v-for="c in report.content.complaints" :key="c.conversation_id"><b>{{ c.reason }}</b><RouterLink class="num" :to="`/admin/conversations/${c.conversation_id}`">#{{ c.conversation_id }}</RouterLink><p class="small">{{ c.excerpt }}</p></li></ul>
      </section>
      <section>
        <h3>待跟进工单</h3>
        <p v-if="!report.content.open_tickets.length" class="muted small">没有待跟进的工单。</p>
        <ul class="rows"><li v-for="t in report.content.open_tickets" :key="t.ticket_no"><b class="num">{{ t.ticket_no }}</b><span>{{ t.status_label }}</span><p class="small">订单 {{ t.order_id }}，{{ t.reason }}</p></li></ul>
      </section>
    </article>
  </div>
</template>

<style scoped>
.page { display: grid; grid-template-columns: 270px minmax(0, 1fr); gap: 16px; align-items: start; }
.side { display: grid; gap: 16px; }
form { display: grid; gap: 10px; margin-bottom: 10px; }
.days button { width: 100%; display: grid; text-align: left; border: 0; background: none; padding: 7px 10px; margin: 0 -10px; border-radius: 7px; cursor: pointer; }
.days b { font-weight: 500; }
.days [aria-pressed='true'] { background: var(--mist); }
.runs li { padding: 9px 0; border-top: 1px solid var(--line-soft); display: grid; gap: 3px; justify-items: start; }
.report { display: grid; gap: 24px; }
dl { display: flex; flex-wrap: wrap; gap: 16px 40px; }
dt { font-size: 13px; color: var(--ink-3); }
dd { font-size: 24px; font-weight: 600; }
h3 { margin-bottom: 4px; }
.rows li { display: grid; grid-template-columns: 1fr auto; gap: 2px 16px; padding: 10px 0; border-top: 1px solid var(--line-soft); }
.rows b { font-weight: 500; }
.rows p, .rows div { grid-column: 1; color: var(--ink-2); }
.ref { margin-right: 8px; }
@media (max-width: 860px) { .page { grid-template-columns: 1fr; } .report { order: -1; } }
</style>
