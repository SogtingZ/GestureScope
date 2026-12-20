// Run against an isolated local test instance, with no hardware attached.
import { chromium } from 'playwright-core'
import fs from 'node:fs/promises'
import os from 'node:os'
import path from 'node:path'
import assert from 'node:assert/strict'

const [url, output] = process.argv.slice(2)
const browser=await chromium.launch({executablePath:process.env.CHROME_PATH || '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',headless:true})
const page=await browser.newPage({viewport:{width:1366,height:768}})
const errors=[]
page.on('pageerror',e=>errors.push(String(e)))
const click=name=>page.getByRole('button',{name}).first().click()
try {
  await page.goto(url)
  await click('启动模拟')
  await page.getByText('POSITION VALID',{exact:true}).waitFor()
  await click('冻结曲线')
  await click('恢复滚动')
  await click('监测浮窗')
  await page.waitForFunction(()=>documentPictureInPicture.window?.document.querySelector('.mini-scope canvas')?.width>300,undefined,{timeout:5000})
  await page.waitForFunction(()=>documentPictureInPicture.window.document.body.innerText.includes('左→右划动'),undefined,{timeout:6500})
  console.log('Document PiP',await page.evaluate(()=>documentPictureInPicture.window.document.body.innerText))
  await click('关闭浮窗')
  await click(/诊断与助手/)
  for (const name of ['导出报告','导出日志']) {
    const [download]=await Promise.all([page.waitForEvent('download'),click(name)])
    const data=await fs.readFile(await download.path(),'utf-8')
    assert(data.includes('模拟数据') && data.includes('试验明细'))
    console.log(name,download.suggestedFilename())
  }
  await click(/设备与固件/)
  const root=await fs.mkdtemp(path.join(os.tmpdir(),'gs-sketch-'))
  const file=path.join(root,'Demo.ino')
  await fs.writeFile(file,'// original')
  await page.locator('.link-sketch-row input').fill(root)
  await click('链接并重算')
  const code=page.getByLabel('草图源码')
  const waitForCode=v=>page.waitForFunction(v=>document.querySelector('.editor textarea')?.value===v,v,{timeout:6500})
  await waitForCode('// original')
  await fs.writeFile(file,'// external change')
  await waitForCode('// external change')
  await code.fill('// saved by web')
  const [saved] = await Promise.all([page.waitForResponse(r=>r.url().endsWith('/api/firmware/file') && r.request().method()==='PUT'),click('保存到磁盘')])
  assert.equal(saved.status(),200)
  await page.waitForFunction(()=>document.querySelector('.editor button.primary').disabled && !document.querySelector('.editor textarea').readOnly)
  assert.equal(await fs.readFile(file,'utf8'),'// saved by web')
  await code.fill('// unsaved')
  await fs.writeFile(file,'// conflict')
  await page.getByText(/磁盘已更新/).waitFor({timeout:6000})
  assert.equal(await code.inputValue(),'// unsaved')
  await page.screenshot({path:path.join(output,'08-editor.png'),fullPage:true})
  page.once('dialog',d=>d.accept())
  await click('重新载入')
  await waitForCode('// conflict')
  assert.deepEqual(errors,[])
  console.log('monitor and editor checks passed')
} finally {await browser.close()}
