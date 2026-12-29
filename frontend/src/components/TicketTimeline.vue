<script setup lang="ts">
import type { TicketEvent } from '../types'
import { formatTime } from '../util'
defineProps<{ events: TicketEvent[] }>()
</script>

<template>
  <ol>
    <li v-for="(e, i) in events" :key="i">
      <strong>{{ e.to_label }}</strong>
      <span class="muted small num">{{ formatTime(e.created_at) }}，{{ e.operator_name }}</span>
      <p v-if="e.note" class="small">{{ e.note }}</p>
    </li>
  </ol>
</template>

<style scoped>
li { position: relative; padding: 0 0 12px 18px; }
li::before { content: ''; position: absolute; left: 0; top: 8px; width: 7px; height: 7px; border-radius: 50%; background: var(--ink-3); }
li:not(:last-child)::after { content: ''; position: absolute; left: 3px; top: 18px; bottom: -4px; width: 1px; background: var(--line); }
li:last-child { padding-bottom: 0; }
li:last-child::before { background: var(--ink); }
strong { font-weight: 600; font-size: 14px; margin-right: 8px; }
</style>
