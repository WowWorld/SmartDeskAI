// 录制演示视频：按验收清单的录屏脚本走一遍，字幕条说明当前步骤。
// 用法：BASE_URL=http://127.0.0.1:8000 node record.mjs 输出.mp4
// 需要本机有 Chrome 和 ffmpeg。画面取自 Chrome 屏幕流，不需要 Playwright 的录像组件。
// 会重置目标实例的演示数据，只用于本地演示环境。
import { chromium } from '@playwright/test'
import { execSync, spawn } from 'node:child_process'
import { readFileSync } from 'node:fs'

const BASE = process.env.BASE_URL ?? 'http://127.0.0.1:8000'
const OUT = process.argv[2] ?? 'results/demo.mp4'
const SIZE = { width: 1280, height: 720 }
const browser = await chromium.launch({ channel: 'chrome' })

const setup = await browser.newContext({ baseURL: BASE })
await setup.request.post('/api/demo-login', { data: { username: 'admin' } })
await setup.request.post('/api/admin/reset', { data: { confirm: '重置' } })
if (process.env.AFTER_RESET) execSync(process.env.AFTER_RESET, { stdio: 'ignore' })
await setup.close()

const context = await browser.newContext({ baseURL: BASE, viewport: SIZE, locale: 'zh-CN', timezoneId: 'Asia/Shanghai' })
const page = await context.newPage()
const wait = (s) => page.waitForTimeout(s * 1000)

// 屏幕流只在画面变化时给出新帧，这里按固定帧率重复最近一帧，保证时长准确
const FPS = 15
const encoder = spawn('ffmpeg', ['-v', 'error', '-y', '-f', 'image2pipe', '-c:v', 'mjpeg', '-framerate', String(FPS), '-i', '-', '-c:v', 'libx264', '-preset', 'medium', '-crf', '23', '-pix_fmt', 'yuv420p', '-movflags', '+faststart', OUT], { stdio: ['pipe', 'inherit', 'inherit'] })
const encoded = new Promise((resolve, reject) => encoder.on('close', (code) => (code ? reject(new Error(`ffmpeg 退出码 ${code}`)) : resolve())))
const cdp = await context.newCDPSession(page)
let frame = null
let started = 0
let written = 0
cdp.on('Page.screencastFrame', ({ data, sessionId }) => { frame = Buffer.from(data, 'base64'); cdp.send('Page.screencastFrameAck', { sessionId }).catch(() => undefined) })
await cdp.send('Page.startScreencast', { format: 'jpeg', quality: 92, maxWidth: SIZE.width, maxHeight: SIZE.height, everyNthFrame: 1 })
const clock = setInterval(() => {
  if (!frame) return
  started ||= Date.now()
  while (written < ((Date.now() - started) / 1000) * FPS) { encoder.stdin.write(frame); written += 1 }
}, 1000 / FPS)

let current = ''
const paint = () => page.evaluate((text) => {
  if (!document.getElementById('cap')) {
    const style = document.createElement('style')
    style.textContent = '#cap{position:fixed;z-index:99;left:0;right:0;bottom:0;height:56px;display:grid;place-items:center;background:#12282a;color:#fff;font:500 19px/1 "PingFang SC",sans-serif;letter-spacing:.02em}.layout,.shell{height:calc(100dvh - 56px)!important}.toasts{bottom:72px!important}'
    const bar = Object.assign(document.createElement('div'), { id: 'cap' })
    document.head.append(style); document.body.append(bar)
  }
  document.getElementById('cap').textContent = text
}, current).catch(() => undefined)
const caption = async (text) => { current = text; await paint() }
page.on('load', paint)

const card = async (html, seconds) => {
  await page.setContent(`<meta charset=utf-8><style>body{margin:0;height:100vh;display:grid;align-content:center;padding:0 110px;box-sizing:border-box;background:#eef3f2;color:#12282a;font:20px/1.7 "PingFang SC",sans-serif}h1{font-size:50px;line-height:1.3;margin:0 0 14px}p{margin:0;color:#45595b}i{display:block;height:7px;width:560px;margin:0 0 34px;border-radius:4px;background:linear-gradient(90deg,#008573 0 48%,#c97800 48% 72%,#008573 72%)}table{border-collapse:collapse;font-size:18px;margin-top:22px;width:860px}td{padding:9px 14px 9px 0;border-top:1px solid #d3dddc}</style>${html}`)
  await wait(seconds)
}
const say = async (text) => {
  await page.getByLabel('输入消息').pressSequentially(text, { delay: 55 })
  await wait(0.4)
  await page.getByRole('button', { name: '发送', exact: true }).click()
}
const last = () => page.locator('.row.bot').last()
const go = async (name) => { await page.goto('/'); await wait(1); await page.getByRole('button', { name: new RegExp(`^${name}`) }).click() }

