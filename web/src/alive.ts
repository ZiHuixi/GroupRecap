// 前端心跳：告诉后端「这个页面还活着」。
//
// 桌面壳（app/launcher.py）靠它判断窗口关没关 —— --app 模式下能等浏览器进程，
// 但普通标签页 / 驻留型浏览器拿不到，只能靠页面自己敲门。后端只记一个时间戳，
// 连着几分钟没人敲就认为窗口已关，于是进程退出、端口释放。
//
// 三条设计约束：
//  1. 只在 http(s) 下启用。单文件 report.html 是 file:// 打开的，那里没有
//     后端可敲（敲了也是失败请求），而它又会在用户机器上躺很久。
//  2. 失败一律吞掉。心跳是「锦上添花」，任何异常都不该在界面上留下痕迹；
//     后端没起、被防火墙拦、机器休眠都只会让这一拍丢掉。
//  3. 页面重新可见时立刻补一拍。后台标签页的定时器会被浏览器压到 1 分钟
//     甚至更久（intensive throttling），切回来时先报个到，免得后端以为
//     人走了。

const INTERVAL_MS = 10_000

let timer: number | undefined
let started = false

async function beat(): Promise<void> {
  try {
    await fetch('/api/alive', { cache: 'no-store', keepalive: true })
  } catch {
    // 后端没起 / 正在退出 / 网络抖动：都当这一拍没发生
  }
}

/** 起心跳（幂等，重复调用只留一个定时器）。 */
export function startHeartbeat(): void {
  if (started) return
  if (typeof window === 'undefined') return
  const proto = window.location.protocol
  if (proto !== 'http:' && proto !== 'https:') return
  started = true
  void beat()
  timer = window.setInterval(() => void beat(), INTERVAL_MS)
  //: 从后台切回前台时立刻补一拍：定时器被节流时这里是唯一的及时信号
  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'visible') void beat()
  })
}

/** 停心跳（测试用；正常进程里不需要）。 */
export function stopHeartbeat(): void {
  if (timer !== undefined) window.clearInterval(timer)
  timer = undefined
  started = false
}
