// 本地静态预览服务器：把 dist/ 挂到 http://127.0.0.1:4173。
// 额外提供 /mock.json 与 /mock.html（把 mock 报告注入 window 后直接打开报告页），
// 方便在没有后端的情况下检查构建产物。
//
//   node scripts/serve.mjs            # 默认 4173
//   node scripts/serve.mjs 8080

import { createServer } from 'node:http'
import { readFile, stat } from 'node:fs/promises'
import { createReadStream } from 'node:fs'
import { dirname, extname, join, normalize, resolve, sep } from 'node:path'
import { fileURLToPath } from 'node:url'

const here = dirname(fileURLToPath(import.meta.url))
const dist = resolve(here, '..', 'dist')
const mockPath = resolve(here, 'mock.json')
const port = Number(process.argv[2] || process.env.PORT || 4173)

const MIME = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.mjs': 'text/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.svg': 'image/svg+xml',
  '.png': 'image/png',
  '.jpg': 'image/jpeg',
  '.webp': 'image/webp',
  '.woff2': 'font/woff2',
  '.map': 'application/json; charset=utf-8',
  '.ico': 'image/x-icon'
}

function send(res, status, body, type = 'text/plain; charset=utf-8') {
  res.writeHead(status, { 'Content-Type': type, 'Cache-Control': 'no-store' })
  res.end(body)
}

async function exists(p) {
  try {
    const s = await stat(p)
    return s.isFile()
  } catch {
    return false
  }
}

const server = createServer(async (req, res) => {
  const url = new URL(req.url || '/', 'http://localhost')
  let pathname = decodeURIComponent(url.pathname)

  if (pathname === '/mock.json') {
    if (await exists(mockPath)) {
      res.writeHead(200, { 'Content-Type': MIME['.json'], 'Cache-Control': 'no-store' })
      createReadStream(mockPath).pipe(res)
      return
    }
    return send(res, 404, '先运行 npm run mock 生成 mock.json')
  }

  if (pathname === '/health') return send(res, 200, 'ok')

  // 主题接口的假实现：MOCK_API=1 时返回一套「后端主题」，用来验证 /api/themes 合并逻辑。
  // 默认不开，这样默认预览跑的是「后端不可用 → 回落到内置四套」这条路径。
  if (pathname === '/api/themes' && process.env.MOCK_API === '1') {
    res.writeHead(200, { 'Content-Type': MIME['.json'], 'Cache-Control': 'no-store' })
    res.end(
      JSON.stringify({
        themes: [
          {
            id: 'classic',
            name: '经典（后端版）',
            description: '来自后端的主题定义',
            vars: { '--accent': '#f0c060', '--radius': '20px' }
          },
          {
            id: 'dawn',
            name: '黎明',
            description: '只在后端存在的第五套主题',
            vars: {
              '--bg': '#1a1420',
              '--bg-soft': '#221a2b',
              '--panel': '#2a2135',
              '--panel-2': '#332941',
              '--fg': '#f7eef7',
              '--muted': '#a99bb5',
              '--accent': '#ff9e7a',
              '--accent2': '#8fb8ff',
              '--border': 'rgba(255,255,255,0.12)',
              '--radius': '16px',
              '--font': 'system-ui, sans-serif'
            }
          }
        ]
      })
    )
    return
  }

  // 预览环境没有后端：/api/* 明确回 404 JSON，不要回退成 index.html
  // （否则前端会把 HTML 当 JSON 解析，报 "Unexpected token '<'"）
  if (pathname.startsWith('/api/')) {
    res.writeHead(404, { 'Content-Type': MIME['.json'], 'Cache-Control': 'no-store' })
    res.end(JSON.stringify({ error: '预览服务器没有后端', path: pathname }))
    return
  }

  // /preview.html：独立的预览壳（web/preview.html），自己 fetch dist/index.html + mock.json
  if (pathname === '/preview.html') {
    const previewPath = resolve(here, '..', 'preview.html')
    if (!(await exists(previewPath))) return send(res, 404, 'web/preview.html 不存在')
    res.writeHead(200, { 'Content-Type': MIME['.html'], 'Cache-Control': 'no-store' })
    createReadStream(previewPath).pipe(res)
    return
  }

  // /mock.html：把 index.html 的入口脚本前面塞一段注入 mock 的报告
  if (pathname === '/mock.html') {
    const indexPath = join(dist, 'index.html')
    if (!(await exists(indexPath))) return send(res, 404, 'dist 里没有 index.html，请先 npm run build')
    let html = await readFile(indexPath, 'utf8')
    const injection = '<script>window.__REPORT_MOCK__=window.__REPORT_MOCK__||null;</script>' +
      '<script>fetch("./mock.json").then(r=>r.json()).then(d=>{window.__REPORT_MOCK__=d;window.dispatchEvent(new Event("report-mock-ready"));})</script>'
    html = html.replace('</head>', injection + '</head>')
    res.writeHead(200, { 'Content-Type': MIME['.html'], 'Cache-Control': 'no-store' })
    res.end(html)
    return
  }

  if (pathname === '/' || pathname === '') pathname = '/index.html'

  const target = normalize(join(dist, pathname))
  if (!target.startsWith(dist + sep) && target !== dist) {
    return send(res, 403, 'forbidden')
  }

  if (await exists(target)) {
    const type = MIME[extname(target).toLowerCase()] || 'application/octet-stream'
    res.writeHead(200, { 'Content-Type': type })
    createReadStream(target).pipe(res)
    return
  }

  // SPA 回退（hash 路由不需要，但留着方便调试）
  const fallback = join(dist, 'index.html')
  if (await exists(fallback)) {
    res.writeHead(200, { 'Content-Type': MIME['.html'], 'Cache-Control': 'no-store' })
    createReadStream(fallback).pipe(res)
    return
  }

  send(res, 404, 'dist 不存在，请先 npm run build')
})

server.listen(port, '127.0.0.1', () => {
  console.log(`▸ preview: http://127.0.0.1:${port}/`)
  console.log(`▸ mock   : http://127.0.0.1:${port}/mock.html`)
})
