<script setup lang="ts">
import { onMounted, ref } from 'vue'

defineProps<{ title: string; wide?: boolean }>()
const emit = defineEmits<{ close: [] }>()
const dialog = ref<HTMLDialogElement>()
onMounted(() => dialog.value?.showModal())
</script>

<template>
  <dialog ref="dialog" :class="{ wide }" @close="emit('close')" @click.self="dialog?.close()">
    <div class="body">
      <header>
        <h2>{{ title }}</h2>
        <button class="btn link" type="button" @click="dialog?.close()">关闭</button>
      </header>
      <slot />
    </div>
  </dialog>
</template>

<style scoped>
dialog { width: min(480px, calc(100vw - 32px)); max-height: calc(100dvh - 48px); padding: 0; border: 0; border-radius: 14px; color: inherit; background: var(--surface); }
dialog.wide { width: min(760px, calc(100vw - 32px)); }
dialog::backdrop { background: rgb(18 40 42 / 45%); }
.body { padding: 18px 20px 20px; display: grid; gap: 14px; }
header { display: flex; align-items: center; justify-content: space-between; }
</style>
