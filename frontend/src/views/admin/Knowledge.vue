<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { api, messageOf } from '../../api'
import Modal from '../../components/Modal.vue'
import { toast } from '../../toast'
import type { KbDoc } from '../../types'

const TYPES = [['after_sales', '售后政策'], ['logistics', '物流说明'], ['warranty', '保修政策'], ['faq', '使用帮助'], ['other', '其他']]
const PUBLISH = { draft: '草稿', published: '已发布', disabled: '已停用' }
interface Hit { id: number; name: string; version: string; seq: number; heading: string; content: string; score: number; coverage: number; used: boolean }
const docs = ref<KbDoc[]>([])
const preview = ref<KbDoc>()
const uploading = ref(false)
const busy = ref(false)
const file = ref<File>()
const form = reactive({ name: '', version: '', doc_type: 'after_sales', effective_from: '', effective_to: '' })
const query = ref('')
const result = ref<{ answerable: boolean; threshold: number; hits: Hit[] }>()

const load = async () => { docs.value = await api.get<KbDoc[]>('/admin/documents') }
onMounted(load)
async function run(task: () => Promise<unknown>, done: string) {
  busy.value = true
  try { await task(); toast(done); await load() } catch (e) { toast(messageOf(e), true) } finally { busy.value = false }
}
const open = async (d: KbDoc) => { preview.value = await api.get<KbDoc>(`/admin/documents/${d.id}`) }
const publish = (d: KbDoc) => run(async () => { await api.post(`/admin/documents/${d.id}/publish`); preview.value = undefined }, `《${d.name}》${d.version} 已发布`)
const disable = (d: KbDoc) => run(() => api.post(`/admin/documents/${d.id}/disable`), `《${d.name}》${d.version} 已停用，不再参与检索`)

function choose(e: Event) {
  file.value = (e.target as HTMLInputElement).files?.[0]
  const m = file.value?.name.match(/^(.+?)[-_ ]?(V[\d.]+)?\.\w+$/i)
  if (m) { form.name ||= m[1]!; form.version ||= m[2] ?? 'V1.0' }
}
async function upload() {
  if (!file.value) return toast('请先选择文件', true)
  const body = new FormData()
  body.append('file', file.value)
  Object.entries(form).forEach(([k, v]) => body.append(k, v))
  busy.value = true
  try {
    const doc = await api.upload<KbDoc>('/admin/documents', body)
    uploading.value = false
    Object.assign(form, { name: '', version: '', doc_type: 'after_sales', effective_from: '', effective_to: '' })
    file.value = undefined
    await load()
    if (doc.parse_status === 'failed') toast(`${doc.file_name} 解析失败：${doc.parse_error}`, true)
    else { toast('解析完成，请核对后发布'); await open(doc) }
  } catch (e) { toast(messageOf(e), true) } finally { busy.value = false }
}
async function search() { try { result.value = await api.post('/admin/documents/search', { query: query.value }) } catch (e) { toast(messageOf(e), true) } }
</script>

