<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api, messageOf } from '../../api'
import MessageList from '../../components/MessageList.vue'
import type { DeskDetail } from '../../types'
import { formatTime } from '../../util'

const route = useRoute()
const router = useRouter()
const detail = ref<DeskDetail>()
const error = ref('')
onMounted(async () => { try { detail.value = await api.get<DeskDetail>(`/admin/conversations/${route.params.id}`) } catch (e) { error.value = messageOf(e) } })
</script>

<template>
  <div class="page">
    <button class="btn" type="button" @click="router.back()">返回</button>
    <p v-if="error" class="error-text">{{ error }}</p>
    <div v-if="detail" class="panel">
      <header>
        <h2>{{ detail.conversation.customer_name }}，会话 #{{ detail.conversation.id }}</h2>
        <p class="small muted num">
          {{ formatTime(detail.conversation.created_at) }}开始，{{ detail.conversation.state_label }}<template v-if="detail.conversation.rating">，评分 {{ detail.conversation.rating }} 分</template><template v-if="detail.conversation.resolved !== null">，顾客确认{{ detail.conversation.resolved ? '已解决' : '未解决' }}</template>
        </p>
        <p v-if="detail.conversation.handoff_reason" class="small">转人工原因：{{ detail.conversation.handoff_reason }}</p>
        <p class="small muted">联系方式与凭据已脱敏。</p>
      </header>
      <MessageList :messages="detail.messages" :live="detail" perspective="staff" />
    </div>
  </div>
</template>

<style scoped>
.page { display: grid; gap: 14px; justify-items: start; align-content: start; max-width: 760px; }
.panel { width: 100%; }
header { padding-bottom: 12px; border-bottom: 1px solid var(--line-soft); }
</style>
