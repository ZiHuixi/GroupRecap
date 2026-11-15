// Local preferences and the current analysis identity.
import {reactive,ref,watch} from 'vue'
import type { CostOptions } from './api/ai'

/* ------------------------------------------------------------------ 设置 */

/** 头像来源。api = 只走腾讯接口（默认）；zip = 只用上传的头像包；auto = 有包用包、没包走接口。
 *  放在设置里而不是参数面板里：它是「这台机器上的用户偏好」，不是这份报告的统计口径。
 *  注意 zip 那一档不是默认：绝大多数群根本没导过头像包。 */
export type AvatarSource = "api" | "zip" | "auto" | "none"

export interface Settings {
  aiEnabled: boolean
  apiKey: string
  aiBaseUrl: string
  aiModel: string
  aiCostProfiles: Record<string, CostOptions>
  avatarSource: AvatarSource
}

const SETTINGS_KEY = 'groupreport.settings'

function loadSettings(): Settings {
  const fallback: Settings = { aiEnabled: false, apiKey: '', aiBaseUrl: '', aiModel: 'gpt-4o-mini', aiCostProfiles: {}, avatarSource: 'api' }
  try {
    const raw = localStorage.getItem(SETTINGS_KEY)
    if (!raw) return fallback
    const parsed = JSON.parse(raw) as Partial<Settings>
    return {
      aiEnabled: Boolean(parsed.aiEnabled),
      apiKey: typeof parsed.apiKey === 'string' ? parsed.apiKey : '',
      aiBaseUrl: typeof parsed.aiBaseUrl === 'string' ? parsed.aiBaseUrl : '',
      aiModel: typeof parsed.aiModel === 'string' && parsed.aiModel ? parsed.aiModel : 'gpt-4o-mini',
      aiCostProfiles: parsed.aiCostProfiles && typeof parsed.aiCostProfiles === 'object' && !Array.isArray(parsed.aiCostProfiles) ? parsed.aiCostProfiles : {},
      avatarSource:
        parsed.avatarSource === 'zip' || parsed.avatarSource === 'auto' || parsed.avatarSource === 'none'
          ? parsed.avatarSource
          : 'api'
    }
  } catch {
    return fallback
  }
}

export const settings = reactive<Settings>(loadSettings())

watch(
  settings,
  (val) => {
    try {
      localStorage.setItem(SETTINGS_KEY, JSON.stringify(val))
    } catch {
      /* 隐私模式 / 配额满：忽略，不影响使用 */
    }
  },
  { deep: true }
)

export const reportId=ref('')
