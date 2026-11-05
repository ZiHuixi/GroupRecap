// 布局/令牌探针：检查横向溢出、data-surface 令牌分层是否真的生效。
// （四套页面主题与打印规则都已按 §1.11 删掉，不再探。）
//   node scripts/probe.mjs
import { spawn } from 'node:child_process'
import { existsSync, mkdirSync, writeFileSync } from 'node:fs'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { tmpdir } from 'node:os'

const here = dirname(fileURLToPath(import.meta.url))
const outDir = resolve(here, '_smoke')
mkdirSync(outDir, { recursive: true })
const BASE = process.env.BASE || 'http://127.0.0.1:4173'
const PORT = 9334
const CANDIDATES = [
  'C:/Program Files/Google/Chrome/Application/chrome.exe',
  'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
  '/usr/bin/google-chrome'
]
const bin = process.env.CHROME || CANDIDATES.find((p) => existsSync(p))
const profile = join(tmpdir(), 'groupreport-probe-' + process.pid)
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
    try { if ((await fetch('http://127.0.0.1:' + PORT + '/json/version')).ok) break } catch { /* wait */ }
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

  const out = []
  for (const width of [1440, 1024, 768, 390]) {
    await rpc(ws, 'Emulation.setDeviceMetricsOverride', { width, height: 1000, deviceScaleFactor: 1, mobile: width < 600 })
    await rpc(ws, 'Page.navigate', { url: BASE + '/mock.html' })
    await sleep(3000)
    for (const tab of ['总览', '榜单', '热词', '成员']) {
      await rpc(ws, 'Runtime.evaluate', {
        expression: `(() => { const b=[...document.querySelectorAll('.tab')].find(x=>x.textContent.includes(${JSON.stringify(tab)})); if(b) b.click(); return !!b })()`,
        returnByValue: true
      })
      await sleep(500)
      const m = await rpc(ws, 'Runtime.evaluate', {
        expression: 'JSON.stringify({sw: document.documentElement.scrollWidth, cw: document.documentElement.clientWidth})',
        returnByValue: true
      })
      const { sw, cw } = JSON.parse(m.result.value)
      out.push(`${width}px ${tab}  scrollWidth=${sw} clientWidth=${cw} ${sw > cw + 1 ? '✘ 横向溢出 +' + (sw - cw) : '✔'}`)
    }
  }

  // 令牌分层：操作页 vs 报告页的 --bg 必须不同
  await rpc(ws, 'Emulation.setDeviceMetricsOverride', { width: 1440, height: 1000, deviceScaleFactor: 1, mobile: false })
  await rpc(ws, 'Page.navigate', { url: BASE + '/mock.html' })
  await sleep(2500)
  const tokenProbe = await rpc(ws, 'Runtime.evaluate', {
    expression: `(() => {
      const root = document.documentElement
      const surface = root.dataset.surface
      const bg = getComputedStyle(root).getPropertyValue('--bg').trim()
      const accent = getComputedStyle(root).getPropertyValue('--accent').trim()
      const radius = getComputedStyle(root).getPropertyValue('--radius').trim()
      // 换到操作页再看一眼，令牌必须跟着 data-surface 变
      root.dataset.surface = 'workspace'
      const wsBg = getComputedStyle(root).getPropertyValue('--bg').trim()
      const wsAccent = getComputedStyle(root).getPropertyValue('--accent').trim()
      root.dataset.surface = surface
      return JSON.stringify({ surface, bg, accent, radius, workspaceBg: wsBg, workspaceAccent: wsAccent })
    })()`,
    returnByValue: true
  })
  out.push('令牌分层: ' + tokenProbe.result.value)

  // 报告页不该再有「页面主题」下拉与打印按钮
  const goneProbe = await rpc(ws, 'Runtime.evaluate', {
    expression: `(() => {
      const hasThemeSelect = !!document.querySelector('.tpl-select') && !!document.querySelector('select[aria-label="报告模板"]')
      const printBtn = [...document.querySelectorAll('button')].some(b => b.textContent.trim() === '打印')
      const pngBtn = [...document.querySelectorAll('button')].some(b => b.textContent.includes('导出 PNG'))
      const tplBtn = [...document.querySelectorAll('button')].some(b => b.textContent.includes('导出报告'))
      return JSON.stringify({ templateSelect: hasThemeSelect, printBtn, pngBtn, exportBtn: tplBtn })
    })()`,
    returnByValue: true
  })
  out.push('工具条: ' + goneProbe.result.value)

  writeFileSync(join(outDir, 'probe.txt'), out.join('\n'), 'utf8')
  console.log(out.join('\n'))
  ws.close(); browser.kill(); process.exit(0)
}
main().catch((e) => { console.error(e); browser.kill(); process.exit(1) })
