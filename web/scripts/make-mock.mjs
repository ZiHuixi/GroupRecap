// 生成 scripts/mock.json：一份覆盖前端 BOARD_ORDER 全部 24 个榜单 + 24 小时 + 30 位成员的假报告。
// 用途：本地预览 / 回归自检（web/serve.mjs 会把它挂到 /mock.json）。
//
//   node scripts/make-mock.mjs
//
// 注意：不依赖任何第三方包；1x1 PNG 头像由本脚本按 PNG 规范实时生成。

import { writeFileSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { deflateSync } from 'node:zlib'

const here = dirname(fileURLToPath(import.meta.url))

/* ------------------------------------------------------------ 1x1 PNG */

const CRC_TABLE = (() => {
  const table = new Uint32Array(256)
  for (let n = 0; n < 256; n += 1) {
    let c = n
    for (let k = 0; k < 8; k += 1) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1
    table[n] = c >>> 0
  }
  return table
})()

function crc32(buf) {
  let c = 0xffffffff
  for (const byte of buf) c = CRC_TABLE[(c ^ byte) & 0xff] ^ (c >>> 8)
  return (c ^ 0xffffffff) >>> 0
}

function chunk(type, data) {
  const len = Buffer.alloc(4)
  len.writeUInt32BE(data.length, 0)
  const typeBuf = Buffer.from(type, 'ascii')
  const crc = Buffer.alloc(4)
  crc.writeUInt32BE(crc32(Buffer.concat([typeBuf, data])), 0)
  return Buffer.concat([len, typeBuf, data, crc])
}

function onePixelPng(r, g, b) {
  const sig = Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a])
  const ihdr = Buffer.alloc(13)
  ihdr.writeUInt32BE(1, 0) // width
  ihdr.writeUInt32BE(1, 4) // height
  ihdr[8] = 8 // bit depth
  ihdr[9] = 2 // color type: truecolor
  ihdr[10] = 0 // compression
  ihdr[11] = 0 // filter
  ihdr[12] = 0 // interlace
  const raw = Buffer.from([0, r, g, b])
  const idat = deflateSync(raw, { level: 9 })
  return Buffer.concat([sig, chunk('IHDR', ihdr), chunk('IDAT', idat), chunk('IEND', Buffer.alloc(0))])
}

const AVATAR_DATA_URI = 'data:image/png;base64,' + onePixelPng(232, 179, 75).toString('base64')

/* ------------------------------------------------------------ 假数据 */

const NAMES = [
  '永雏晦夕', 'B服 琴柳我老婆', '青柠气泡水', '图书馆战神', '夜班司机',
  '差不多得了', '海盐芝士', '三分钟热度', '凌晨三点半', '大脸猫',
  '风蚀蘑菇', '不吃香菜', '咖啡因依赖', '键盘侠本侠', '摆烂研究所',
  '一颗土豆', '月亮不睡我不睡', '铁皮罐头', '小天才', '透明的雨',
  '芒果糯米饭', '路过的假面', '打工人007', '晚风与你', '白噪音',
  '会飞的鱼', '秃头小宝贝', '半糖去冰', '柠檬精', '废柴联盟'
]

const UINS = NAMES.map((_, i) => String(3131352968 + i * 137))

const now = new Date('2026-10-20T12:00:00+08:00')

function iso(daysAgo) {
  const d = new Date(now.getTime() - daysAgo * 86400000)
  return d.toISOString().replace('Z', '+08:00')
}

