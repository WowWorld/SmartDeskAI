import { reactive } from 'vue'

export const toasts = reactive<{ id: number; text: string; bad: boolean }[]>([])
let next = 1

export function toast(text: string, bad = false) {
  const id = next++
  toasts.push({ id, text, bad })
  if (toasts.length > 2) toasts.shift() // 最多同时显示两条，避免遮挡内容
  setTimeout(() => {
    const index = toasts.findIndex((t) => t.id === id)
    if (index >= 0) toasts.splice(index, 1)
  }, bad ? 6000 : 3200)
}
