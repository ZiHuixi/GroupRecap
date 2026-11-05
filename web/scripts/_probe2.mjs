import { spawn } from 'node:child_process'
import { existsSync, mkdirSync, writeFileSync } from 'node:fs'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { tmpdir } from 'node:os'

const here = dirname(fileURLToPath(import.meta.url))
const outDir = resolve(here, '_smoke')
mkdirSync(outDir, { recursive: true })
const BASE = process.env.BASE || 'http://127.0.0.1:4174'
const PORT = 9335
const bin = process.env.CHROME || 'C:/Program Files/Google/Chrome/Application/chrome.exe'
const profile = join(tmpdir(), 'groupreport-t2-' + process.pid)
const browser = spawn(bin, ['--headless=new', '--disable-gpu', '--no-first-run', '--hide-scrollbars',
  '--window-size=1440,1000', '--remote-debugging-port=' + PORT, '--user-data-dir=' + profile, 'about:blank'], { stdio: 'ignore' })
const sleep = (ms) => new Promise((r) => setTimeout(r, ms))
let seq = 0
const pending = new Map()
function rpc(ws, method, params = {}) {
  const id = ++seq
  return new Promise((res, rej) => {
    pending.set(id, { res, rej })
    ws.send(JSON.stringify({ id, method, params }))
    setTimeout(() => { if (pending.has(id)) { pending.delete(id); rej(new Error('timeout ' + method)) } }, 20000)
  })
}
async function main() {
  for (let i = 0; i < 100; i += 1) {
    try { if ((await fetch('http://127.0.0.1:' + PORT + '/json/version')).ok) break } catch {}
    await sleep(150)
  }
  const t = await (await fetch('http://127.0.0.1:' + PORT + '/json/new?about:blank', { method: 'PUT' })).json()
  const ws = new WebSocket(t.webSocketDebuggerUrl)
  await new Promise((r) => ws.addEventListener('open', r, { once: true }))
  ws.addEventListener('message', (ev) => {
    const m = JSON.parse(ev.data)
    if (m.id && pending.has(m.id)) { const p = pending.get(m.id); pending.delete(m.id); m.error ? p.rej(new Error(JSON.stringify(m.error))) : p.res(m.result) }
  })
  await rpc(ws, 'Runtime.enable')
  await rpc(ws, 'Page.enable')
  await rpc(ws, 'Emulation.setDeviceMetricsOverride', { width: 1440, height: 1000, deviceScaleFactor: 1, mobile: false })
  await rpc(ws, 'Page.navigate', { url: BASE + '/mock.html#/report' })
  await sleep(3200)

  // 1) 后端主题 dawn：accent2 别名 -> --accent-2
  const dawn = await rpc(ws, 'Runtime.evaluate', {
    expression: `(() => {
      const sel = document.querySelector('.theme-select select')
      sel.value = 'dawn'; sel.dispatchEvent(new Event('change', { bubbles: true }))
      const cs = getComputedStyle(document.documentElement)
      return JSON.stringify({ accent: cs.getPropertyValue('--accent').trim(), accent2: cs.getPropertyValue('--accent-2').trim(), accent2alias: cs.getPropertyValue('--accent2').trim(), bg: cs.getPropertyValue('--bg').trim() })
    })()`, returnByValue: true
  })
  console.log('后端主题 dawn:', dawn.result.value)

  // 2) 热词 tab：剔除复读 / 表情开关
  const words = await rpc(ws, 'Runtime.evaluate', {
    expression: `(() => {
      const tab = [...document.querySelectorAll('.tab')].find(x => x.textContent.includes('热词'))
      tab.click()
      return true
    })()`, returnByValue: true
  })
  await sleep(700)
  const before = await rpc(ws, 'Runtime.evaluate', {
    expression: `JSON.stringify({ rows: document.querySelectorAll('.word-table tbody tr, table tbody tr').length, svgTexts: document.querySelectorAll('.cloud text').length })`,
    returnByValue: true
  })
  console.log('热词初始:', before.result.value)

  const toggled = await rpc(ws, 'Runtime.evaluate', {
    expression: `(() => {
      const labels = [...document.querySelectorAll('label')]
      const dedup = labels.find(l => l.textContent.includes('剔除复读'))
      if (!dedup) return 'no-dedup-toggle'
      const box = dedup.querySelector('input')
      box.click()
      return 'clicked ' + box.type + ' ' + box.value
    })()`, returnByValue: true
  })
  await sleep(600)
  console.log('剔除复读开关:', toggled.result.value)
  const afterDedup = await rpc(ws, 'Runtime.evaluate', {
    expression: `JSON.stringify({ rows: document.querySelectorAll('table tbody tr').length, header: document.querySelector('.words-head')?.innerText?.replace(/\n/g,' | ') })`,
    returnByValue: true
  })
  console.log('剔除复读后:', afterDedup.result.value)

  const emoji = await rpc(ws, 'Runtime.evaluate', {
    expression: `(() => {
      const labels = [...document.querySelectorAll('label')]
      const box = labels.find(l => l.textContent.includes('表情也计入') || l.textContent.includes('表情'))
      if (!box) return 'no-emoji-toggle'
      const input = box.querySelector('input')
      const before = document.querySelectorAll('table tbody tr').length
      input.click()
      return JSON.stringify({ before })
    })()`, returnByValue: true
  })
  await sleep(600)
  const afterEmoji = await rpc(ws, 'Runtime.evaluate', {
    expression: `JSON.stringify({ rows: document.querySelectorAll('table tbody tr').length, hasEmoji: document.body.innerText.includes('[旺柴]') })`,
    returnByValue: true
  })
  console.log('表情开关:', emoji.result.value, '->', afterEmoji.result.value)

  // 3) 网格/字号抽样：词云字号按 freq 递减
  const cloud = await rpc(ws, 'Runtime.evaluate', {
    expression: `(() => {
      const ts = [...document.querySelectorAll('.cloud text')].slice(0, 6).map(t => ({ w: t.textContent, f: t.getAttribute('font-size') }))
      return JSON.stringify(ts)
    })()`, returnByValue: true
  })
  console.log('词云字号:', cloud.result.value)
  writeFileSync(join(outDir, 'theme-word-tests.txt'), [dawn.result.value, before.result.value, afterDedup.result.value, afterEmoji.result.value, cloud.result.value].join('\n'), 'utf8')
  ws.close(); browser.kill(); process.exit(0)
}
main().catch((e) => { console.error(e); browser.kill(); process.exit(1) })