function dt(daysAgo) {
  const d = new Date(now.getTime() - daysAgo * 86400000)
  const pad = (n) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`
}

const senders = NAMES.map((name, i) => ({
  key: 'u' + i,
  uin: UINS[i],
  name,
  title: i % 5 === 0 ? ['龙王', '首席摸鱼官', '夜话主持', '梗王', '图库管理员'][Math.floor(i / 5) % 5] : '',
  aliases: i % 3 === 0 ? [name.slice(0, 2) + '酱', '老' + name.slice(0, 1)] : [],
  group_cards: [name],
  nicknames: i % 4 === 1 ? [name + '（小号）'] : [],
  remarks: i % 6 === 2 ? ['群友备注：' + name] : [],
  message_count: 4363 - i * 118,
  analyzed_messages: Math.max(1, 3600 - i * 92),
  is_bot: false
}))

// 两个 bot（用于「被过滤的 bot」展示）
senders.push({
  key: 'bot0',
  uin: '10001',
  name: 'QQ群助手',
  title: '',
  aliases: [],
  group_cards: [],
  nicknames: [],
  remarks: [],
  message_count: 8921,
  analyzed_messages: 0,
  is_bot: true
})
senders.push({
  key: 'bot1',
  uin: '10002',
  name: '签到机器人',
  title: '',
  aliases: [],
  group_cards: [],
  nicknames: [],
  remarks: [],
  message_count: 1508,
  analyzed_messages: 0,
  is_bot: true
})

const avatars = {}
for (let i = 0; i < UINS.length; i += 1) avatars[UINS[i]] = AVATAR_DATA_URI

/* --- entries 榜 ------------------------------------------------- */

const ENTRY_BOARDS = [
  ['talkative', '话痨榜', '条', 4363],
  ['characters', '字数榜', '字', 1284000],
  ['long_winded', '长文王', '字', 4820],
  ['repeater', '复读机', '次', 512],
  ['image_lover', '图片狂魔', '张', 2876],
  ['forward_king', '合并转发王', '次', 344],
  ['replier', '回复狂', '次', 6210],
  ['replied', '被回复最多', '次', 5980],
  ['at_sender', '艾特狂', '次', 2103],
  ['at_received', '被艾特最多', '次', 1888],
  ['emoji_king', '表情帝', '个', 9420],
  ['link_sharer', '链接分享王', '条', 421],
  ['night_owl', '深夜党', '条', 1206],
  ['early_bird', '早起鸟', '条', 733],
  ['recall', '手滑榜', '次', 96],
  ['storage', '文件大户', 'MB', 15420.5],
  ['image_count', '图片最多', '张', 3102]
]

const leaderboards = {}

for (const [key, title, unit, base] of ENTRY_BOARDS) {
  const count = Math.min(10, NAMES.length)
  const entries = []
  for (let i = 0; i < count; i += 1) {
    const idx = (i * 7) % NAMES.length
    const value = Math.max(1, Math.round(base * (1 - i * 0.085)))
    entries.push({
      rank: i + 1,
      name: NAMES[idx],
      uin: UINS[idx],
      sender_key: 'u' + idx,
      value,
      display: unit === 'MB' ? value.toLocaleString('zh-CN') + ' MB' : value.toLocaleString('zh-CN') + ' ' + unit,
      message_count: value
    })
  }
  leaderboards[key] = { title, unit, entries }
}

/* --- 特殊榜 ----------------------------------------------------- */

leaderboards.chain = {
  title: '接龙榜',
  unit: '次',
  items: [
    {
      text: '新年快乐',
      count: 21,
      senders: 20,
      duration_s: 1701,
      start: dt(292),
      initiator: NAMES[1],
      initiator_uin: UINS[1],
      participants: UINS.slice(0, 20)
    },
    {
      text: '收到',
      count: 18,
      senders: 17,
      duration_s: 9,
      start: dt(120),
      initiator: NAMES[4],
      initiator_uin: UINS[4],
      participants: UINS.slice(0, 17)
    },
    {
      text: '有内鬼，停止交易',
      count: 14,
      senders: 13,
      duration_s: 240,
      start: dt(58),
      initiator: NAMES[9],
      initiator_uin: UINS[9],
      participants: UINS.slice(0, 13)
    }
  ]
}

leaderboards.meme = {
  title: '梗榜',
  unit: '条',
  items: [
    {
      text: '我去不早说',
      count: 30,
      senders: 20,
      span_h: 6286,
      days: 16,
      score: 123.9,
      verdict: '梗',
      first: dt(88),
      last: dt(2),
      slots: { left: ['我去', '不早知道啊'], right: ['早说啊', ''] }
    },
    {
      text: '差不多得了',
      count: 24,
      senders: 15,
      span_h: 3024,
      days: 9,
      score: 88.4,
      verdict: '口头禅',
      first: dt(41),
      last: dt(1),
      slots: { left: ['差不多'], right: ['得了'] }
    },
    {
      text: '这不是巧了吗',
      count: 11,
      senders: 9,
      span_h: 210,
      days: 3,
      score: 31.2,
      verdict: '待定',
      first: dt(12),
      last: dt(3),
      slots: { left: [], right: [] }
    }
  ]
}

leaderboards.biggest_file = {
  title: '单文件最大',
  unit: 'MB',
  items: [
    { name: NAMES[2], uin: UINS[2], filename: '《牛来》.mp4', mb: 1560.6, ts: dt(70) },
    { name: NAMES[11], uin: UINS[11], filename: '年会录像_final_final.mp4', mb: 842.1, ts: dt(200) },
    { name: NAMES[17], uin: UINS[17], filename: '全家桶.zip', mb: 388.4, ts: dt(33) }
  ]
}

/* --- 分布 ------------------------------------------------------- */

const hourDistribution = [
  120, 64, 38, 22, 18, 26, 88, 240, 520, 780, 960, 1180,
  1420, 1560, 1380, 1200, 1105, 980, 1240, 1620, 2080, 1960, 1240, 620
]

const monthDistribution = [4200, 5100, 6400, 5200, 7300, 8100, 9200, 8800, 6900, 5400, 6100, 5800]

const weekdayDistribution = [11200, 10800, 11400, 11900, 12600, 13200, 10100]

/* --- topWords --------------------------------------------------- */

const WORDS = [
  ['一个', 1137, false], ['就是', 988, false], ['真的', 921, false], ['这个', 874, false],
  ['哈哈', 812, false], ['没事', 733, false], ['感觉', 690, false], ['可以', 655, false],
  ['确实', 611, false], ['没有', 588, false], ['今天', 542, false], ['什么', 511, false],
  ['我们', 486, false], ['还是', 442, false], ['已经', 401, false], ['这样', 388, false],
  ['然后', 355, false], ['知道', 330, false], ['有点', 312, false], ['直接', 298, false],
  ['笑死', 271, false], ['收到', 244, false], ['晚安', 221, false], ['早八', 198, false],
  ['摸鱼', 176, false], ['冲', 158, false], ['卷', 141, false], ['摆烂', 129, false],
  ['[旺柴]', 118, true], ['[捂脸]', 96, true], ['[裂开]', 74, true], ['[吃瓜]', 61, true]
]

function makeWords(list, seedShift = 0) {
  return list.map((item, i) => {
    const [word, freq, isEmoji] = item
    const idx = (i * 3 + seedShift) % NAMES.length
    return {
      rank: i + 1,
      word,
      freq,
      length: Array.from(word).length,
      isSingleChar: Array.from(word).length === 1,
      isEmoji,
      topSender: UINS[idx],
      topSenderName: NAMES[idx],
      sample: `…${word}…${word}…`
    }
  })
}

const report = {
  meta: {
    group_name: '摆烂研究所',
    group_id: '123456789',
    group_avatar: AVATAR_DATA_URI,
    title: '摆烂研究所 · 2026 年度报告',
    exporter: 'QCE',
    qce_version: '4.2.1',
    source_file: '群聊导出_2026.json',
    source_bytes: 128_450_112,
    streamed: true,
    time_range: {
      start: iso(299.6),
      end: iso(0),
      days: 299.6
    },
    total_messages: 81016,
    analyzed_messages: 66131,
    filter: {
      totalInput: 81016,
      kept: 66131,
      textMessages: 49833,
      textlessKept: 16298,
      droppedTotal: 14885,
      dropped: { system: 4456, bot: 10429 },
      bots: [
        {
          key: 'bot0',
          name: 'QQ群助手',
          uin: '10001',
          message_count: 8921,
          reasons: ['消息频率稳定到毫秒', '内容 100% 重复模板', '无互动行为']
        },
        {
          key: 'bot1',
          name: '签到机器人',
          uin: '10002',
          message_count: 1508,
          reasons: ['每日固定时间点触发', '只发送签到卡片']
        }
      ]
    },
    identity: {
      senders: NAMES.length,
      multi_card_count: 11,
      merged_identities: []
    },
    timings: { load: 2.9, total: 12.3 },
    generated_at: '2026-10-20 12:00:03',
    warnings: ['部分消息缺少时间戳，已按文件顺序推断']
  },
  leaderboards,
  topWords: makeWords(WORDS, 0),
  topWordsNoRepeat: makeWords(WORDS.filter((_, i) => i % 2 === 0), 3),
  hourDistribution,
  monthDistribution,
  weekdayDistribution,
  avatars,
  senders
}

const out = resolve(here, 'mock.json')
writeFileSync(out, JSON.stringify(report, null, 2), 'utf8')

const boardCount = Object.keys(leaderboards).length
const entryCount = Object.values(leaderboards).filter((b) => Array.isArray(b.entries)).length
const itemCount = Object.values(leaderboards).filter((b) => Array.isArray(b.items)).length
console.log(`✔ ${out}`)
console.log(`  ${(Buffer.byteLength(JSON.stringify(report)) / 1024).toFixed(1)} KB · ${boardCount} 个榜单（${entryCount} entries / ${itemCount} items）· ${senders.length} 位成员 · ${hourDistribution.length} 小时`)