<template>
  <div class="page">
    <section class="panel">
      <form class="search" @submit.prevent="search">
        <label class="field"><span>检索测试：输入顾客可能的问法，看会引用哪一段</span><input v-model="query" class="input" required maxlength="200" placeholder="例如：换货的运费谁出？" /></label>
        <button class="btn" type="submit">测试</button>
      </form>
      <div v-if="result" class="hits">
        <p><strong>{{ result.answerable ? '有依据，可以回答' : '依据不足，会提示转人工' }}</strong></p>
        <ol><li v-for="h in result.hits" :key="h.id" :class="{ used: h.used }">
          <p class="small"><b>《{{ h.name }}》{{ h.version }} 第 {{ h.seq }} 段</b> <span class="muted num">匹配度 {{ Math.round(h.coverage * 100) }}%，门槛 {{ Math.round(result.threshold * 100) }}%</span> <span v-if="h.used" class="tag ai">会被引用</span></p>
          <p class="small">{{ h.content }}</p></li></ol>
        <p v-if="!result.hits.length" class="muted small">没有匹配的段落。</p>
      </div>
    </section>

    <section class="panel">
      <div class="bar"><h2>文档</h2><button class="btn primary" type="button" @click="uploading = true">上传文档</button></div>
      <div class="table-wrap">
        <table class="table">
          <thead><tr><th>文档</th><th>类型</th><th>解析</th><th>发布状态</th><th>有效期</th><th><span class="sr-only">操作</span></th></tr></thead>
          <tbody>
            <tr v-for="d in docs" :key="d.id">
              <td><b>{{ d.name }}</b> {{ d.version }}<br /><span class="muted small">{{ d.file_name }}</span></td>
              <td>{{ d.doc_type_label }}</td>
              <td><template v-if="d.parse_status === 'parsed'">{{ d.chunk_count }} 段</template><p v-else class="error-text small">失败：{{ d.parse_error }}</p></td>
              <td><span class="tag" :class="{ solid: d.in_effect }">{{ PUBLISH[d.publish_status] }}</span><p v-if="d.publish_status === 'published' && !d.in_effect" class="small muted">{{ d.expired ? '已过期' : '尚未生效' }}</p></td>
              <td class="num small">{{ d.effective_from || d.effective_to ? `${d.effective_from ?? '即日'} 至 ${d.effective_to ?? '长期'}` : '长期' }}</td>
              <td class="ops">
                <button v-if="d.parse_status === 'parsed'" class="btn small" type="button" @click="open(d)">预览</button>
                <button v-if="d.parse_status === 'parsed' && d.publish_status !== 'published'" class="btn small" type="button" :disabled="busy" @click="publish(d)">发布</button>
                <button v-if="d.publish_status === 'published'" class="btn small danger" type="button" :disabled="busy" @click="disable(d)">停用</button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>

    <Modal v-if="uploading" title="上传文档" @close="uploading = false">
      <form class="upload" @submit.prevent="upload">
        <label class="field"><span>文件（文本型 PDF、DOCX、TXT，不超过 5 MB）</span><input type="file" accept=".pdf,.docx,.txt" required @change="choose" /></label>
        <div class="two"><label class="field"><span>文档名称</span><input v-model="form.name" class="input" required maxlength="60" /></label><label class="field"><span>版本</span><input v-model="form.version" class="input" required maxlength="20" placeholder="V1.0" /></label></div>
        <label class="field"><span>类型</span><select v-model="form.doc_type" class="input"><option v-for="[v, l] in TYPES" :key="v" :value="v">{{ l }}</option></select></label>
        <div class="two"><label class="field"><span>生效日期（可不填）</span><input v-model="form.effective_from" class="input" type="date" /></label><label class="field"><span>失效日期（可不填）</span><input v-model="form.effective_to" class="input" type="date" /></label></div>
        <button class="btn primary" type="submit" :disabled="busy">{{ busy ? '正在解析' : '上传并解析' }}</button>
      </form>
    </Modal>

    <Modal v-if="preview" wide :title="`${preview.name} ${preview.version}`" @close="preview = undefined">
      <p v-if="preview.doc_type === 'after_sales'" class="rule">
        <template v-if="preview.rules.exchange_days">识别到换货期限：签收后 {{ preview.rules.exchange_days }} 天（第 {{ preview.rules.exchange_seq }} 段）。发布后用于自动核对资格。</template>
        <template v-else-if="preview.rules.conflict">文中出现多个换货期限（{{ preview.rules.conflict.join('、') }} 天）。发布后换货申请会全部转人工。</template>
        <template v-else>没有识别到换货期限。发布后换货申请会全部转人工。建议写成“自签收之日起 N 天内……可申请换货”。</template>
      </p>
      <ol class="chunks"><li v-for="c in preview.chunks" :key="c.seq"><span class="muted small num">第 {{ c.seq }} 段</span><p><b v-if="c.heading">{{ c.heading }}</b>{{ c.content }}</p></li></ol>
      <button v-if="preview.publish_status !== 'published'" class="btn primary" type="button" :disabled="busy" @click="publish(preview)">发布</button>
      <p v-if="preview.publish_status !== 'published'" class="small muted">发布后，同名旧版本会自动停用。</p>
    </Modal>
  </div>
</template>

<style scoped>
.page { display: grid; gap: 16px; align-content: start; }
.bar { display: flex; justify-content: space-between; align-items: center; margin-bottom: 8px; }
.search { display: grid; grid-template-columns: 1fr auto; gap: 8px; align-items: end; }
.hits { margin-top: 14px; display: grid; gap: 8px; }
.hits li { padding: 10px 0; border-top: 1px solid var(--line-soft); color: var(--ink-3); }
.hits li.used { color: var(--ink); }
b { font-weight: 600; }
.ops { white-space: nowrap; }
.ops .btn + .btn { margin-left: 6px; }
.upload { display: grid; gap: 12px; }
.two { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
.upload .btn, .btn.primary { justify-self: start; }
.rule { padding: 10px 14px; border-radius: 8px; background: var(--mist); font-size: 14px; }
.chunks li { display: grid; grid-template-columns: 64px 1fr; gap: 8px; padding: 10px 0; border-top: 1px solid var(--line-soft); font-size: 14px; }
.chunks b { display: block; }
</style>
