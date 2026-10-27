// 无后端冒烟测试：headless Chrome 打开 /mock.html，逐个 tab 抓 DOM 与截图。
// 需要本机有 Chrome 或 Edge；只用于开发自检，不参与构建。
//
//   node scripts/serve.mjs 4173          # 另一个终端
//   node scripts/smoke.mjs               # 截图落到 scripts/_smoke/

import { spawn } from 'node:child_process'
import { mkdirSync, writeFileSync, existsSync, rmSync } from 'node:fs'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { tmpdir } from 'node:os'

const here = dirname(fileURLToPath(import.meta.url))
const outDir = resolve(here, '_smoke')
const BASE = process.env.BASE || 'http://127.0.0.1:4173'
const PORT = 9333

const CANDIDATES = [
  'C:/Program Files/Google/Chrome/Application/chrome.exe',
  'C:/Program Files (x86)/Google/Chrome/Application/chrome.exe',
  'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
  'C:/Program Files/Microsoft/Edge/Application/msedge.exe',
  '/usr/bin/google-chrome',
  '/usr/bin/chromium',
  '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'
]

function findBrowser() {
  if (process.env.CHROME) return process.env.CHROME
  const hit = CANDIDATES.find((p) => existsSync(p))
  if (!hit) throw new Error('找不到 Chrome/Edge，可用 CHROME=/path/to/chrome 指定')
  return hit
}

const profile = join(tmpdir(), 'qqreport-smoke-' + process.pid)
mkdirSync(outDir, { recursive: true })

const browser = spawn(
  findBrowser(),
  [
    '--headless=new',
    '--disable-gpu',
    '--no-first-run',
    '--no-default-browser-check',
    '--hide-scrollbars',
    '--window-size=1440,1000',
    '--remote-debugging-port=' + PORT,
    '--user-data-dir=' + profile,
    'about:blank'
  ],
  { stdio: 'ignore' }
)

function sleep(ms) {
  return new Promise((r) => setTimeout(r, ms))
}

async function waitForDevtools() {
  for (let i = 0; i < 100; i += 1) {
    try {
      const r = await fetch('http://127.0.0.1:' + PORT + '/json/version')
      if (r.ok) return
    } catch {
      /* not up yet */
    }
    await sleep(150)
  }
  throw new Error('DevTools 没起来')
}

let seq = 0
const pending = new Map()

function rpc(ws, method, params = {}) {
  const id = ++seq
  return new Promise((resolve, reject) => {
    pending.set(id, { resolve, reject })
    ws.send(JSON.stringify({ id, method, params }))
    setTimeout(() => {
      if (pending.has(id)) {
        pending.delete(id)
        reject(new Error('CDP 超时: ' + method))
      }
    }, 30000)
  })
}

