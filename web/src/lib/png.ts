// PNG 导出：纯浏览器实现，不依赖 html2canvas / 任何截图库。
//
// 管线（对应 docs/UX-UPGRADE-PLAN.md §3.7）：
//   1. 克隆目标 DOM
//   2. 内联所有 CSS（遍历 document.styleSheets，把规则拼成 <style>）
//   3. 所有 <img> 的 src 转 data URI（canvas 画一遍）
//   4. 包进 <svg><foreignObject>
//   5. new Image() 加载 → canvas.drawImage → toDataURL('image/png')
//   6. 触发下载
//
// 已知边界：跨域图片会污染 canvas，这里自动降级为占位色块；系统字体不内嵌
// （SVG foreignObject 由浏览器渲染，直接用本机字体，效果与页面一致）。

export interface PngOptions {
  /** 导出文件名（不含扩展名） */
  filename?: string
  /** 渲染像素比，默认 2（Retina 清晰度） */
  scale?: number
  /** 背景色；不传则读节点计算样式的 background-color */
  background?: string
  /** 左右内边距（px，逻辑像素） */
  padding?: number
  /** 最大画布边长，超过会按比例缩小（避免 canvas 面积超限） */
  maxSide?: number
}

const SVG_NS = 'http://www.w3.org/2000/svg'
const XHTML_NS = 'http://www.w3.org/1999/xhtml'

/** 把任意字符串安全地变成 btoa 能吃的二进制串（含中文）。 */
function toBase64(input: string): string {
  const bytes = new TextEncoder().encode(input)
  let binary = ''
  const chunk = 0x8000
  for (let i = 0; i < bytes.length; i += chunk) {
    binary += String.fromCharCode(...bytes.subarray(i, i + chunk))
  }
  return btoa(binary)
}

/** 收集页面里所有样式表的规则文本。跨域表读不到 cssRules 就跳过。 */
export function collectCss(): string {
  const parts: string[] = []
  const sheets = Array.from(document.styleSheets)
  for (const sheet of sheets) {
    let rules: CSSRuleList | null = null
    try {
      rules = sheet.cssRules
    } catch {
      // 跨域样式表（例如外部字体 CDN）：读不到就跳过。本项目无外部 CDN。
      continue
    }
    if (!rules) continue
    for (const rule of Array.from(rules)) {
      const text = rule.cssText
      if (text) parts.push(text)
    }
  }
  // SVG foreignObject 内没有 <body> 的 UA 默认样式，补几条必要的重置
  parts.push(
    '*,*::before,*::after{box-sizing:border-box}',
    'body{margin:0}',
    'img{max-width:100%}'
  )
  return parts.join('\n')
}

/** 把一张图片转成 data URI；失败时返回空串（调用方用占位块兜底）。 */
function imageToDataUrl(src: string, width: number, height: number): Promise<string> {
  return new Promise((resolve) => {
    if (!src) return resolve('')
    if (src.startsWith('data:')) return resolve(src)
    const img = new Image()
    img.crossOrigin = 'anonymous'
    img.decoding = 'sync'
    img.onload = () => {
      try {
        const w = Math.max(1, Math.round(width || img.naturalWidth || 64))
        const h = Math.max(1, Math.round(height || img.naturalHeight || 64))
        const canvas = document.createElement('canvas')
        canvas.width = w
        canvas.height = h
        const ctx = canvas.getContext('2d')
        if (!ctx) return resolve('')
        ctx.drawImage(img, 0, 0, w, h)
        resolve(canvas.toDataURL('image/png'))
      } catch {
        resolve('') // 被 canvas 污染（跨域）
      }
    }
    img.onerror = () => resolve('')
    img.src = src
  })
}

async function inlineImages(root: HTMLElement): Promise<void> {
  const images = Array.from(root.querySelectorAll('img'))
  await Promise.all(
    images.map(async (img) => {
      const rect = img.getBoundingClientRect()
      const dataUrl = await imageToDataUrl(
        img.currentSrc || img.src,
        rect.width || img.width,
        rect.height || img.height
      )
      if (dataUrl) {
        img.setAttribute('src', dataUrl)
        img.removeAttribute('srcset')
        img.removeAttribute('loading')
      } else {
        // 降级：换成同尺寸的占位块，避免整张图导出失败
        const holder = document.createElement('span')
        holder.setAttribute(
          'style',
          `display:inline-flex;align-items:center;justify-content:center;width:${Math.max(32, Math.round(rect.width || 48))}px;height:${Math.max(32, Math.round(rect.height || 48))}px;border-radius:50%;background:rgba(140,140,160,.35);color:#fff;font-size:12px`
        )
        holder.textContent = '头'
        img.replaceWith(holder)
      }
    })
  )
}

/** 去掉克隆体里不该出现在图里的东西（悬浮按钮、输入框光晕等）。 */
function stripNoise(root: HTMLElement): void {
  root.querySelectorAll('[data-png-hide]').forEach((el) => el.remove())
  root.querySelectorAll('input,textarea,select').forEach((el) => {
    const span = document.createElement('span')
    span.textContent = (el as HTMLInputElement).value ?? ''
    el.replaceWith(span)
  })
}

