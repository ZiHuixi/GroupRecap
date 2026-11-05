// 单页探针：验证 web/preview.html 能在没有后端的情况下挂载出报告页。
//
//   node scripts/serve.mjs 4173 &
//   node scripts/preview-smoke.mjs

import { spawn } from 'node:child_process'
import { mkdirSync, writeFileSync, existsSync, rmSync } from 'node:fs'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { tmpdir } from 'node:os'

const here = dirname(fileURLToPath(import.meta.url))
const outDir = resolve(here, '_smoke')
const BASE = process.env.BASE || 'http://127.0.0.1:4173'
const PORT = 9334

const CANDIDATES = [
  'C:/Program Files/Google/Chrome/Application/chrome.exe',
  'C:/Program Files (x86)/Google/Chrome/Application/chrome.exe',
  'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
  'C:/Program Files/Microsoft/Edge/Application/msedge.exe',
  '/usr/bin/google-chrome',
  '/usr/bin/chromium',
  '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'
]

const browser = spawn(
  process.env.CHROME || CANDIDATES.find((p) => existsSync(p)) || 'chrome',
  [
    '--headless=new',
    '--disable-gpu',
    '--no-first-run',
    '--no-default-browser-check',
    '--hide-scrollbars',
    '--window-size=1440,1000',
    '--remote-debugging-port=' + PORT,
    '--user-data-dir=' + join(tmpdir(), 'groupreport-preview-' + process.pid),
    'about:blank'
  ],
  { stdio: 'ignore' }
)

const sleep = (ms) => new Promise((r) => setTimeout(r, ms))
mkdirSync(outDir, { recursive: true })

let seq = 0
const pending = new Map()

function rpc(ws, method, params = {}) {
  const id = ++seq
  return new Promise((res, rej) => {
    pending.set(id, { res, rej })
    ws.send(JSON.stringify({ id, method, params }))
    setTimeout(() => {
      if (pending.has(id)) {
        pending.delete(id)
        rej(new Error('CDP 超时: ' + method))
      }
    }, 30000)
  })
}

async function main() {
  for (let i = 0; i < 100; i += 1) {
    try {
      if ((await fetch('http://127.0.0.1:' + PORT + '/json/version')).ok) break
    } catch {
      /* wait */
    }
    await sleep(150)
  }
  const target = await (await fetch('http://127.0.0.1:' + PORT + '/json/new?about:blank', { method: 'PUT' })).json()
  const ws = new WebSocket(target.webSocketDebuggerUrl)
  const errors = []
  await new Promise((r) => ws.addEventListener('open', r, { once: true }))
  ws.addEventListener('message', (ev) => {
    const msg = JSON.parse(ev.data)
    if (msg.id && pending.has(msg.id)) {
      const { res, rej } = pending.get(msg.id)
      pending.delete(msg.id)
      msg.error ? rej(new Error(JSON.stringify(msg.error))) : res(msg.result)
      return
    }
    if (msg.method === 'Runtime.exceptionThrown') {
      errors.push(msg.params.exceptionDetails.exception?.description || msg.params.exceptionDetails.text)
    }
    if (msg.method === 'Runtime.consoleAPICalled' && msg.params.type === 'error') {
      errors.push(msg.params.args.map((a) => a.value ?? a.description).join(' '))
    }
  })

  await rpc(ws, 'Runtime.enable')
  await rpc(ws, 'Page.enable')
  await rpc(ws, 'Emulation.setDeviceMetricsOverride', { width: 1440, height: 1000, deviceScaleFactor: 1, mobile: false })
  await rpc(ws, 'Page.navigate', { url: BASE + '/preview.html' })
  await sleep(4000)

  const text = await rpc(ws, 'Runtime.evaluate', { expression: 'document.body.innerText', returnByValue: true })
  const hash = await rpc(ws, 'Runtime.evaluate', { expression: 'location.hash', returnByValue: true })
  const shot = await rpc(ws, 'Page.captureScreenshot', { format: 'png', captureBeyondViewport: true })
  writeFileSync(join(outDir, 'preview.png'), Buffer.from(shot.data, 'base64'))
  writeFileSync(join(outDir, 'preview.txt'), text.result.value, 'utf8')

  const body = text.result.value || ''
  const checks = {
    hash: /#\/report/.test(hash.result.value || ''),
    groupName: /摆烂研究所/.test(body),
    overview: /最高峰|高峰出现在/.test(body),
    botList: /QQ群助手/.test(body),
    pngButton: /导出 PNG/.test(body)
  }
  for (const [k, v] of Object.entries(checks)) console.log((v ? '✔' : '✘') + ' ' + k)
  if (errors.length) {
    console.log('\n控制台错误:')
    for (const e of errors) console.log('  ' + String(e).split('\n')[0])
  } else {
    console.log('\n控制台无错误')
  }
  ws.close()
  browser.kill()
  try {
    rmSync(join(tmpdir(), 'groupreport-preview-' + process.pid), { recursive: true, force: true })
  } catch {
    /* ignore */
  }
  process.exit(errors.length || Object.values(checks).some((v) => !v) ? 1 : 0)
}

main().catch((e) => {
  console.error(e)
  browser.kill()
  process.exit(1)
})