await card('<i></i><h1>智客 AI</h1><p>电商智能客服与运营平台演示。AI 先接待，拿不准的交给人。</p><p>商品、订单与物流均为虚构数据，回答由离线规则生成，未调用真实模型。</p>', 6)
await page.goto('/'); await caption('选择演示身份，全程不需要密钥'); await wait(3)
await page.getByRole('button', { name: /^顾客甲/ }).click()

await caption('1  按预算和用途选商品'); await wait(1.5)
await say('跑步用，预算 300 元以内'); await wait(4)
await caption('追问时预算仍然有效'); await say('哪款便宜？'); await wait(4.5)

await caption('2  查询本人订单的物流'); await say('我的耳机到哪了？'); await wait(2.5)
await last().getByRole('button', { name: /A101/ }).click(); await wait(5)
await caption('他人订单一律无法查询，不透露是否存在'); await say('那 B201 呢'); await wait(4)

await caption('3  政策问答标注文档、版本和段落'); await say('已经签收了，有一边没声音还能换吗？'); await wait(2)
await last().getByText('《售后服务政策》V1.2 第 1 段').click(); await wait(5.5)

await caption('4  换货先核对资格，顾客确认后才建单')
await last().getByRole('button', { name: '单侧没有声音' }).click(); await wait(1.2)
await last().getByRole('button', { name: '下一步，核对信息' }).click(); await wait(4.5)
await last().getByRole('button', { name: '确认提交' }).click(); await wait(5)

await caption('5  顾客转人工，机器人暂停回复')
await page.locator('.tools').getByRole('button', { name: '转人工客服' }).click(); await wait(3.5)
await go('客服小林'); await caption('客服看到问过什么、查到什么、要判断什么'); await wait(1.5)
await page.getByRole('button', { name: /顾客甲/ }).click(); await wait(4.5)
await page.getByRole('button', { name: '接管会话' }).click(); await wait(2)
await page.getByLabel('回复顾客').pressSequentially('您好，换货申请已收到，今天为您安排。', { delay: 55 })
await page.getByRole('button', { name: '发送', exact: true }).click(); await wait(3)
await caption('处理工单，每次变更记录操作人和时间')
await page.getByRole('link', { name: /^GD/ }).click(); await wait(2)
await page.getByLabel(/^说明/).pressSequentially('已联系顾客，等待寄回', { delay: 55 })
await page.getByRole('button', { name: '开始处理' }).click(); await wait(4)
await page.goto('/chat'); await caption('顾客端同步看到人工回复和工单进展'); await wait(5)

await go('店长'); await caption('6  运营看板：AI 解决率按“未转人工且顾客确认”计算'); await wait(6)
await page.getByRole('link', { name: '工单', exact: true }).click(); await caption('A102 只有一张工单'); await page.getByLabel('工单号或订单号').fill('A102'); await wait(4.5)
await page.getByRole('link', { name: '知识库' }).click(); await caption('知识库管理版本、发布与停用，可先测试检索效果')
await page.getByLabel(/检索测试/).pressSequentially('换货的运费谁出？', { delay: 55 }); await page.getByRole('button', { name: '测试' }).click(); await wait(5)

const run = JSON.parse(readFileSync(new URL('../workflows/n8n/executions/01-首次成功.json', import.meta.url), 'utf-8'))
current = ''
await card(`<h1 style="font-size:36px">n8n 日报流程执行记录</h1><p>n8n ${run['n8n 版本']} 在本机真实执行。流程设定每天北京时间 09:00 运行。</p><table>${run['节点'].map((n) => `<tr><td>${n['节点']}</td><td>${n['状态'] === 'success' ? '成功' : n['状态']}</td><td>${n['耗时毫秒']} 毫秒</td></tr>`).join('')}</table>`, 7)
await page.goto('/admin/reports'); await caption('7  日报由 n8n 写入，可追查到脱敏会话'); await wait(6)
await page.locator('.report section').nth(1).getByRole('link').first().click(); await caption('手机号等信息已脱敏'); await wait(4.5)
current = ''
await card('<i></i><h1 style="font-size:40px">哪些是模拟，哪些是真实</h1><p>模拟：商品、订单、物流、顾客、客服，以及离线模式的全部回答。</p><p>真实执行：后端接口、权限校验、工单写入、n8n 日报流程。</p><p>待联调：真实大模型、Dify 应用、Docker 部署。</p>', 8)

clearInterval(clock)
encoder.stdin.end()
await encoded
await browser.close()
console.log(`录制完成：${OUT}，${Math.round(written / FPS)} 秒`)
