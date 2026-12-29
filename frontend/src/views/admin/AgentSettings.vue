<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { api, messageOf } from '../../api'
import { loadSession } from '../../session'
import { toast } from '../../toast'
import type { AgentConfig } from '../../types'

const cfg = ref<AgentConfig>()
const busy = ref(false)
const testing = ref(false)
const test = ref<{ ok: boolean; message: string; duration_ms: number }>()
onMounted(async () => { cfg.value = await api.get<AgentConfig>('/admin/agent-config') })

async function save() {
  const { mode, base_url, model, system_prompt, tools, policy_provider } = cfg.value!
  busy.value = true
  try {
    cfg.value = await api.put<AgentConfig>('/admin/agent-config', { mode, base_url, model, system_prompt, tools, policy_provider })
    await loadSession()
    toast('配置已保存，下一条消息起生效')
  } catch (e) { toast(messageOf(e), true) } finally { busy.value = false }
}
async function check() {
  testing.value = true
  test.value = undefined
  try { test.value = await api.post('/admin/agent-config/test', { base_url: cfg.value!.base_url, model: cfg.value!.model }) } catch (e) { toast(messageOf(e), true) } finally { testing.value = false }
}
</script>

<template>
  <form v-if="cfg" class="page" @submit.prevent="save">
    <section class="panel">
      <h2>运行模式</h2>
      <label class="opt"><input v-model="cfg.mode" type="radio" value="offline" /><span><b>离线演示</b>本地规则与预置资料回答，不访问网络，不需要密钥。</span></label>
      <label class="opt"><input v-model="cfg.mode" type="radio" value="live" /><span><b>真实 AI</b>由模型识别意图并选择工具，鉴权和写入仍由后端完成。商品和订单仍是虚构数据。</span></label>
    </section>

    <section class="panel">
      <h2>模型服务</h2>
      <div class="two">
        <label class="field"><span>模型地址（兼容 OpenAI 接口）</span><input v-model="cfg.base_url" class="input" type="url" placeholder="https://api.example.com/v1" /></label>
        <label class="field"><span>模型名称</span><input v-model="cfg.model" class="input" placeholder="由服务商提供" /></label>
      </div>
      <p class="small muted">密钥：{{ cfg.api_key_configured ? '已通过环境变量配置' : '未配置，请设置环境变量 LLM_API_KEY 后重启服务' }}。页面不显示也不能修改密钥。允许连接的服务：{{ cfg.allowed_hosts.join('、') || '无，请先设置 LLM_BASE_URL' }}。</p>
      <div class="test"><button class="btn" type="button" :disabled="testing" @click="check">{{ testing ? '正在连接' : '测试连接' }}</button><p v-if="test" role="status" :class="test.ok ? '' : 'error-text'">{{ test.ok ? '成功' : '失败' }}：{{ test.message }}（{{ test.duration_ms }} 毫秒）</p></div>
    </section>

    <section class="panel">
      <h2>政策问答来源</h2>
      <label class="opt"><input v-model="cfg.policy_provider" type="radio" value="local" /><span><b>本地知识库</b>检索本系统已发布的文档。</span></label>
      <label class="opt"><input v-model="cfg.policy_provider" type="radio" value="dify" :disabled="!cfg.dify.api_key_configured" /><span><b>Dify 应用</b>{{ cfg.dify.api_key_configured ? `已连接 ${cfg.dify.base_url}` : '未配置，请设置 DIFY_BASE_URL 和 DIFY_API_KEY' }}。只在真实 AI 模式生效。</span></label>
    </section>

    <section class="panel">
      <h2>提示词</h2>
      <textarea v-model="cfg.system_prompt" class="input" rows="11" minlength="10" maxlength="4000" aria-label="系统提示词" required />
      <p class="small muted">提示词只在真实 AI 模式使用。订单权限、换货确认和政策依据由后端强制，不受提示词影响。</p>
    </section>

    <section class="panel">
      <h2>可用工具</h2>
      <div class="tools"><label v-for="t in cfg.available_tools" :key="t.name"><input v-model="cfg.tools" type="checkbox" :value="t.name" /> {{ t.label }}</label></div>
      <p class="small muted">转人工始终可用，不能关闭。</p>
    </section>
    <div><button class="btn primary" type="submit" :disabled="busy">保存配置</button></div>
  </form>
</template>

<style scoped>
.page { display: grid; gap: 16px; max-width: 860px; align-content: start; }
.panel { display: grid; gap: 10px; }
.opt { display: grid; grid-template-columns: auto 1fr; gap: 10px; align-items: start; cursor: pointer; }
.opt input { margin-top: 5px; accent-color: var(--ink); }
.opt span { font-size: 14px; color: var(--ink-2); }
.opt b { display: block; font-size: 15px; font-weight: 500; color: var(--ink); }
.two { display: grid; grid-template-columns: repeat(auto-fit, minmax(240px, 1fr)); gap: 12px; }
.test { display: flex; flex-wrap: wrap; align-items: center; gap: 12px; font-size: 14px; }
.tools { display: flex; flex-wrap: wrap; gap: 8px 22px; }
.tools input { accent-color: var(--ink); }
</style>
