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

/** 寻址档。uin=明文 QQ 号，key=假名，hmac=服务端密钥算的摘要。 */
export interface AddressingState {
  addressing: 'uin' | 'key' | 'hmac'
  modes: string[]
  has_key: boolean
}

function readAddressing(data: unknown): AddressingState {
  const raw = (data ?? {}) as Record<string, unknown>
  const mode = String(raw.addressing ?? '')
  const modes = Array.isArray(raw.modes) ? raw.modes.map(String) : []
  return {
    addressing: (mode === 'key' || mode === 'hmac' ? mode : 'uin') as AddressingState['addressing'],
    modes,
    has_key: Boolean(raw.has_key)
  }
}

/**
 * 读个人页寻址档。
 *
 * 这一档存在**服务端**（本机 SQLite），不是浏览器偏好：hmac 档的密钥要跟着
 * 报告一起用，换个浏览器也得是同一套地址。
 */
export async function fetchAddressing(): Promise<AddressingState> {
  let res: Response
  try {
    res = await fetch(API_BASE + '/settings/member-addressing')
  } catch {
    throw new ApiError('连不上后端服务')
  }
  if (!res.ok) throw new ApiError(await readError(res), res.status)
  try {
    return readAddressing(await res.json())
  } catch {
    throw new ApiError('寻址档读不出来')
  }
}

/** 改寻址档。hmac 档第一次开启时服务端自己生成密钥并留着复用。 */
export async function saveAddressing(mode: string): Promise<AddressingState> {
  let res: Response
  try {
    res = await fetch(API_BASE + '/settings/member-addressing', {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ addressing: mode })
    })
  } catch {
    throw new ApiError('连不上后端服务')
  }
  if (!res.ok) throw new ApiError(await readError(res), res.status)
  try {
    return readAddressing(await res.json())
  } catch {
    throw new ApiError('寻址档改不动')
  }
}
