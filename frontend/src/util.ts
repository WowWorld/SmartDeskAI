import { onBeforeUnmount, onMounted } from 'vue'

const CN = { timeZone: 'Asia/Shanghai' } as const
const dateTime = new Intl.DateTimeFormat('zh-CN', { ...CN, month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit', hour12: false })
const clock = new Intl.DateTimeFormat('zh-CN', { ...CN, hour: '2-digit', minute: '2-digit', hour12: false })
const isoDay = new Intl.DateTimeFormat('en-CA', CN)

export const yuan = (cents: number) => `¥${(cents / 100).toFixed(2).replace(/\.?0+$/, '')}`
export const formatTime = (iso: string) => dateTime.format(new Date(iso))
export const formatClock = (iso: string) => clock.format(new Date(iso))
export const beijingDay = (offset = 0) => isoDay.format(new Date(Date.now() + offset * 86_400_000))
export const percent = (value: number | null) => (value === null ? '暂无数据' : `${(value * 100).toFixed(1).replace(/\.0$/, '')}%`)
export const shortDay = (day: string) => `${Number(day.slice(5, 7))}/${Number(day.slice(8, 10))}`

/** 定时刷新。页面切到后台时暂停，上一次没完成时不重叠发起。 */
export function usePolling(task: () => Promise<unknown>, interval: number) {
  let timer = 0
  let alive = true
  const loop = async () => {
    if (!document.hidden) await task().catch(() => undefined)
    if (alive) timer = window.setTimeout(loop, interval)
  }
  onMounted(loop)
  onBeforeUnmount(() => { alive = false; clearTimeout(timer) })
}
