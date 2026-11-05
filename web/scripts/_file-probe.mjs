// 探针：file:// 直接打开 dist/index.html 能不能跑（ES module 在 file:// 下会被 CORS 拦）
import { spawn } from 'node:child_process'
import { existsSync, mkdirSync, writeFileSync, rmSync } from 'node:fs'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { tmpdir } from 'node:os'

const here = dirname(fileURLToPath(import.meta.url))
const outDir = resolve(here, '_smoke')
mkdirSync(outDir, { recursive: true })
const PORT = 9336
const CANDIDATES = [
  'C:/Program Files/Google/Chrome/Application/chrome.exe',
  'C:/Program Files (x86)/Google/Chrome/Application/chrome.exe',
  'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
  'C:/Program Files/Microsoft/Edge/Application/msedge.exe'
]
const profile = join(tmpdir(), 'groupreport-file-' + process.pid)
const browser = spawn(process.env.CHROME || CANDIDATES.find((p) => existsSync(p)) || 'chrome', [
  '--headless=new', '--disable-gpu', '--no-first-run', '--hide-scrollbars',
  '--window-size=1440,1000', '--remote-debugging-port=' + PORT, '--user-data-dir=' + profile, 'about:blank'
], { stdio: 'ignore' })

const sleep = (ms) => new Promise((r) => setTimeout(r, ms))
let seq = 0
const pending = new Map()
const rpc = (ws, method, params = {}) => {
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
  const target = await (await fetch('http://127.0.0.1:' + PORT + '/json/new?about:blank', { method: 'PUT' })).json()
  const ws = new WebSocket(target.webSocketDebuggerUrl)
  const errors = []
  await new Promise((r) => ws.addEventListener('open', r, { once: true }))
  ws.addEventListener('message', (ev) => {
    const m = JSON.parse(ev.data)
    if (m.id && pending.has(m.id)) { const p = pending.get(m.id); pending.delete(m.id); m.error ? p.rej(new Error(JSON.stringify(m.error))) : p.res(m.result); return }
    if (m.method === 'Runtime.exceptionThrown') errors.push(m.params.exceptionDetails.exception?.description || m.params.exceptionDetails.text)
    if (m.method === 'Runtime.consoleAPICalled' && m.params.type === 'error') errors.push(m.params.args.map((a) => a.value ?? a.description).join(' '))
  })
  await rpc(ws, 'Runtime.enable')
  await rpc(ws, 'Page.enable')
  const pagePath = process.argv[2] || fileURLToPath(new URL('../dist/index.html', import.meta.url))
  const url = 'file:///' + pagePath.split('/').map(encodeURIComponent).join('/').replace(/%3A/i, ':') + '#/'
  await rpc(ws, 'Page.navigate', { url })
  await sleep(3000)
  const text = await rpc(ws, 'Runtime.evaluate', { expression: 'document.body.innerText', returnByValue: true })
  const appHTML = await rpc(ws, 'Runtime.evaluate', { expression: 'document.getElementById("app")?.innerHTML.slice(0,200) || "(empty)"', returnByValue: true })
  console.log('URL:', url)
  console.log('#app 内容:', JSON.stringify(appHTML.result.value))
  console.log('body 文本长度:', (text.result.value || '').length)
  console.log('文本前 200:', JSON.stringify((text.result.value || '').slice(0, 200)))
  if (errors.length) { console.log('控制台错误:'); for (const e of errors) console.log('  ' + String(e).split('\n')[0]) }
  else console.log('控制台无错误')
  ws.close(); browser.kill()
  try { rmSync(profile, { recursive: true, force: true }) } catch {}
  process.exit(0)
}
main().catch((e) => { console.error(e); browser.kill(); process.exit(1) })
