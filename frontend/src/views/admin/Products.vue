<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { api, messageOf } from '../../api'
import Modal from '../../components/Modal.vue'
import { toast } from '../../toast'
import type { Product } from '../../types'
import { yuan } from '../../util'

const products = ref<Product[]>([])
const editing = ref(false)
const busy = ref(false)
const blank = { id: 0, sku: '', name: '', form: '入耳', scenes: '', features: '', summary: '', price: 0, stock: 0, on_sale: true }
const form = reactive({ ...blank })

const load = async () => { products.value = await api.get<Product[]>('/admin/products') }
onMounted(load)
const split = (text: string) => text.split(/[,，、\s]+/).filter(Boolean)
function edit(p?: Product) {
  Object.assign(form, p ? { ...p, scenes: p.scenes.join('、'), features: p.features.join('、'), price: p.price_cents / 100 } : blank)
  editing.value = true
}
async function save() {
  busy.value = true
  const body = { name: form.name, form: form.form, scenes: split(form.scenes), features: split(form.features), summary: form.summary, price_cents: Math.round(form.price * 100), stock: form.stock, on_sale: form.on_sale }
  try {
    if (form.id) await api.patch(`/admin/products/${form.id}`, body)
    else await api.post('/admin/products', { ...body, sku: form.sku })
    editing.value = false
    toast('已保存，顾客端立即生效')
    await load()
  } catch (e) { toast(messageOf(e), true) } finally { busy.value = false }
}
async function toggle(p: Product) {
  try { await api.patch(`/admin/products/${p.id}`, { on_sale: !p.on_sale }); toast(p.on_sale ? `${p.name}已下架` : `${p.name}已上架`); await load() } catch (e) { toast(messageOf(e), true) }
}
</script>

<template>
  <div>
    <div class="bar"><p class="muted small">只有在售且有库存的商品会被推荐给顾客。</p><button class="btn primary" type="button" @click="edit()">新增商品</button></div>
    <div class="panel table-wrap">
      <table class="table">
        <thead><tr><th>商品</th><th>适用场景</th><th>特性</th><th class="right">价格</th><th class="right">库存</th><th>状态</th><th><span class="sr-only">操作</span></th></tr></thead>
        <tbody>
          <tr v-for="p in products" :key="p.id" :class="{ off: !p.on_sale }">
            <td><b>{{ p.name }}</b><br /><span class="muted small">{{ p.sku }}</span></td><td>{{ p.scenes.join('、') }}</td><td>{{ [p.form, ...p.features.filter((f) => f !== p.form)].join('、') }}</td>
            <td class="right num">{{ yuan(p.price_cents) }}</td><td class="right num" :class="{ zero: !p.stock }">{{ p.stock || '缺货' }}</td>
            <td><span class="tag" :class="{ solid: p.on_sale }">{{ p.on_sale ? '在售' : '已下架' }}</span></td>
            <td class="ops"><button class="btn small" type="button" @click="edit(p)">编辑</button><button class="btn small" type="button" @click="toggle(p)">{{ p.on_sale ? '下架' : '上架' }}</button></td>
          </tr>
        </tbody>
      </table>
    </div>
    <Modal v-if="editing" :title="form.id ? `编辑 ${form.name}` : '新增商品'" @close="editing = false">
      <form @submit.prevent="save">
        <label v-if="!form.id" class="field"><span>货号（字母、数字、短横线）</span><input v-model="form.sku" class="input" required pattern="[A-Za-z0-9\-]{2,30}" /></label>
        <label class="field"><span>名称</span><input v-model="form.name" class="input" required maxlength="60" /></label>
        <div class="two">
          <label class="field"><span>价格（元）</span><input v-model.number="form.price" class="input" type="number" min="0.01" step="0.01" required /></label>
          <label class="field"><span>库存</span><input v-model.number="form.stock" class="input" type="number" min="0" step="1" required /></label>
        </div>
        <label class="field"><span>佩戴形态</span><input v-model="form.form" class="input" required maxlength="12" /></label>
        <label class="field"><span>适用场景，用顿号分隔（运动、通勤、办公、游戏、日常）</span><input v-model="form.scenes" class="input" /></label>
        <label class="field"><span>特性，用顿号分隔（降噪、防水、低延迟、骨传导、通话清晰）</span><input v-model="form.features" class="input" /></label>
        <label class="field"><span>简介</span><textarea v-model="form.summary" class="input" rows="2" maxlength="200" /></label>
        <label class="check"><input v-model="form.on_sale" type="checkbox" /> 上架销售</label>
        <button class="btn primary" type="submit" :disabled="busy">保存</button>
      </form>
    </Modal>
  </div>
</template>

<style scoped>
.bar { display: flex; justify-content: space-between; align-items: center; gap: 12px; margin-bottom: 14px; }
b { font-weight: 600; }
.off td { color: var(--ink-3); }
.zero { color: var(--bad); }
.ops { white-space: nowrap; }
.ops .btn + .btn { margin-left: 6px; }
form { display: grid; gap: 12px; }
.two { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
form .btn { justify-self: start; }
</style>
