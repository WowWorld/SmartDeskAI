import { expect, test, type Browser, type Page } from '@playwright/test'

const SHOTS = '../test-records/screenshots'
const shot = (page: Page, name: string) => page.screenshot({ path: `${SHOTS}/${name}.png` })

async function enter(browser: Browser, role: string, size = { width: 1280, height: 800 }) {
  const context = await browser.newContext({ viewport: size })
  const page = await context.newPage()
  await page.goto('/')
  await page.getByRole('button', { name: new RegExp(`^${role}`) }).click()
  await page.waitForURL(/\/(chat|desk|admin)/)
  return page
}
async function say(page: Page, text: string) {
  await page.getByLabel('输入消息').fill(text)
  await page.getByRole('button', { name: '发送', exact: true }).click()
  await expect(page.getByLabel('输入消息')).toHaveValue('')
}
const last = (page: Page) => page.locator('.row.bot').last()

test.beforeEach(async ({ browser }) => {
  const admin = await enter(browser, '店长')
  const r = await admin.request.post('/api/admin/reset', { data: { confirm: '重置' } })
  expect(r.ok()).toBeTruthy()
  await admin.context().close()
})

test('F01 预算筛选、追问与下架', async ({ browser }) => {
  const [jia, admin] = [await enter(browser, '顾客甲'), await enter(browser, '店长')]
  await expect(jia.getByText('模拟数据 / 离线演示')).toBeVisible()
  await say(jia, '跑步用，预算 300 元以内')
  await expect(last(jia).locator('.products li')).toHaveCount(2)
  await say(jia, '哪款便宜？')
  await expect(last(jia)).toContainText('199 元')
  await shot(jia, 'F01-商品推荐与追问')

  await admin.getByRole('link', { name: '商品', exact: true }).click()
  await admin.getByRole('row', { name: /回声 Run Lite/ }).getByRole('button', { name: '下架' }).click()
  await expect(admin.getByRole('row', { name: /回声 Run Lite/ })).toContainText('已下架')
  await shot(admin, 'F06-商品管理')
  await say(jia, '跑步用，预算 300 元以内')
  await expect(last(jia).locator('.products li')).toHaveCount(1)
  await expect(last(jia)).not.toContainText('Run Lite')
})

test('F02 查单与越权', async ({ browser }) => {
  const [jia, yi] = [await enter(browser, '顾客甲'), await enter(browser, '顾客乙')]
  await say(jia, '我的耳机到哪了？')
  await last(jia).getByRole('button', { name: /A101/ }).click()
  await expect(last(jia)).toContainText('已离开上海转运中心')
  await shot(jia, 'F02-物流查询')
  await say(yi, '查一下 A101')
  await expect(last(yi)).toContainText('无法查询该订单')
  await expect(yi.locator('body')).not.toContainText('Run Pro')
  expect((await yi.request.get('/api/customer/orders/A101')).status()).toBe(404)
  await shot(yi, 'F02-他人订单无法查询')
})

test('F03 F07 政策引用、停用与资料不足', async ({ browser }) => {
  const [jia, admin] = [await enter(browser, '顾客甲'), await enter(browser, '店长')]
  await say(jia, '已经签收了，有一边没声音还能换吗？')
  await expect(last(jia)).toContainText('15 天内')
  await last(jia).getByText('《售后服务政策》V1.2 第 1 段').click()
  await expect(last(jia).locator('blockquote').first()).toBeVisible()
  await shot(jia, 'F03-政策引用')
  await say(jia, '能开增值税专票吗？')
  await expect(last(jia)).toContainText('没有能回答')
  await expect(last(jia).getByRole('button', { name: '转人工客服' })).toBeVisible()

  await admin.getByRole('link', { name: '知识库' }).click()
  await admin.getByRole('button', { name: '上传文档' }).click()
  await admin.getByLabel(/^文件/).setInputFiles({ name: '售后服务政策-V2.0.txt', mimeType: 'text/plain', buffer: Buffer.from('一、质量问题换货\n自签收之日起 30 天内，商品出现非人为损坏的质量问题，可申请换货一次。\n') })
  await expect(admin.getByLabel('版本')).toHaveValue('V2.0')
  await admin.getByRole('button', { name: '上传并解析' }).click()
  await expect(admin.getByText('识别到换货期限：签收后 30 天')).toBeVisible()
  await shot(admin, 'F07-解析预览')
  await admin.getByRole('dialog').getByRole('button', { name: '发布', exact: true }).click()
  const v2 = admin.getByRole('row', { name: /V2\.0/ })
  await expect(v2).toContainText('已发布')
  await expect(admin.getByRole('row', { name: /V1\.2/ })).toContainText('已停用')
  await admin.getByLabel(/检索测试/).fill('保修多久？')
  await admin.getByRole('button', { name: '测试' }).click()
  await expect(admin.getByText('会被引用').first()).toBeVisible()
  await shot(admin, 'F07-知识库与检索测试')
  await say(jia, '签收后多久可以换货？')
  await expect(last(jia)).toContainText('30 天内')
  await v2.getByRole('button', { name: '停用' }).click()
  await expect(v2).toContainText('已停用')
  await say(jia, '签收后多久可以换货？')
  await expect(last(jia)).not.toContainText('30 天内')

  await admin.getByRole('button', { name: '上传文档' }).click()
  await admin.getByLabel(/^文件/).setInputFiles({ name: '损坏的文件.docx', mimeType: 'application/octet-stream', buffer: Buffer.from('not a docx') })
  await admin.getByLabel('版本').fill('V1')
  await admin.getByRole('button', { name: '上传并解析' }).click()
  await expect(admin.getByRole('row', { name: /损坏的文件/ })).toContainText('DOCX 文件损坏')
})

