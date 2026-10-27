// 布局/主题探针：检查横向溢出、主题变量是否真的落到 :root、打印样式是否生效。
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
const profile = join(tmpdir(), 'qqreport-probe-' + process.pid)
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

  // 主题：切到 cyber 看 :root 变量
  await rpc(ws, 'Emulation.setDeviceMetricsOverride', { width: 1440, height: 1000, deviceScaleFactor: 1, mobile: false })
  await rpc(ws, 'Page.navigate', { url: BASE + '/mock.html' })
  await sleep(2500)
  const themeProbe = await rpc(ws, 'Runtime.evaluate', {
    expression: `(() => {
      const sel = document.querySelector('.theme-select select')
      if (!sel) return 'no-select'
      const before = getComputedStyle(document.documentElement).getPropertyValue('--accent').trim()
      sel.value = 'cyber'
      sel.dispatchEvent(new Event('change', { bubbles: true }))
      const after = getComputedStyle(document.documentElement).getPropertyValue('--accent').trim()
      const bg = getComputedStyle(document.documentElement).getPropertyValue('--bg').trim()
      const radius = getComputedStyle(document.documentElement).getPropertyValue('--radius').trim()
      const font = getComputedStyle(document.documentElement).getPropertyValue('--font').trim()
      const attr = document.documentElement.dataset.theme
      const opts = [...sel.options].map(o => o.value).join(',')
      return JSON.stringify({ before, after, bg, radius, font: font.slice(0, 24), attr, opts })
    })()`,
    returnByValue: true
  })
  out.push('主题切换: ' + themeProbe.result.value)

  // 打印样式
  const printCss = await rpc(ws, 'Runtime.evaluate', {
    expression: `(() => {
      let found = []
      for (const sheet of document.styleSheets) {
        try {
          for (const rule of sheet.cssRules) {
            if (rule.conditionText && /print/.test(rule.conditionText)) found.push(rule.cssText.slice(0, 120))
          }
        } catch {}
      }
      return JSON.stringify(found)
    })()`,
    returnByValue: true
  })
  out.push('打印规则: ' + printCss.result.value)

  writeFileSync(join(outDir, 'probe.txt'), out.join('\n'), 'utf8')
  console.log(out.join('\n'))
  ws.close(); browser.kill(); process.exit(0)
}
main().catch((e) => { console.error(e); browser.kill(); process.exit(1) })
