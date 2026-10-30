/* 年报数据目录（浏览器侧）—— 与 docs/DATA-CATALOG.md v1 逐条对应。
 * 60 块 = 44 现有 + 16 待产。模板的 manifest 必须对这 60 块逐一表态
 * （supports ∪ unsupported = 全集，两者不相交）。
 * 这份文件是模板标准的运行时数据，改块 ID 等于改契约。 */
(function () {
  "use strict";

  var B = function (id, name, kind, opts) {
    var o = opts || {};
    return {
      id: id,
      name: name,
      domain: id.split(".")[0],
      kind: kind,                       // 渲染器选择用的形状提示
      avail: o.avail || "live",         // live = 候选包里有；pending = 待产
      levels: o.levels || ["board"],    // 允许的取舍粒度
      required: !!o.required,           // 不可关（group.profile）
      note: o.note || ""
    };
  };

  var ENTRIES = ["board", "row", "cell"];

  var blocks = [
    // ---- group.（7）
    B("group.profile", "群身份", "profile", { required: true }),
    B("group.span", "时间跨度", "span"),
    B("group.volume", "体量", "stats"),
    B("group.filter", "剔除明细", "filter"),
    B("group.identity", "身份合并", "identity"),
    B("group.resources", "资源体积", "resources"),
    B("group.notices", "分析提示", "notices"),

    // ---- board.（24）
    B("board.talkative", "按消息条数", "entries", { levels: ENTRIES }),
    B("board.characters", "按文本字数", "entries", { levels: ENTRIES }),
    B("board.long_winded", "按平均每条字数", "entries", { levels: ENTRIES }),
    B("board.image_lover", "按图片张数", "entries", { levels: ENTRIES }),
    B("board.forward_king", "按合并转发条数", "entries", { levels: ENTRIES }),
    B("board.replier", "按回复条数", "entries", { levels: ENTRIES }),
    B("board.replied", "按被回复次数", "entries", { levels: ENTRIES }),
    B("board.at_sender", "按发出 @ 次数", "entries", { levels: ENTRIES }),
    B("board.at_received", "按被 @ 次数", "entries", { levels: ENTRIES }),
    B("board.emoji_king", "按表情个数", "entries", { levels: ENTRIES }),
    B("board.link_sharer", "按带链接消息数", "entries", { levels: ENTRIES }),
    B("board.night_owl", "按深夜消息数", "entries", { levels: ENTRIES }),
    B("board.early_bird", "按清晨消息数", "entries", { levels: ENTRIES }),
    B("board.recall", "按撤回次数", "entries", { levels: ENTRIES }),
    B("board.storage", "按文件体积", "entries", { levels: ENTRIES }),
    B("board.image_count", "按图片张数", "entries", { levels: ENTRIES }),
    B("board.interact_sent", "按发出互动次数", "entries", { levels: ENTRIES }),
    B("board.interact_recv", "按被互动次数", "entries", { levels: ENTRIES }),
    B("board.repeat_followers", "按被复读次数", "entries", { levels: ENTRIES }),
    B("board.repeat_initiators", "按首发次数", "entries", { levels: ENTRIES }),
    B("board.chain", "按接龙次数", "items"),
    B("board.repeat", "按复读条数", "items"),
    B("board.meme", "按长梗出现次数", "items"),
    B("board.biggest_file", "按单文件体积", "items"),

    // ---- word.（2）
    B("word.frequency", "词频榜", "words"),
    B("word.pairs", "拼词建议", "pairs", { avail: "pending" }),

    // ---- time.（3）
    B("time.hour", "24 小时分布", "hour"),
    B("time.month", "月度分布", "month"),
    B("time.weekday", "星期分布", "weekday"),

    // ---- person.（3）
    B("person.roster", "成员名册", "roster"),
    B("person.avatar", "成员头像", "avatars"),
    B("person.persona", "人格四维", "persona", { avail: "pending" }),

    // ---- meme.（7）
    B("meme.long", "长梗", "memeLong"),
    B("meme.verdicts", "判定分布", "verdicts"),
    B("meme.short", "短梗", "memeShort"),
    B("meme.numeric", "数字串", "memeNumeric"),
    B("meme.stats", "长梗统计", "memeStats"),
    B("meme.shortStats", "短梗统计", "memeShortStats"),
    B("meme.numericStats", "数字串统计", "memeNumericStats"),

    // ---- emoji.（12）
    B("emoji.overview", "表情总览", "emojiOverview"),
    B("emoji.byHour", "表情分时", "emojiByHour"),
    B("emoji.byMonth", "表情分月", "emojiByMonth"),
    B("emoji.byWeek", "表情分星期", "emojiByWeek"),
    B("emoji.heat", "表情热力图", "emojiHeat"),
    B("emoji.cats", "情绪分类", "emojiCats"),
    B("emoji.multi", "多表情消息", "emojiMulti"),
    B("emoji.bare", "裸发表情", "emojiBare"),
    B("emoji.solo", "独占表情", "emojiSolo"),
    B("emoji.contagion", "传染链", "emojiContagion"),
    B("emoji.champion", "年度表情", "emojiChampion"),
    B("emoji.ribbon", "逐日丝带", "emojiRibbon"),

    // ---- extra.（2）
    B("extra.interactVerbs", "互动动词分布", "interactVerbs", { avail: "pending" }),
    B("extra.timeline", "逐日消息时间线", "timeline", { avail: "pending" })
  ];

  var byId = {};
  blocks.forEach(function (b) { byId[b.id] = b; });

  window.QQ_CATALOG = {
    version: 1,
    blocks: blocks,
    byId: byId,
    ids: blocks.map(function (b) { return b.id; }),
    liveIds: blocks.filter(function (b) { return b.avail === "live"; }).map(function (b) { return b.id; }),
    pendingIds: blocks.filter(function (b) { return b.avail === "pending"; }).map(function (b) { return b.id; })
  };
})();
