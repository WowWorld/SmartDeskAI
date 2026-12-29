<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'

export interface Series { name: string; color: string; values: (number | null)[] }
const props = withDefaults(defineProps<{ title: string; labels: string[]; series: Series[]; format?: (v: number | null) => string; max?: number }>(), { format: (v: number | null) => (v === null ? '暂无数据' : String(v)), max: undefined })

const H = 200
const PAD = { top: 14, right: 16, bottom: 26, left: 40 }
const width = ref(600)
const root = ref<HTMLElement>()
const hover = ref<number | null>(null)
const table = ref(false)
let observer: ResizeObserver
onMounted(() => { observer = new ResizeObserver(([e]) => { width.value = Math.max(280, e!.contentRect.width) }); observer.observe(root.value!) })
onBeforeUnmount(() => observer.disconnect())

const top = computed(() => {
  if (props.max) return props.max
  const peak = Math.max(1, ...props.series.flatMap((s) => s.values.map((v) => v ?? 0)))
  const step = [1, 2, 5, 10, 20, 50, 100, 200, 500, 1000].find((s) => peak / s <= 4) ?? 5000
  return Math.ceil(peak / step) * step
})
const ticks = computed(() => { const n = props.max ? 4 : Math.min(4, top.value); return Array.from({ length: n + 1 }, (_, i) => (top.value / n) * i).filter((t) => props.max || Number.isInteger(t)) })
const x = (i: number) => PAD.left + ((width.value - PAD.left - PAD.right) * i) / Math.max(1, props.labels.length - 1)
const y = (v: number) => PAD.top + (H - PAD.top - PAD.bottom) * (1 - v / top.value)
const every = computed(() => Math.ceil(props.labels.length / Math.max(3, Math.floor(width.value / 64))))

/** 没有数据的日期断开，不补零也不连线 */
function path(values: (number | null)[]) {
  let d = ''
  let pen = false
  values.forEach((v, i) => { if (v === null) { pen = false; return } d += `${pen ? 'L' : 'M'}${x(i).toFixed(1)},${y(v).toFixed(1)}`; pen = true })
  return d
}
function move(e: PointerEvent) {
  const rect = (e.currentTarget as Element).getBoundingClientRect()
  const ratio = (e.clientX - rect.left - PAD.left) / (rect.width - PAD.left - PAD.right)
  hover.value = Math.min(props.labels.length - 1, Math.max(0, Math.round(ratio * (props.labels.length - 1))))
}
function key(e: KeyboardEvent) {
  const step = { ArrowLeft: -1, ArrowRight: 1 }[e.key]
  if (step) { e.preventDefault(); hover.value = Math.min(props.labels.length - 1, Math.max(0, (hover.value ?? props.labels.length) + step)) }
}
</script>

<template>
  <figure>
    <figcaption>
      <h2>{{ title }}</h2>
      <ul v-if="series.length > 1" class="legend"><li v-for="s in series" :key="s.name"><i :style="{ background: s.color }" />{{ s.name }}</li></ul>
      <button class="btn link small" type="button" @click="table = !table">{{ table ? '看图表' : '看数据表' }}</button>
    </figcaption>
    <div ref="root" class="plot">
      <div v-if="table" class="table-wrap">
        <table class="table num">
          <thead><tr><th>日期</th><th v-for="s in series" :key="s.name" class="right">{{ s.name }}</th></tr></thead>
          <tbody><tr v-for="(l, i) in labels" :key="l"><td>{{ l }}</td><td v-for="s in series" :key="s.name" class="right">{{ format(s.values[i]!) }}</td></tr></tbody>
        </table>
      </div>
      <template v-else>
        <svg :viewBox="`0 0 ${width} ${H}`" :width="width" :height="H" tabindex="0" role="img" :aria-label="`${title}，左右方向键查看每日数值`" @pointermove="move" @pointerleave="hover = null" @keydown="key" @blur="hover = null">
          <g v-for="t in ticks" :key="t"><line :x1="PAD.left" :x2="width - PAD.right" :y1="y(t)" :y2="y(t)" stroke="var(--line-soft)" /><text :x="PAD.left - 8" :y="y(t) + 4" text-anchor="end">{{ format(t) }}</text></g>
          <template v-for="(l, i) in labels" :key="l"><text v-if="(labels.length - 1 - i) % every === 0" :x="x(i)" :y="H - 6" text-anchor="middle">{{ l }}</text></template>
          <line v-if="hover !== null" :x1="x(hover)" :x2="x(hover)" :y1="PAD.top" :y2="H - PAD.bottom" stroke="var(--ink-3)" />
          <g v-for="s in series" :key="s.name">
            <path :d="path(s.values)" fill="none" :stroke="s.color" stroke-width="2" stroke-linejoin="round" stroke-linecap="round" />
            <template v-for="(v, i) in s.values" :key="i"><circle v-if="v !== null && (i === hover || i === labels.length - 1 || (s.values[i - 1] == null && s.values[i + 1] == null))" :cx="x(i)" :cy="y(v)" r="4.5" :fill="s.color" stroke="var(--surface)" stroke-width="2" /></template>
          </g>
        </svg>
        <div v-if="hover !== null" class="tip" :style="{ left: `${Math.min(width - 150, x(hover) + 10)}px` }">
          <strong class="num">{{ labels[hover] }}</strong>
          <p v-for="s in series" :key="s.name"><i :style="{ background: s.color }" />{{ s.name }}<b class="num">{{ format(s.values[hover]!) }}</b></p>
        </div>
      </template>
    </div>
  </figure>
</template>

<style scoped>
figcaption { display: flex; align-items: center; gap: 16px; flex-wrap: wrap; margin-bottom: 8px; }
figcaption .btn { margin-left: auto; }
.legend { display: flex; gap: 14px; font-size: 13px; color: var(--ink-2); }
i { display: inline-block; width: 14px; height: 3px; border-radius: 2px; margin-right: 6px; vertical-align: middle; }
.plot { position: relative; }
svg { display: block; max-width: 100%; }
text { font-size: 12px; fill: var(--ink-3); font-variant-numeric: tabular-nums; }
.tip { position: absolute; top: 6px; min-width: 140px; padding: 8px 12px; border: 1px solid var(--line); border-radius: 8px; background: var(--surface); font-size: 13px; pointer-events: none; }
.tip p { display: flex; align-items: center; gap: 0; }
.tip b { margin-left: auto; padding-left: 12px; font-weight: 600; }
</style>
