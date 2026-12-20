// Browser smoke test. On macOS it uses the installed Google Chrome so no browser download is needed:
//   node scripts/e2e-smoke.mjs http://127.0.0.1:8765 ../docs/screenshots
import { chromium } from 'playwright-core'
import fs from 'node:fs/promises'
import path from 'node:path'

const baseUrl = process.argv[2] || 'http://127.0.0.1:8765'
const outputDir = path.resolve(process.argv[3] || '../docs/screenshots')
const chromePath = process.env.CHROME_PATH || '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'
await fs.mkdir(outputDir, { recursive: true })

const browser = await chromium.launch({ executablePath: chromePath, headless: true })
const page = await browser.newPage({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 1 })
const consoleErrors = []
const pageErrors = []
page.on('console', (message) => { if (message.type() === 'error') consoleErrors.push(message.text()) })
page.on('pageerror', (error) => pageErrors.push(String(error)))

async function shot(name) {
  await page.screenshot({ path: path.join(outputDir, `${name}.png`), fullPage: true })
  console.log(`screenshot: ${name}.png`)
}

await page.goto(baseUrl, { waitUntil: 'networkidle' })
await page.getByRole('heading', { name: '实时观测', exact: true }).waitFor()
await page.getByText('等待手势信号').waitFor()
await shot('01-live-empty')

// Reproduce the screenshot-like case: real frames, invalid position, zero-filled library values.
await page.getByLabel('模拟场景').selectOption('invalid_position_zero')
await page.getByRole('button', { name: '启动模拟' }).click()
await page.getByText('POSITION INVALID', { exact: true }).waitFor({ timeout: 6000 })
await page.getByText('位置无效，不绘制原点', { exact: true }).waitFor()
await page.getByText('持续收到数据帧，但位置标志从未有效').waitFor()
await shot('02-live-invalid-position')

// Healthy stream: valid trajectory and raw events.
await page.getByLabel('模拟场景').selectOption('healthy')
await page.getByRole('button', { name: '启动模拟' }).click()
await page.getByText('POSITION VALID', { exact: true }).waitFor({ timeout: 6000 })
await page.waitForTimeout(2800)
await page.getByText('raw_gesture').first().waitFor()
await shot('03-live-healthy')

// Start a fresh healthy session and label the first scheduled event (flick L->R at 2.4 s).
await page.getByRole('button', { name: '启动模拟' }).click()
await page.waitForTimeout(250)
await page.getByRole('button', { name: /实验记录/ }).click()
await page.getByRole('heading', { name: '标注并开始一次试验' }).waitFor()
await page.getByRole('button', { name: '开始试验窗口' }).click()
await page.waitForTimeout(2750)
await page.getByRole('button', { name: '结束本次试验' }).click()
await page.getByText('正确识别', { exact: true }).waitFor({ timeout: 5000 })
await shot('04-experiments')

// Replay the just-finished session.
await page.getByRole('button', { name: /离线回放/ }).click()
await page.getByRole('heading', { name: '回放轨迹' }).waitFor({ timeout: 6000 })
await page.waitForTimeout(300)
await shot('05-replay')

// Return to an invalid-position session for deterministic rule diagnostics and the offline assistant shell.
await page.getByRole('button', { name: /实时观测/ }).click()
await page.getByLabel('模拟场景').selectOption('invalid_position_zero')
await page.getByRole('button', { name: '启动模拟' }).click()
await page.waitForTimeout(800)
await page.getByRole('button', { name: /诊断与助手/ }).click()
await page.getByText('持续收到数据帧，但位置标志从未有效').first().waitFor({ timeout: 6000 })
await page.getByText('让回答从数据开始').waitFor()
await shot('06-diagnostics')

await page.getByRole('button', { name: /设备与固件/ }).click()
await page.getByRole('heading', { name: '源码、构建与板卡自报' }).waitFor()
await page.getByText('能同步到什么程度').waitFor()
await shot('07-firmware')

if (consoleErrors.length || pageErrors.length) {
  console.error('consoleErrors:', consoleErrors)
  console.error('pageErrors:', pageErrors)
  process.exitCode = 1
} else {
  console.log('E2E smoke passed: 7 screenshots, no console or page errors.')
}
await browser.close()

