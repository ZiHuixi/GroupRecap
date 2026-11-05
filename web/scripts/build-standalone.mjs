// 生成「双击就能开」的单文件 HTML：dist/standalone.html
//
// 为什么需要它：dist/ 用的是 ES module（<script type="module" src>），浏览器在
// file:// 协议下会因 CORS 拒绝加载本地模块，双击 index.html 只会得到白屏。
// 这里把 JS 与 CSS 全部内联进一个 .html，file:// 下也能跑。
//
//   node scripts/build-standalone.mjs        # = npm run build:standalone

import { execFileSync } from 'node:child_process'
import { readFileSync, writeFileSync, rmSync, existsSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const here = dirname(fileURLToPath(import.meta.url))
const root = resolve(here, '..')
const OUT_DIR = resolve(root, 'dist-standalone')
const TARGET = resolve(root, 'dist', 'standalone.html')

console.log('▸ 1/3 单文件构建（内联动态 import）…')
execFileSync('npx', ['vite', 'build', '--config', 'vite.standalone.config.ts'], {
  cwd: root,
  stdio: 'inherit',
  shell: process.platform === 'win32'
})

console.log('▸ 2/3 内联 JS / CSS …')
const html = readFileSync(resolve(OUT_DIR, 'index.html'), 'utf8')
const css = readFileSync(resolve(OUT_DIR, 'app.css'), 'utf8')
const js = readFileSync(resolve(OUT_DIR, 'app.js'), 'utf8')

// </script> 与 </style> 出现在字符串里会提前闭合标签，必须转义
const safe = (s) => s.replace(/<\/(script|style)/gi, '<\\/$1')

// 注意：替换值必须用函数形式。字符串形式里 `$&` / `$'` 会被当成「匹配到的内容」
// 展开 —— 而打包产物里恰好有这类字符，结果会把 <script src> 标签插得满篇都是。
let out = html
  .replace(/<link[^>]+rel="stylesheet"[^>]*>/i, () => '<style>\n' + safe(css) + '\n</style>')
  .replace(/<script[^>]*src="[^"]*"[^>]*><\/script>/i, () => '<script type="module">\n' + safe(js) + '\n</script>')

if (!out.includes('<style>') || !out.includes(safe(js).slice(0, 80))) {
  console.error('✘ 内联失败：模板里没找到 <link rel=stylesheet> 或 <script src>')
  process.exit(1)
}

out = out.replace('<head>', () => '<head>\n    <meta name="generator" content="groupreport-web standalone">')

// 数据占位：后端出「自包含 HTML」（GET /api/report/{id}/html）时，会把下面这
// 个带引号的字符串整体替换成报告 JSON。带引号是必须的——单独一个裸标识符在
// 没被替换时会抛 ReferenceError，整页白屏；写成字符串则只是个无害的值，
// 前端 looksLikeReport() 判为假，正常显示上传页。
out = out.replace('</body>', () =>
  '  <script>window.__REPORT_MOCK__ = "__GROUPREPORT_DATA__";</script>\n  </body>'
)

if (!out.includes('__GROUPREPORT_DATA__')) {
  console.error('✘ 没插进数据占位符：模板里找不到 </body>')
  process.exit(1)
}

console.log('▸ 3/3 写入 ' + TARGET)
writeFileSync(TARGET, out, 'utf8')

try {
  if (existsSync(OUT_DIR)) rmSync(OUT_DIR, { recursive: true, force: true })
} catch {
  /* 临时目录删不掉无所谓 */
}

const kb = (n) => Math.round(n / 1024) + ' KB'
console.log('✔ dist/standalone.html  ' + kb(Buffer.byteLength(out)) + '（JS ' + kb(js.length) + ' + CSS ' + kb(css.length) + '）')
