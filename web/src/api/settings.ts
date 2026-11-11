// settings: HTTP resource functions and their response readers.
import { API_BASE, ApiError, readError } from './http'

/**
 * 请后端退出（桌面壳会跟着收工）。
 *
 * 普通标签页模式下没有「窗口进程」可等，这是唯一能秒退的路径：服务端只置一个
 * 进程内的 Event，uvicorn 收到 should_exit 后 orderly 收尾（正在跑的分析会先
 * 落盘或取消，SQLite 正常关闭）。
 *
 * 返回后**页面还在**（浏览器标签不会自己关），所以调用方要自己把界面切成
 * 「已退出」状态，并提示用户关掉这个标签页。
 */
export async function shutdownApp(): Promise<void> {
  let res: Response
  try {
    res = await fetch(API_BASE + '/shutdown', { method: 'POST' })
  } catch {
    throw new ApiError('连不上后端服务，可能已经退出了')
  }
  if (!res.ok) throw new ApiError(await readError(res), res.status)
}
