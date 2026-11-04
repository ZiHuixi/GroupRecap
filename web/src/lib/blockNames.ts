// 分析项 → 展示名的对照表。
//
// 为什么需要它：后端给的 `name` 是**中性 label**（「按消息条数」），拿它当卡片标题
// 太素；报告页要的是「话痨榜」这种有梗的名字。但只有**值得起趣味名**的那几项才配
// 文案 —— 其余项（「24 小时分布」「三元环」）本来就是描述性的，硬起花名反而看不懂，
// 所以它们直接用后端的中性 name。
//
// 铁律：这张表只管**展示文案**，绝不参与取舍。用户在 plan 里改过的 title 永远优先
// （后端把它落在 entry.title 上），这里只做「用户没改过时」的兜底。
//
// 名字是 v2 的 insight id（`msg.count` / `meme.hot` 这种）。旧榜名（talkative /
// characters / …）已随 leaderboards 一起下架，别再把它们加回来。

import type { BlockItem } from '../types'

export interface BlockName {
  /** 趣味名 */
  title: string
  /** 数值单位（后端 payload 里也有 unit，这里是「没写单位时」的兜底） */
  unit: string
  /** 一句话说明：这个榜在比什么 */
  hint: string
}

/** 只给值得起趣味名的项配文案；没配的项用后端的中性 name。 */
export const BLOCK_NAMES: Record<string, BlockName> = {
  'msg.count': { title: '话痨榜', unit: '条', hint: '谁最能说' },
  'msg.chars': { title: '字数榜', unit: '字', hint: '谁打得字最多' },
  'msg.longPost': { title: '长文王', unit: '字', hint: '谁爱发长篇大论' },
  'media.imageCount': { title: '图片狂魔', unit: '张', hint: '谁发的图最多' },
  'social.forward': { title: '合并转发王', unit: '次', hint: '谁转发的合并转发最多' },
  'social.replySent': { title: '回复狂', unit: '次', hint: '谁最爱回复别人' },
  'social.replyRecv': { title: '被回复最多', unit: '次', hint: '谁最常被别人回复' },
  'social.atSent': { title: '艾特狂', unit: '次', hint: '谁最爱 @ 人' },
  'social.atRecv': { title: '被艾特最多', unit: '次', hint: '谁最常被 @' },
  'emoji.count': { title: '表情帝', unit: '个', hint: '谁打的 emoji 最多' },
  'social.linkCount': { title: '链接分享王', unit: '条', hint: '谁最爱发链接' },
  'time.night': { title: '深夜党', unit: '条', hint: '谁的深夜发言最多' },
  'time.early': { title: '早起鸟', unit: '条', hint: '谁最爱清早发言' },
  'msg.recall': { title: '手滑榜', unit: '次', hint: '谁最爱撤回消息' },
  'media.fileSize': { title: '文件大户', unit: 'MB', hint: '谁发的文件最占地方' },
  'social.interactSent': { title: '爱互动', unit: '次', hint: '谁最爱戳别人' },
  'social.interactRecv': { title: '被互动最多', unit: '次', hint: '谁最常被戳' },
  'meme.repeat': { title: '复读榜', unit: '条', hint: '谁的话最常被大家跟着复读' },
  'meme.chain': { title: '接龙榜', unit: '条', hint: '谁最爱起头接龙' },
  'meme.hot': { title: '梗榜', unit: '条', hint: '群里出现次数最多的梗' }
}

/** 这一项有没有配趣味名（没配的项在取舍页里不该显示「恢复默认标题」）。 */
export function hasBlockName(id: string): boolean {
  return Object.prototype.hasOwnProperty.call(BLOCK_NAMES, id)
}

/**
 * 展示标题。优先级：**用户改过的 title** > 趣味名 > 后端中性 name > id。
 * 后端只在用户改过时才写 entry.title，所以有这个字段就一定是用户的意图。
 */
export function blockTitle(id: string, entry?: BlockItem | null): string {
  const custom = typeof entry?.title === 'string' ? entry.title.trim() : ''
  if (custom) return custom
  const known = BLOCK_NAMES[id]
  if (known) return known.title
  const neutral = typeof entry?.name === 'string' ? entry.name.trim() : ''
  return neutral || id
}

/** 展示单位。优先级：用户改过的 unit > payload 的 unit > 对照表 > 空串。 */
export function blockUnit(id: string, entry?: BlockItem | null): string {
  const custom = typeof entry?.unit === 'string' ? entry.unit.trim() : ''
  if (custom) return custom
  const payload = entry?.payload
  const fromPayload = payload && typeof payload['unit'] === 'string' ? String(payload['unit']).trim() : ''
  if (fromPayload) return fromPayload
  return BLOCK_NAMES[id]?.unit ?? ''
}

/** 卡片标题下面那行小字。没配文案的项给空串（后端 desc 更适合放取舍页）。 */
export function blockHint(id: string): string {
  return BLOCK_NAMES[id]?.hint ?? ''
}
