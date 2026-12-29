<script setup lang="ts">
import { toasts } from './toast'
</script>

<template>
  <RouterView />
  <div class="toasts" role="status" aria-live="polite">
    <p v-for="t in toasts" :key="t.id" :class="{ bad: t.bad }">{{ t.text }}</p>
  </div>
</template>

<style scoped>
.toasts { position: fixed; z-index: 50; left: 50%; bottom: max(24px, env(safe-area-inset-bottom)); transform: translateX(-50%); display: grid; gap: 8px; width: max-content; max-width: calc(100vw - 32px); pointer-events: none; }
.toasts p { padding: 10px 16px; border-radius: 8px; background: var(--ink); color: #fff; font-size: 14px; }
.toasts p.bad { background: var(--bad); }
</style>
