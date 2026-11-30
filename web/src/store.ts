// Local preferences for AI copy. Credentials stay in browser storage and request headers.
import { reactive } from 'vue'
import { costProfileKey, defaultAiModel, defaultCostOptions, matchesCopyJobProfile, type AiProfile, type CostOptions } from './api/ai'

export interface Settings {
  aiEnabled: boolean
  aiProfiles: AiProfile[]
  defaultAiProfileId: string
}

const SETTINGS_KEY = 'groupreport.settings'
const text = (value: unknown) => typeof value === 'string' ? value : ''
const isRecord = (value: unknown): value is Record<string, unknown> =>
  !!value && typeof value === 'object' && !Array.isArray(value)

export function newAiProfile(id: string): AiProfile {
  return { id, name: '', apiKey: '', aiBaseUrl: '', aiModel: defaultAiModel, costOptions: defaultCostOptions() }
}

export function aiProfileLabel(profile: AiProfile) {
  if (!profile.name) return profile.aiModel || '未命名配置'
  return profile.aiModel && profile.aiModel !== profile.name ? `${profile.name} · ${profile.aiModel}` : profile.name
}

function storedCostOptions(value: unknown): CostOptions {
  const defaults = defaultCostOptions()
  if (!isRecord(value)) return defaults
  const { priceModel, ...options } = value
  const automatic = priceModel || text(options.source).startsWith('LiteLLM:')
  return {
    ...defaults, ...options,
    rates: automatic ? defaults.rates : { ...defaults.rates, ...(isRecord(options.rates) ? options.rates : {}) },
    source: 'custom',
  }
}

function migrateProfiles(legacy: Record<string, unknown>): AiProfile[] {
  const costs = isRecord(legacy.aiCostProfiles) ? legacy.aiCostProfiles : {}
  if (!text(legacy.apiKey) && !text(legacy.aiBaseUrl) && !text(legacy.aiModel) && !Object.keys(costs).length) return []
  const active = {
    ...newAiProfile('legacy'), name: '原有配置', apiKey: text(legacy.apiKey),
    aiBaseUrl: text(legacy.aiBaseUrl), aiModel: text(legacy.aiModel) || defaultAiModel,
  }
  const activeKey = costProfileKey(active)
  active.costOptions = storedCostOptions(costs[activeKey])
  const profiles = [active]
  for (const [key, cost] of Object.entries(costs)) {
    if (key === activeKey) continue
    try {
      const pair: unknown = JSON.parse(key)
      if (!Array.isArray(pair) || pair.length !== 2 || !pair.every(part => typeof part === 'string')) continue
      const [aiBaseUrl, aiModel] = pair as [string, string]
      profiles.push({ ...newAiProfile(`legacy-price-${profiles.length}`), aiBaseUrl, aiModel, costOptions: storedCostOptions(cost) })
    } catch { /* Ignore malformed legacy price keys. */ }
  }
  return profiles
}

export function parseLocalSettings(raw: string | null): Settings {
  const fallback: Settings = { aiEnabled: false, aiProfiles: [], defaultAiProfileId: '' }
  try {
    const parsed: unknown = JSON.parse(raw ?? 'null')
    if (!isRecord(parsed)) return fallback
    const aiProfiles = Array.isArray(parsed.aiProfiles) ? parsed.aiProfiles.filter(isRecord).map(profile => ({
      id: text(profile.id), name: text(profile.name), apiKey: text(profile.apiKey),
      aiBaseUrl: text(profile.aiBaseUrl), aiModel: text(profile.aiModel), costOptions: storedCostOptions(profile.costOptions),
    })).filter(profile => profile.id) : migrateProfiles(parsed)
    const defaultAiProfileId = aiProfiles.find(profile => profile.id === parsed.defaultAiProfileId)?.id ?? aiProfiles[0]?.id ?? ''
    return { aiEnabled: Boolean(parsed.aiEnabled), aiProfiles, defaultAiProfileId }
  } catch {
    return fallback
  }
}

function loadSettings() {
  try { return parseLocalSettings(localStorage.getItem(SETTINGS_KEY)) }
  catch { return parseLocalSettings(null) }
}

export const settings = reactive<Settings>(loadSettings())

export function savedCopyJobProfile(config: Record<string, unknown>) {
  const matches = settings.aiProfiles.filter(profile => matchesCopyJobProfile(config, profile))
  if (matches.length === 1) return matches[0]
  return matches.find(profile => profile.id === 'legacy')
}

export function saveLocalSettings(updated: Settings) {
  localStorage.setItem(SETTINGS_KEY, JSON.stringify(updated))
  Object.assign(settings, updated)
}