async function main() {
  await waitForDevtools()
  const target = await (await fetch('http://127.0.0.1:' + PORT + '/json/new?about:blank', { method: 'PUT' })).json()
  const ws = new WebSocket(target.webSocketDebuggerUrl)
  const errors = []

  await new Promise((r) => ws.addEventListener('open', r, { once: true }))

  ws.addEventListener('message', (ev) => {
    const msg = JSON.parse(ev.data)
    if (msg.id && pending.has(msg.id)) {
      const { resolve, reject } = pending.get(msg.id)
      pending.delete(msg.id)
      if (msg.error) reject(new Error(JSON.stringify(msg.error)))
      else resolve(msg.result)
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

  await rpc(ws, 'Page.navigate', { url: BASE + '/mock.html' })
  await sleep(3500)

  const tabs = ['overview', 'boards', 'words', 'members']
  const report = {}

  for (const tab of tabs) {
    await rpc(ws, 'Runtime.evaluate', {
      expression: `(() => { const b = [...document.querySelectorAll('.tab')].find(x => x.textContent.includes(${JSON.stringify(
        { overview: '总览', boards: '榜单', words: '热词', members: '成员' }[tab]
      )})); if (b) b.click(); return !!b })()`,
      returnByValue: true
    })
    await sleep(900)
    const text = await rpc(ws, 'Runtime.evaluate', { expression: 'document.body.innerText', returnByValue: true })
    const shot = await rpc(ws, 'Page.captureScreenshot', { format: 'png', captureBeyondViewport: true })
    writeFileSync(join(outDir, tab + '.png'), Buffer.from(shot.data, 'base64'))
    report[tab] = text.result.value
  }

  // 导出 PNG：拦下 <a download> 的点击，确认真的产出了 image/png 的 data URI
  await rpc(ws, 'Runtime.evaluate', {
    expression: `(() => {
      window.__dl = null
      const orig = HTMLAnchorElement.prototype.click
      HTMLAnchorElement.prototype.click = function () {
        if (this.download) window.__dl = { name: this.download, href: String(this.href), bytes: String(this.href).length }
        else orig.call(this)
      }
      return true
    })()`,
    returnByValue: true
  })
  await rpc(ws, 'Runtime.evaluate', {
    expression: `(() => { const b = [...document.querySelectorAll('button')].find(x => x.textContent.includes('导出 PNG')); if (b) b.click(); return !!b })()`,
    returnByValue: true
  })
  await sleep(6000)
  const dl = await rpc(ws, 'Runtime.evaluate', { expression: 'window.__dl', returnByValue: true })

  const height = await rpc(ws, 'Runtime.evaluate', {
    expression: 'document.documentElement.scrollHeight',
    returnByValue: true
  })

  writeFileSync(join(outDir, 'text.txt'), tabs.map((t) => '==== ' + t + ' ====\n' + report[t]).join('\n\n'), 'utf8')

  // 另外两个页面（成员页 / 设置页）也过一遍，确认没有渲染异常
  const pages = {}
  for (const [hash, key] of [['#/members', 'membersPage'], ['#/settings', 'settingsPage'], ['#/', 'uploadPage']]) {
    await rpc(ws, 'Runtime.evaluate', { expression: 'location.hash = ' + JSON.stringify(hash), returnByValue: true })
    await sleep(1200)
    const text = await rpc(ws, 'Runtime.evaluate', { expression: 'document.body.innerText', returnByValue: true })
    pages[key] = text.result.value
    const shot = await rpc(ws, 'Page.captureScreenshot', { format: 'png', captureBeyondViewport: true })
    writeFileSync(join(outDir, key + '.png'), Buffer.from(shot.data, 'base64'))
  }
  writeFileSync(join(outDir, 'pages.txt'), Object.entries(pages).map(([k, v]) => '==== ' + k + ' ====\n' + v).join('\n\n'), 'utf8')

  const checks = {
    membersPage: /识别为 bot/.test(pages.membersPage) && /测试名片 2/.test(pages.membersPage),
    settingsPage: /API Key/.test(pages.settingsPage) && /经典/.test(pages.settingsPage),
    uploadPage: /拖入|拖拽|开始分析/.test(pages.uploadPage),
    groupName: /摆烂研究所/.test(report.overview),
    hourChart: /高峰出现在/.test(report.overview),
    filterBlock: /被判定为 bot|判定为 bot/.test(report.overview),
    botList: /QQ群助手/.test(report.overview),
    chainBoard: /新年快乐/.test(report.boards),
    memeBoard: /我去不早说/.test(report.boards),
    fileBoard: /《牛来》/.test(report.boards),
    wordCloud: /热词/.test(report.words),
    memberTable: /测试名片 2/.test(report.members)
  }

  const png = dl.result.value
  console.log('页面高度:', height.result.value)
  if (png && /^data:image\/png;base64,/.test(png.href)) {
    const buf = Buffer.from(png.href.split(',')[1], 'base64')
    writeFileSync(join(outDir, 'export.png'), buf)
    const w = buf.readUInt32BE(16)
    const h = buf.readUInt32BE(20)
    console.log('✔ png   ' + png.name + ' · ' + Math.round(buf.length / 1024) + ' KB · ' + w + '×' + h)
  } else {
    console.log('✘ png   没有拿到 data:image/png 的下载: ' + JSON.stringify(png))
    errors.push('png export failed')
  }
  for (const [k, v] of Object.entries(checks)) console.log((v ? '✔' : '✘') + ' ' + k)
  if (errors.length) {
    console.log('\n控制台错误:')
    for (const e of errors) console.log('  ' + e.split('\n')[0])
  } else {
    console.log('\n控制台无错误')
  }
  console.log('截图: ' + outDir)

  ws.close()
  browser.kill()
  // 临时 profile 可能还被 Chrome 的 crashpad 占着，清不掉也无所谓
  try {
    rmSync(profile, { recursive: true, force: true })
  } catch {
    /* ignore */
  }
  process.exit(errors.length ? 1 : 0)
}

main().catch((e) => {
  console.error(e)
  browser.kill()
  process.exit(1)
})