function canvasLimitScale(width: number, height: number, scale: number, maxSide: number): number {
  let s = scale
  const longest = Math.max(width, height) * s
  if (longest > maxSide) s = Math.max(0.5, (s * maxSide) / longest)
  // 浏览器 canvas 总面积上限约 268M 像素，留一半余量
  const maxArea = 134_000_000
  if (width * s * height * s > maxArea) {
    s = Math.sqrt(maxArea / (width * height))
  }
  return Math.max(0.3, s)
}

/** 核心：把 DOM 节点画成一张 PNG dataURL。 */
export async function domToPngDataUrl(node: HTMLElement, options: PngOptions = {}): Promise<string> {
  const scale = options.scale ?? 2
  const padding = options.padding ?? 0
  const rect = node.getBoundingClientRect()
  const width = Math.ceil(rect.width || node.offsetWidth || 1200)
  const height = Math.ceil(node.scrollHeight || rect.height || 800)

  // 1) 克隆
  const clone = node.cloneNode(true) as HTMLElement
  stripNoise(clone)
  await inlineImages(clone)

  // 2) 内联 CSS
  const style = document.createElement('style')
  style.textContent = collectCss()

  // 3) 计算好的样式没法整棵树复制，关键属性显式落到根节点上
  const computed = getComputedStyle(node)
  const bg = options.background || computed.backgroundColor || '#0d1017'
  const fg = computed.color || '#f2f4f8'
  const font = computed.fontFamily || 'sans-serif'

  const wrapper = document.createElement('div')
  wrapper.setAttribute('xmlns', XHTML_NS)
  wrapper.style.cssText = [
    `width:${width}px`,
    `padding:${padding}px`,
    `background:${bg === 'rgba(0, 0, 0, 0)' ? 'transparent' : bg}`,
    `color:${fg}`,
    `font-family:${font}`,
    'box-sizing:border-box'
  ].join(';')
  wrapper.appendChild(style)
  wrapper.appendChild(clone)

  // 4) 包进 SVG
  const svg =
    `<svg xmlns="${SVG_NS}" width="${width + padding * 2}" height="${height + padding * 2}" viewBox="0 0 ${width + padding * 2} ${height + padding * 2}">` +
    `<foreignObject x="0" y="0" width="${width + padding * 2}" height="${height + padding * 2}">` +
    new XMLSerializer().serializeToString(wrapper) +
    '</foreignObject></svg>'

  const svgUrl = 'data:image/svg+xml;base64,' + toBase64(svg)

  // 5) 画到 canvas
  const finalScale = canvasLimitScale(width + padding * 2, height + padding * 2, scale, options.maxSide ?? 12000)
  const canvas = document.createElement('canvas')
  canvas.width = Math.round((width + padding * 2) * finalScale)
  canvas.height = Math.round((height + padding * 2) * finalScale)
  const ctx = canvas.getContext('2d')
  if (!ctx) throw new Error('当前浏览器不支持 canvas')

  ctx.fillStyle = bg === 'rgba(0, 0, 0, 0)' ? '#ffffff' : bg
  ctx.fillRect(0, 0, canvas.width, canvas.height)
  ctx.scale(finalScale, finalScale)

  const image = await loadSvgImage(svgUrl)
  ctx.drawImage(image, 0, 0, width + padding * 2, height + padding * 2)

  return canvas.toDataURL('image/png')
}

function loadSvgImage(url: string): Promise<HTMLImageElement> {
  return new Promise((resolve, reject) => {
    const img = new Image()
    img.decoding = 'sync'
    img.onload = () => resolve(img)
    img.onerror = () => reject(new Error('SVG 渲染失败（页面里可能引用了不可内联的资源）'))
    img.src = url
  })
}

/** dataURL → Blob（导出 PNG 改成「浏览器画、后端存」时需要它）。 */
export function dataUrlToBlob(dataUrl: string): Blob {
  const [header, payload = ''] = dataUrl.split(',')
  const mime = /data:([^;]+)/.exec(header)?.[1] ?? 'application/octet-stream'
  const binary = atob(payload)
  const bytes = new Uint8Array(binary.length)
  for (let i = 0; i < binary.length; i += 1) bytes[i] = binary.charCodeAt(i)
  return new Blob([bytes], { type: mime })
}

export function downloadDataUrl(dataUrl: string, filename: string): void {
  const a = document.createElement('a')
  a.href = dataUrl
  a.download = filename
  document.body.appendChild(a)
  a.click()
  a.remove()
}

export function safeFilename(name: string, fallback = '报告'): string {
  const cleaned = (name || '')
    .replace(/[\\/:*?"<>|\r\n\t]/g, '_')
    .replace(/\s+/g, ' ')
    .trim()
    .slice(0, 60)
  return cleaned || fallback
}

/** 一步到位：导出并下载。返回 PNG 字节数（估算，base64 长度 * 3/4）。 */
export async function exportNodeToPng(node: HTMLElement, options: PngOptions = {}): Promise<number> {
  const dataUrl = await domToPngDataUrl(node, options)
  const base64 = dataUrl.split(',')[1] ?? ''
  downloadDataUrl(dataUrl, (options.filename || 'groupreport') + '.png')
  return Math.round((base64.length * 3) / 4)
}
