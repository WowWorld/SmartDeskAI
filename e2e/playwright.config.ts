import { defineConfig } from '@playwright/test'

// 使用本机已安装的 Chrome，不额外下载浏览器。测试会重置演示数据，只应指向本地演示环境。
export default defineConfig({
  testDir: '.',
  timeout: 60_000,
  expect: { timeout: 8_000 },
  workers: 1, // 同一实例共用一份演示数据，须依次执行；并行靠 scripts/e2e.sh 启动多个实例
  fullyParallel: true, // 只用于按用例切分 --shard
  reporter: [['list'], ['json', { outputFile: `results/result-${process.env.SHARD ?? 'all'}.json` }]],
  outputDir: `results/artifacts-${process.env.SHARD ?? 'all'}`,
  use: {
    baseURL: process.env.BASE_URL ?? 'http://127.0.0.1:8000',
    channel: 'chrome',
    viewport: { width: 1280, height: 800 },
    locale: 'zh-CN',
    timezoneId: 'Asia/Shanghai',
    trace: 'retain-on-failure',
  },
})