test('F04 取消、双击确认、超时核实', async ({ browser }) => {
  const [jia, admin] = [await enter(browser, '顾客甲'), await enter(browser, '店长')]
  const applyA102 = async () => {
    await jia.getByRole('complementary').getByRole('button', { name: '申请换货' }).click()
    await last(jia).getByRole('button', { name: '单侧没有声音' }).click()
    await last(jia).getByRole('button', { name: '下一步，核对信息' }).click()
    await expect(last(jia).getByRole('button', { name: '确认提交' })).toBeVisible()
  }
  await applyA102()
  await shot(jia, 'F04-换货确认卡')
  await last(jia).getByRole('button', { name: '取消' }).click()
  await expect(last(jia)).toContainText('已取消，没有创建工单')

  // 工单未写入就超时：显示等待核实，用原编号重试
  await admin.getByRole('link', { name: '演示工具' }).click()
  await admin.getByLabel('工单未写入，响应超时').check()
  await expect(admin.getByText('已设置')).toBeVisible()
  await applyA102()
  await last(jia).getByRole('button', { name: '确认提交' }).click()
  await expect(jia.getByText('等待核实', { exact: true })).toBeVisible({ timeout: 10_000 })
  await expect(jia.getByRole('button', { name: '重新核实' })).toBeVisible({ timeout: 20_000 })
  await shot(jia, 'F04-等待核实')
  await jia.getByRole('button', { name: '重新核实' }).dblclick()
  await expect(jia.locator('.confirm').last()).toContainText('已提交，工单号 GD')
  await shot(jia, 'F04-工单已创建')

  await admin.getByRole('link', { name: '工单', exact: true }).click()
  await admin.getByLabel('工单号或订单号').fill('A102')
  await expect(admin.locator('tbody tr')).toHaveCount(1)
  await shot(admin, 'F04-后台唯一工单')
})

test('F05 F06 接管、工单同步、归还', async ({ browser }) => {
  const [jia, agent] = [await enter(browser, '顾客甲'), await enter(browser, '客服小林')]
  await say(jia, 'A102 左耳没有声音，申请换货')
  await last(jia).getByRole('button', { name: '确认提交' }).click()
  await expect(jia.locator('.confirm').last()).toContainText('已提交')
  await jia.locator('.tools').getByRole('button', { name: '转人工客服' }).click()
  await expect(jia.getByText('正在等待人工客服')).toBeVisible()

  await agent.getByRole('button', { name: /顾客甲/ }).click()
  await agent.getByRole('button', { name: '接管会话' }).click()
  await expect(jia.getByText('客服小林正在为您服务')).toBeVisible()
  const bots = await jia.locator('.row.bot').count()
  await say(jia, '跑步用，预算 300 元以内')
  await agent.getByLabel('回复顾客').fill('您好，换货申请我看到了，马上为您处理。')
  await agent.getByRole('button', { name: '发送', exact: true }).click()
  await expect(jia.locator('.row.agent').last()).toContainText('马上为您处理')
  expect(await jia.locator('.row.bot').count()).toBe(bots) // 机器人没有插话
  await expect(agent.getByRole('link', { name: '会话' })).toBeInViewport() // 长会话不能把导航和列表顶出屏幕
  await expect(agent.getByRole('tab', { name: /待接管/ })).toBeInViewport()
  await shot(agent, 'F05-客服工作台')
  await shot(jia, 'F05-顾客端人工接待')

  await agent.getByRole('link', { name: '工单', exact: true }).click()
  await agent.getByLabel('状态').selectOption('open')
  await agent.locator('tbody button').first().click()
  await agent.getByLabel(/^说明/).fill('已联系顾客，等待寄回')
  await agent.getByRole('button', { name: '开始处理' }).click()
  await expect(agent.getByRole('dialog')).toContainText('处理中')
  await shot(agent, 'F06-工单处理')
  await expect(jia.locator('.row.system').last()).toContainText('处理中')
  await agent.keyboard.press('Escape')

  await agent.getByRole('link', { name: '会话' }).click()
  await agent.getByRole('tab', { name: /我的会话/ }).click()
  await agent.getByRole('button', { name: /顾客甲/ }).click()
  await agent.getByRole('button', { name: '归还给 AI' }).click()
  await expect(jia.getByText('AI 助手在线')).toBeVisible()
  await say(jia, '我的工单进度怎么样了')
  await expect(last(jia)).toContainText('处理中')
  await shot(jia, 'F05-归还后机器人恢复')
})

