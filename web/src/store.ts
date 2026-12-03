// Local preferences for AI copy. Credentials stay in browser storage and request headers.
import { reactive } from 'vue'
import { defaultAiModel, defaultCostOptions, DEFAULT_COPY_READ_TIMEOUT, IMAGE_TIERS, matchesCopyJobProfile, type AiProfile, type CostOptions, type ImageTier } from './api/ai'

export interface Settings {
  aiEnabled: boolean
  aiProfiles: AiProfile[]
  defaultAiProfileId: string
  aiImageTier: ImageTier
}

const SETTINGS_KEY = 'groupreport.settings'
const text = (value: unknown) => typeof value === 'string' ? value : ''
const isRecord = (value: unknown): value is Record<string, unknown> =>
  !!value && typeof value === 'object' && !Array.isArray(value)

export function newAiProfile(id: string): AiProfile {
  return { id, name: '', apiKey: '', aiBaseUrl: '', aiModel: defaultAiModel, costOptions: defaultCostOptions(), streamCopy: true, copyReadTimeout: DEFAULT_COPY_READ_TIMEOUT }
}

export function imageTier(value: unknown): ImageTier {
  return typeof value === 'string' && Object.hasOwn(IMAGE_TIERS, value) ? value as ImageTier : 'balanced'
}

export function copyReadTimeout(value: unknown) {
  return typeof value === 'number' && Number.isInteger(value) && value >= 30 && value <= 600 ? value : DEFAULT_COPY_READ_TIMEOUT
}

export function aiProfileLabel(profile: AiProfile) {
  if (!profile.name) return profile.aiModel || '未命名配置'
  return profile.aiModel && profile.aiModel !== profile.name ? `${profile.name} · ${profile.aiModel}` : profile.name
}

function storedCostOptions(value: unknown): CostOptions {
  const defaults = defaultCostOptions()
  if (!isRecord(value)) return defaults
  const { priceModel, ...options } = value
  const source = text(options.source)
  const automatic = priceModel || (source && source !== 'custom')
  return {
    ...defaults, ...options,
    rates: automatic ? defaults.rates : { ...defaults.rates, ...(isRecord(options.rates) ? options.rates : {}) },
    source: 'custom',
  }
}

export function parseLocalSettings(raw: string | null): Settings {
  const fallback: Settings = { aiEnabled: false, aiProfiles: [], defaultAiProfileId: '', aiImageTier: 'balanced' }
  try {
    const parsed: unknown = JSON.parse(raw ?? 'null')
    if (!isRecord(parsed) || !Array.isArray(parsed.aiProfiles)) return fallback
    const aiProfiles = parsed.aiProfiles.filter(isRecord).map(profile => ({
      id: text(profile.id), name: text(profile.name), apiKey: text(profile.apiKey),
      aiBaseUrl: text(profile.aiBaseUrl), aiModel: text(profile.aiModel), costOptions: storedCostOptions(profile.costOptions),
      streamCopy: profile.streamCopy !== false, copyReadTimeout: copyReadTimeout(profile.copyReadTimeout),
    })).filter(profile => profile.id)
    const defaultAiProfileId = aiProfiles.find(profile => profile.id === parsed.defaultAiProfileId)?.id ?? aiProfiles[0]?.id ?? ''
    return { aiEnabled: Boolean(parsed.aiEnabled), aiProfiles, defaultAiProfileId, aiImageTier: imageTier(parsed.aiImageTier) }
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
  return matches.length === 1 ? matches[0] : undefined
}

export function saveLocalSettings(updated: Settings) {
  for (const profile of updated.aiProfiles) profile.copyReadTimeout = copyReadTimeout(profile.copyReadTimeout)
  localStorage.setItem(SETTINGS_KEY, JSON.stringify(updated))
  Object.assign(settings, updated)
}
