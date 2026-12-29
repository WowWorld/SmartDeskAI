<script setup lang="ts">
import { session } from '../session'
</script>

<template>
  <span v-if="session.meta" class="mode" :title="session.meta.mode === 'offline' ? '商品、订单与物流均为虚构，回答来自本地规则' : '商品、订单与物流均为虚构，回答由真实模型生成'">
    {{ session.meta.mode_label }}
  </span>
</template>

<style scoped>
.mode { display: inline-block; padding: 2px 10px; border: 1px dashed var(--ink-3); border-radius: 5px; font-size: 12.5px; line-height: 20px; color: var(--ink-2); background: var(--surface); white-space: nowrap; }
</style>