test('F08 F09 F11 看板、日报、配置与日志', async ({ browser }) => {
  const [admin, jia] = [await enter(browser, '店长'), await enter(browser, '顾客甲')]
  await expect(admin.locator('.rate')).toContainText('75%')
  await shot(admin, 'F09-运营看板')
  await admin.getByRole('button', { name: '今天' }).click()
  await expect(admin.locator('.rate')).toContainText('暂无数据')

  await admin.getByRole('link', { name: '演示工具' }).click()
  await admin.getByLabel('下一次生成日报失败').check()
  await expect(admin.getByText('已设置')).toBeVisible()
  await admin.getByRole('link', { name: '经营日报' }).click()
  await admin.getByRole('button', { name: '生成日报' }).click()
  await expect(admin.locator('.runs li').first()).toContainText('模拟故障')
  await shot(admin, 'F11-日报失败记录')
  await admin.locator('.runs').getByRole('button', { name: '重跑' }).first().click()
  await expect(admin.locator('.report header')).toContainText('第 1 次写入')
  await expect(admin.getByRole('button', { name: '生成日报' })).toBeEnabled()
  await admin.getByRole('button', { name: '生成日报' }).click()
  await expect(admin.locator('.report header')).toContainText('第 2 次写入')
  await shot(admin, 'F11-经营日报')
  await admin.locator('.report section').nth(1).getByRole('link').first().click()
  await expect(admin.locator('.stream')).toContainText('138****0099')
  await shot(admin, 'F11-追查脱敏会话')

  await say(jia, '我的手机号是 13812345678，保修多久？')
  await admin.getByRole('link', { name: '调用日志' }).click()
  await expect(last(jia)).toContainText('保修 12 个月')
  await expect(admin.locator('tbody tr').first()).toContainText('msg-')
  await expect(admin.locator('body')).not.toContainText('13812345678')
  await shot(admin, 'F08-调用日志')
  await admin.getByRole('link', { name: '智能体配置' }).click()
  await admin.getByRole('button', { name: '测试连接' }).click()
  await expect(admin.getByText(/失败：/)).toBeVisible()
  await shot(admin, 'F08-智能体配置')
})

test('会话结束与手机端布局', async ({ browser }) => {
  const jia = await enter(browser, '顾客甲', { width: 390, height: 844 })
  await say(jia, '跑步用，预算 300 元以内')
  await expect(last(jia).locator('.products li')).toHaveCount(2)
  const overflow = await jia.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)
  expect(overflow).toBe(0)
  await shot(jia, '手机端-顾客会话')
  await jia.getByRole('button', { name: '结束会话' }).click()
  await jia.getByRole('button', { name: '已解决' }).click()
  await jia.getByRole('button', { name: '5 分' }).click()
  await jia.getByRole('dialog').getByRole('button', { name: '结束会话' }).click()
  await expect(jia.getByText('会话已结束，感谢您的反馈。')).toBeVisible()
})

test('重置须二次确认', async ({ browser }) => {
  const admin = await enter(browser, '店长')
  await admin.getByRole('link', { name: '演示工具' }).click()
  await admin.getByRole('button', { name: '重置演示数据' }).click()
  const submit = admin.getByRole('dialog').getByRole('button', { name: '重置演示数据' })
  await expect(submit).toBeDisabled()
  await admin.getByLabel(/输入“重置”/).fill('重置')
  await submit.click()
  await expect(admin.getByRole('heading', { name: /AI 先接待/ })).toBeVisible()
  await shot(admin, '入口页')
})
