/* 块渲染器（基础域）：group. / time. / person. / board. / word. / meme.
 * 每个渲染器签名统一：(data, ctx) -> {node, filled}
 *   data = 候选包（已 apply_plan）
 *   ctx  = { block, spec, theme, avatarUrl, sceneId, manifest, limits }
 * 铁律：
 *   1. 绝不写 innerHTML —— 全部 createTextNode / textContent（用户原话会进 DOM）
 *   2. 空数据返回 filled:false，引擎据此不画空框
 *   3. 值级只认 plan 已经改过的 name/display，渲染器不自己格式化 value
 */
(function () {
  "use strict";

  var U = window.QQ_UTIL;


  // 模板可以比后端更保守：每屏用 limits 声明自己愿意画多少条，缺省用这里的默认值。
  // 0 是合法值 = 这一段不画（用于把同一块拆到多屏时不重复）。
  function lim(ctx, key, dflt) {
    var l = (ctx && ctx.limits) || {};
    var v = l[key];
    return (typeof v === "number" && v >= 0) ? v : dflt;
  }

  // ---------------------------------------------------------------- group.

  function profile(data, ctx) {
    var m = data.meta || {};
    var box = U.el("div", "blk-profile");
    U.add(box, U.el("div", "pf-name", U.s(m.group_name) || "（未命名群）"));
    var facts = [];
    if (m.group_id) facts.push("群号 " + U.s(m.group_id));
    if (m.exporter) facts.push(U.s(m.exporter) + " " + U.s(m.qce_version));
    if (m.title) facts.push(U.s(m.title));
    if (facts.length) U.add(box, U.el("div", "pf-facts", facts.join(" · ")));
    return { node: box, filled: !!m.group_name };
  }

  function span(data, ctx) {
    var m = data.meta || {};
    var tr = m.time_range || {};
    var box = U.el("div", "blk-span");
    U.add(box,
      U.el("div", "sp-range", (U.s(tr.start) || "?").slice(0, 10) + " → " + (U.s(tr.end) || "?").slice(0, 10)),
      U.el("div", "sp-days", U.num(Math.round(Number(m.days) || 0)) + " 天"));
    return { node: box, filled: !!tr.start };
  }

  function stats(data, ctx) {
    var m = data.meta || {};
    var f = m.filter || {};
    var box = U.el("div", "blk-stats");
    var rows = [
      ["进群消息", U.num(m.total_messages) + " 条"],
      ["纳入分析", U.num(m.analyzed_messages) + " 条"],
      ["剔除", U.num(f.droppedTotal) + " 条"],
      ["文本消息", U.num(f.textMessages) + " 条"],
      ["无文字保留", U.num(f.textlessKept) + " 条"],
      ["源文件", U.mb(m.source_bytes)]
    ];
    rows.forEach(function (r) {
      var cell = U.el("div", "st-cell");
      U.add(cell, U.el("div", "st-k", r[0]), U.el("div", "st-v", r[1]));
      U.add(box, cell);
    });
    return { node: box, filled: typeof m.analyzed_messages === "number" };
  }

  function filter(data, ctx) {
    var m = data.meta || {};
    var f = m.filter || {};
    var d = f.dropped || {};
    var box = U.el("div", "blk-filter");
    var names = {
      system: "系统消息", recalled: "撤回", bot: "机器人", card: "卡片",
      forward: "合并转发", pureImage: "纯图片", sticker: "贴纸", excluded: "名单排除",
      notOnly: "不在仅看", short: "过短", empty: "空"
    };
    var items = Object.keys(d).filter(function (k) { return d[k] > 0; })
      .sort(function (a, b) { return d[b] - d[a]; });
    items.forEach(function (k) {
      var row = U.el("div", "fl-row");
      U.add(row, U.el("span", "fl-k", names[k] || k), U.el("span", "fl-v", U.num(d[k])));
      U.add(box, row);
    });
    var bots = Array.isArray(f.bots) ? f.bots : [];
    if (bots.length) {
      var bl = U.el("div", "fl-bots");
      U.add(bl, U.el("div", "fl-bh", "判定的机器人"));
      bots.forEach(function (b) {
        U.add(bl, U.el("div", "fl-bot", U.s(b.name) + " · " + U.num(b.messages) + " 条 · " +
          (U.s(b.reasons) || "").replace(/^/, "")));
      });
      U.add(box, bl);
    }
    return { node: box, filled: items.length > 0 };
  }

  function identity(data, ctx) {
    var id = (data.meta || {}).identity || {};
    var box = U.el("div", "blk-identity");
    var rows = [
      ["独立身份", U.num(id.senders)],
      ["多卡合并", U.num(id.multi_card_count)],
      ["改名过", U.num(Array.isArray(id.renamed_nicknames) ? id.renamed_nicknames.length : 0)],
      ["无 uin 消息", U.num(id.null_uin_messages)]
    ];
    rows.forEach(function (r) {
      var c = U.el("div", "id-cell");
      U.add(c, U.el("div", "id-v", r[1]), U.el("div", "id-k", r[0]));
      U.add(box, c);
    });
    var merged = Array.isArray(id.merged_identities) ? id.merged_identities.slice(0, 4) : [];
    if (merged.length) {
      var list = U.el("div", "id-list");
      merged.forEach(function (mm) {
        var aliases = Array.isArray(mm.aliases) ? mm.aliases.filter(Boolean) : [];
        U.add(list, U.el("div", "id-row", U.s(mm.name) + (aliases.length > 1 ? "（曾用 " + aliases.length + " 个名）" : "")));
      });
      U.add(box, list);
    }
    return { node: box, filled: !!id.senders };
  }

  function resources(data, ctx) {
    var rs = (data.meta || {}).resourceStats || {};
    var box = U.el("div", "blk-res");
    Object.keys(rs).forEach(function (k) {
      var r = rs[k] || {};
      var c = U.el("div", "rs-cell");
      U.add(c, U.el("div", "rs-lab", U.s(r.label) || k),
        U.el("div", "rs-n", U.num(r.count)),
        U.el("div", "rs-mb", U.num(r.mb) + " MB"));
      U.add(box, c);
    });
    return { node: box, filled: Object.keys(rs).length > 0 };
  }

  function notices(data, ctx) {
    var m = data.meta || {};
    var w = Array.isArray(m.warnings) ? m.warnings : [];
    var box = U.el("div", "blk-notices");
    w.forEach(function (line) { U.add(box, U.el("div", "nt-row", U.s(line))); });
    var t = m.timings || {};
    if (t.total) U.add(box, U.el("div", "nt-foot", "分析耗时 " + Number(t.total).toFixed(1) + " 秒"));
    return { node: box, filled: w.length > 0 };
  }

  // ---------------------------------------------------------------- time.

  function hourChart(data, ctx) {
    var arr = data.hourDistribution || [];
    if (!arr.length) return { node: null, filled: false };
    var box = U.el("div", "blk-hour");
    var mx = U.max(arr) || 1;
    var grid = U.el("div", "hr-grid");
    arr.forEach(function (v, i) {
      var col = U.el("div", "hr-col");
      var bar = U.el("div", "hr-bar");
      bar.style.height = Math.max(2, Math.round((v / mx) * 100)) + "%";
      if (v >= mx) bar.className = "hr-bar hr-peak";
      U.add(col, bar);
      U.add(col, U.el("div", "hr-x", i % 3 === 0 ? String(i) : ""));
      U.add(col, U.el("div", "hr-tip", i + " 点 · " + U.num(v)));
      U.add(grid, col);
    });
    U.add(box, grid);
    var peak = U.argmax(arr);
    U.add(box, U.el("div", "hr-note", "最热闹的是 " + peak + " 点，一共 " + U.num(arr[peak]) + " 条消息。"));
    return { node: box, filled: true };
  }

  function monthChart(data, ctx) {
    var arr = data.monthDistribution || [];
    var active = arr.map(function (v, i) { return { v: v, i: i }; })
      .filter(function (x) { return x.v > 0; });
    if (!active.length) return { node: null, filled: false };
    var box = U.el("div", "blk-month");
    var mx = U.max(arr) || 1;
    var grid = U.el("div", "mo-grid");
    active.forEach(function (x) {
      var col = U.el("div", "mo-col");
      var bar = U.el("div", "mo-bar");
      bar.style.height = Math.max(3, Math.round((x.v / mx) * 100)) + "%";
      U.add(col, bar, U.el("div", "mo-x", (x.i + 1) + " 月"), U.el("div", "mo-tip", U.num(x.v)));
      U.add(grid, col);
    });
    U.add(box, grid);
    var pk = active.slice().sort(function (a, b) { return b.v - a.v; })[0];
    U.add(box, U.el("div", "mo-note",
      "全年 " + arr.length + " 个月里，有 " + active.length + " 个月有消息；" +
      (pk.i + 1) + " 月最多（" + U.num(pk.v) + " 条）。"));
    return { node: box, filled: true };
  }

  function weekdayChart(data, ctx) {
    var arr = data.weekdayDistribution || [];
    if (!arr.length) return { node: null, filled: false };
    var names = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"];
    var box = U.el("div", "blk-weekday");
    var mx = U.max(arr) || 1;
    arr.forEach(function (v, i) {
      var row = U.el("div", "wd-row");
      var track = U.el("div", "wd-track");
      var fill = U.el("div", "wd-fill");
      fill.style.width = Math.max(2, Math.round((v / mx) * 100)) + "%";
      U.add(track, fill);
      U.add(row, U.el("div", "wd-k", names[i]), track, U.el("div", "wd-v", U.num(v)));
      U.add(box, row);
    });
    var pk = U.argmax(arr);
    U.add(box, U.el("div", "wd-note", names[pk] + " 是群里最活跃的一天。"));
    return { node: box, filled: true };
  }

  // ---------------------------------------------------------------- person.

  function roster(data, ctx) {
    var list = Array.isArray(data.senders) ? data.senders : [];
    if (!list.length) return { node: null, filled: false };
    var box = U.el("div", "blk-roster");
    var cap = lim(ctx, "maxPeople", 12);
    var top = list.slice().sort(function (a, b) {
      return (b.analyzed_messages || 0) - (a.analyzed_messages || 0);
    }).slice(0, cap);
    var grid = U.el("div", "ro-grid");
    top.forEach(function (s) {
      var c = U.el("div", "ro-cell");
      U.add(c, U.el("div", "ro-n", U.s(s.name) || "（无名）"),
        U.el("div", "ro-v", U.num(s.analyzed_messages) + " 条"));
      U.add(grid, c);
    });
    U.add(box, grid);
    // §9：截断了就必须写出来
    if (list.length > top.length) {
      U.add(box, U.el("div", "av-note", "显示前 " + top.length + " 人，共 " + list.length + " 人"));
    }
    return { node: box, filled: true };
  }

  function avatars(data, ctx) {
    var av = data.avatars || {};
    var keys = Object.keys(av);
    if (!keys.length) return { node: null, filled: false };
    var box = U.el("div", "blk-avatars");
    var grid = U.el("div", "av-grid");
    var senders = Array.isArray(data.senders) ? data.senders : [];
    // 头像墙是最容易把一屏顶出视口的块（手机上 4 列 × 4 行 = 370px），
    // 所以它必须跟别的块一样听 limits（TEMPLATE-STANDARD §9：渲染器自己截断）。
    var limit = Math.min(keys.length, lim(ctx, "maxAvatars", 16));
    var shown = 0;
    senders.forEach(function (s) {
      if (shown >= limit) return;
      var file = U.avatarFile(av, s);
      if (!file) return;
      var img = U.el("img", "av-img");
      img.loading = "lazy";
      img.alt = U.s(s.name) || "";
      img.src = ctx.avatarUrl(file);
      U.add(grid, img);
      shown++;
    });
    if (!shown) return { node: null, filled: false };
    // §9：截断了就必须写出来，静默截断等于骗人
    var avNote = shown < keys.length
      ? "显示前 " + shown + " 张头像，共 " + keys.length + " 张"
      : "共 " + keys.length + " 张头像";
    U.add(box, grid, U.el("div", "av-note", avNote));
    return { node: box, filled: true };
  }

  // ---------------------------------------------------------------- board.

  function entries(data, ctx) {
    var key = ctx.block.id.slice(6);
    var board = (data.leaderboards || {})[key];
    if (!board || !Array.isArray(board.entries) || !board.entries.length) {
      return { node: null, filled: false };
    }
    var rows = board.entries;
    var cap = (ctx.limits && ctx.limits.maxRowsPerBoard) || 20;
    var box = U.el("div", "blk-entries");
    U.add(box, U.el("div", "en-head", U.s(board.title) || U.s(ctx.block.name)));
    var list = U.el("ol", "en-list");
    rows.slice(0, cap).forEach(function (r, i) {
      var li = U.el("li", "en-row");
      var av = U.avatarFile(data.avatars || {}, r);
      if (av) {
        var img = U.el("img", "en-av");
        img.loading = "lazy";
        img.alt = "";
        img.src = ctx.avatarUrl(av);
        U.add(li, img);
      } else {
        U.add(li, U.el("span", "en-av en-av-blank", String(i + 1)));
      }
      U.add(li, U.el("span", "en-name", U.s(r.name) || "（无名）"));
      // 值级：display 是 plan 允许改的字段，渲染器只读它
      U.add(li, U.el("span", "en-val", U.s(r.display) || ""));
      U.add(list, li);
    });
    U.add(box, list);
    if (rows.length > cap) {
      U.add(box, U.el("div", "en-more", "显示前 " + cap + " 行，共 " + U.num(rows.length) + " 行"));
    }
    return { node: box, filled: true };
  }

  function items(data, ctx) {
    var key = ctx.block.id.slice(6);
    var board = (data.leaderboards || {})[key];
    if (!board || !Array.isArray(board.items) || !board.items.length) {
      return { node: null, filled: false };
    }
    var cap = lim(ctx, "maxRowsPerBoard", 12);
    var box = U.el("div", "blk-items");
    U.add(box, U.el("div", "it-head", U.s(board.title) || U.s(ctx.block.name)));
    var list = U.el("div", "it-list");
    board.items.slice(0, cap).forEach(function (it, i) {
      var card = U.el("div", "it-card");
      var main, sub;
      if (key === "biggest_file") {
        main = U.s(it.filename) || "（无文件名）";
        sub = U.s(it.name) + " · " + U.num(it.mb) + " MB";
      } else if (key === "meme") {
        main = U.s(it.text);
        sub = U.num(it.count) + " 次 · " + U.num(it.senders) + " 人 · " + U.s(it.verdict);
      } else {
        main = U.s(it.text);
        sub = U.num(it.count) + " 次 · " + U.num(it.senders) + " 人" +
          (it.duration_s ? " · 持续 " + U.dur(it.duration_s) : "");
      }
      U.add(card, U.el("div", "it-rank", String(i + 1)),
        U.el("div", "it-main", main || "（空）"),
        U.el("div", "it-sub", sub));
      U.add(list, card);
    });
    U.add(box, list);
    if (board.items.length > cap) {
      U.add(box, U.el("div", "it-more", "显示前 " + cap + " 条，共 " + U.num(board.items.length) + " 条"));
    }
    return { node: box, filled: true };
  }

  // ---------------------------------------------------------------- word.

  function words(data, ctx) {
    var list = Array.isArray(data.topWords) ? data.topWords : [];
    if (!list.length) return { node: null, filled: false };
    var box = U.el("div", "blk-words");
    var cloud = U.el("div", "wd-cloud");
    var top = list.slice(0, lim(ctx, "maxWords", 40));
    var mn = top[top.length - 1].freq || 1;
    var mx = top[0].freq || 1;
    top.forEach(function (w) {
      var span = U.el("span", "wd-w", U.s(w.word));
      var t = (Math.log(w.freq / mn + 1) / Math.log(mx / mn + 1));
      span.style.fontSize = (0.86 + t * 1.6) + "rem";
      span.style.opacity = String(0.55 + t * 0.45);
      U.add(cloud, span);
    });
    U.add(box, cloud);
    U.add(box, U.el("div", "wd-note", "词频前 " + Math.min(list.length, top.length) + " 个，共 " + U.num(list.length) + " 个候选词"));
    return { node: box, filled: true };
  }

  // ---------------------------------------------------------------- meme.

  function memeLong(data, ctx) {
    return items(data, { block: { id: "board.meme", name: "长梗" }, limits: ctx.limits, avatarUrl: ctx.avatarUrl });
  }

  function verdicts(data, ctx) {
    var m = (data.leaderboards || {}).meme;
    var v = (m && m.verdictCounts) || null;
    if (!v) return { node: null, filled: false };
    var box = U.el("div", "blk-verdicts");
    var keys = Object.keys(v).filter(function (k) { return v[k] > 0; });
    var total = keys.reduce(function (s, k) { return s + v[k]; }, 0) || 1;
    var bar = U.el("div", "vd-bar");
    keys.forEach(function (k, i) {
      var seg = U.el("div", "vd-seg");
      seg.style.flex = String(v[k]);
      seg.style.setProperty("--i", String(i));
      U.add(seg, U.el("span", "vd-seg-t", k));
      U.add(bar, seg);
    });
    U.add(box, bar);
    var legend = U.el("div", "vd-legend");
    keys.forEach(function (k) {
      U.add(legend, U.el("span", "vd-item", k + " " + U.num(v[k]) + "（" +
        Math.round((v[k] / total) * 100) + "%）"));
    });
    U.add(box, legend);
    return { node: box, filled: true };
  }

  function memeShort(data, ctx) {
    var m = (data.leaderboards || {}).meme;
    var list = m && Array.isArray(m.shortItems) ? m.shortItems : [];
    if (!list.length) return { node: null, filled: false };
    var box = U.el("div", "blk-shortmeme");
    var grid = U.el("div", "sm-grid");
    list.slice(0, lim(ctx, "maxChips", 18)).forEach(function (it) {
      var c = U.el("div", "sm-chip");
      U.add(c, U.el("span", "sm-t", U.s(it.text)),
        U.el("span", "sm-n", U.num(it.occ) + " 次 / " + U.num(it.senders) + " 人"));
      U.add(grid, c);
    });
    U.add(box, grid);
    U.add(box, U.el("div", "sm-note", "短梗 " + U.num(list.length) + " 条（1–3 个字，靠上下文判断）"));
    return { node: box, filled: true };
  }

  function memeNumeric(data, ctx) {
    var m = (data.leaderboards || {}).meme;
    var list = m && Array.isArray(m.numericItems) ? m.numericItems : [];
    if (!list.length) return { node: null, filled: false };
    var box = U.el("div", "blk-numeric");
    var grid = U.el("div", "nm-grid");
    list.slice(0, 12).forEach(function (it) {
      var c = U.el("div", "nm-card");
      U.add(c, U.el("div", "nm-t", U.s(it.text)),
        U.el("div", "nm-n", U.num(it.occ) + " 次"),
        U.el("div", "nm-r", "裸发 " + Math.round((Number(it.bareRatio) || 0) * 100) + "%"));
      U.add(grid, c);
    });
    U.add(box, grid);
    return { node: box, filled: true };
  }

  function statsBox(pairs, cls) {
    var box = U.el("div", cls || "blk-mstat");
    pairs.forEach(function (p) {
      if (p[1] === undefined || p[1] === null) return;
      var c = U.el("div", "ms-cell");
      U.add(c, U.el("div", "ms-v", U.num(p[1])), U.el("div", "ms-k", p[0]));
      U.add(box, c);
    });
    return box;
  }

  function memeStats(data, ctx) {
    var m = (data.leaderboards || {}).meme;
    var s = (m && m.stats) || null;
    if (!s) return { node: null, filled: false };
    return {
      node: statsBox([["分析消息", s.messages], ["文档数", s.documents],
        ["阶段1 候选", s.stageA1], ["阶段2 候选", s.stageA2],
        ["最终候选", s.candidates], ["保留", s.kept], ["抑制", s.suppressed]], "blk-mstat"),
      filled: true
    };
  }

  function memeShortStats(data, ctx) {
    var m = (data.leaderboards || {}).meme;
    var s = (m && m.shortStats) || null;
    if (!s) return { node: null, filled: false };
    return {
      node: statsBox([["文本", s.texts], ["词表", s.vocabulary],
        ["扫描跨度", s.scannedSpans], ["通过", s.passed], ["保留", s.kept],
        ["在词典", s.inDict]], "blk-mstat"),
      filled: true
    };
  }

  function memeNumericStats(data, ctx) {
    var m = (data.leaderboards || {}).meme;
    var s = (m && m.numericStats) || null;
    if (!s) return { node: null, filled: false };
    return {
      node: statsBox([["文本", s.texts], ["不同数字串", s.distinct],
        ["通过", s.passed], ["保留", s.kept]], "blk-mstat"),
      filled: true
    };
  }

  window.QQ_BLOCKS_CORE = {
    "profile": profile, "span": span, "stats": stats, "filter": filter,
    "identity": identity, "resources": resources, "notices": notices,
    "hour": hourChart, "month": monthChart, "weekday": weekdayChart,
    "roster": roster, "avatars": avatars,
    "entries": entries, "items": items,
    "words": words,
    "memeLong": memeLong, "verdicts": verdicts, "memeShort": memeShort,
    "memeNumeric": memeNumeric, "memeStats": memeStats,
    "memeShortStats": memeShortStats, "memeNumericStats": memeNumericStats
  };
})();
