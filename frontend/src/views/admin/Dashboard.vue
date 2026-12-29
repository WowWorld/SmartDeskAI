<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { api, messageOf } from '../../api'
import TrendChart from '../../components/TrendChart.vue'
import type { Dashboard } from '../../types'
import { beijingDay, percent, shortDay } from '../../util'

const day = ref(beijingDay(-1))
const data = ref<Dashboard>()
const error = ref('')
const s = computed(() => data.value?.summary)
const labels = computed(() => data.value?.trend.map((d) => shortDay(d.date)) ?? [])
const column = (key: 'conversations' | 'handoffs' | 'resolution_rate') => data.value?.trend.map((d) => d[key]) ?? []

watch(day, async (d) => {
  if (!d) return
  try { data.value = await api.get<Dashboard>(`/admin/dashboard?date=${d}`); error.value = '' } catch (e) { error.value = messageOf(e) }
}, { immediate: true })
</script>

<template>
  <div class="page">
    <div class="bar">
      <label class="field"><span>统计日期（北京时间）</span><input v-model="day" class="input" type="date" :max="beijingDay()" /></label>
      <button class="btn" type="button" :aria-pressed="day === beijingDay()" @click="day = beijingDay()">今天</button>
      <button class="btn" type="button" :aria-pressed="day === beijingDay(-1)" @click="day = beijingDay(-1)">昨天</button>
    </div>
    <p v-if="error" class="error-text">{{ error }}</p>
    <template v-if="data && s">
      <section class="panel top">
        <div class="rate">
          <p>AI 解决率</p>
          <strong :class="{ none: s.resolution_rate === null }">{{ percent(s.resolution_rate) }}</strong>
          <p class="small muted">{{ s.ended ? `${s.ended} 个已结束会话中，${s.ai_resolved} 个未转人工且顾客确认已解决` : '当天没有已结束的会话' }}</p>
        </div>
        <dl>
          <div><dt>独立咨询人数</dt><dd>{{ s.visitors }}</dd></div>
          <div><dt>会话量</dt><dd>{{ s.conversations }}</dd></div>
          <div><dt>转人工</dt><dd>{{ s.handoffs }}</dd></div>
          <div><dt>满意度</dt><dd>{{ s.rating_avg === null ? '暂无数据' : `${s.rating_avg} 分` }}</dd><span v-if="s.rating_count" class="small muted">{{ s.rating_count }} 人评分</span></div>
          <div><dt>未结工单（当前）</dt><dd>{{ data.open_tickets }}</dd></div>
        </dl>
      </section>
      <div class="charts">
        <section class="panel"><TrendChart title="近 14 天会话与转人工" :labels="labels" :series="[{ name: '会话量', color: 'var(--ai)', values: column('conversations') }, { name: '转人工', color: 'var(--human)', values: column('handoffs') }]" /></section>
        <section class="panel"><TrendChart title="近 14 天 AI 解决率" :labels="labels" :series="[{ name: 'AI 解决率', color: 'var(--ai)', values: column('resolution_rate') }]" :format="percent" :max="1" /></section>
      </div>
    </template>
  </div>
</template>

<style scoped>
.page { display: grid; gap: 16px; align-content: start; }
.bar { display: flex; align-items: end; gap: 8px; }
[aria-pressed='true'] { border-color: var(--ink); }
.top { display: grid; grid-template-columns: minmax(240px, 1fr) 2fr; gap: 28px; align-items: center; }
.rate strong { display: block; font-size: 56px; line-height: 1.15; font-weight: 600; letter-spacing: -0.02em; }
.rate strong.none { font-size: 30px; line-height: 2; color: var(--ink-3); letter-spacing: 0; }
dl { display: grid; grid-template-columns: repeat(auto-fill, minmax(150px, 1fr)); gap: 18px 24px; }
dt { font-size: 13.5px; color: var(--ink-3); }
dd { font-size: 24px; font-weight: 600; line-height: 1.4; white-space: nowrap; }
.charts { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(420px, 100%), 1fr)); gap: 16px; }
@media (max-width: 760px) { .top { grid-template-columns: 1fr; } }
</style>
