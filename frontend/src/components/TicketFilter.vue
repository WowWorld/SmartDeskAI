<script setup lang="ts">
const status = defineModel<string>('status', { required: true })
const keyword = defineModel<string>('keyword', { required: true })
const OPTIONS = [['', '全部'], ['open', '未结'], ['pending', '待处理'], ['processing', '处理中'], ['done', '已完成'], ['closed', '已关闭']]
</script>

<template>
  <div class="filter">
    <label class="field"><span>状态</span><select v-model="status" class="input"><option v-for="[v, l] in OPTIONS" :key="v" :value="v">{{ l }}</option></select></label>
    <label class="field"><span>工单号或订单号</span><input v-model="keyword" class="input" type="search" placeholder="例如 A102" /></label>
  </div>
</template>

<style scoped>
.filter { display: flex; flex-wrap: wrap; gap: 12px; margin-bottom: 14px; }
.field { width: 180px; }
</style>
