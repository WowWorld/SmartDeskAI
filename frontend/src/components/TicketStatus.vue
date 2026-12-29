<script setup lang="ts">
import type { TicketStatus } from '../types'
defineProps<{ status: TicketStatus; label: string }>()
</script>

<template>
  <span class="status" :class="status"><i aria-hidden="true" />{{ label }}</span>
</template>

<style scoped>
.status { display: inline-flex; align-items: center; gap: 6px; font-size: 13.5px; font-weight: 500; white-space: nowrap; }
i { width: 9px; height: 9px; border-radius: 50%; border: 2px solid var(--ink-3); }
.processing i { border-color: var(--human); background: linear-gradient(90deg, var(--human) 50%, transparent 50%); }
.done i { border-color: var(--ink); background: var(--ink); }
.closed { color: var(--ink-3); }
.closed i { border-radius: 2px; height: 2px; border-width: 1px; }
</style>
