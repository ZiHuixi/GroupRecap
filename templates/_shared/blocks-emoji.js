/* 块渲染器（表情域 + 待产域）：emoji. / person.persona / word.pairs / extra.
 * 契约见 docs/EMOJI-PAYLOAD.md 与 docs/DATA-CATALOG.md。
 * 铁律：
 *   1. 零 innerHTML；表情字形本身是文本，走 createTextNode
 *   2. 键缺失 = 块不可用，返回 filled:false，不许把缺失当 0 静默画图
 *   3. ribbon 三数组必须等长才画，长度对不上整块跳过
 *   4. 人名只用于展示，不许拼 uin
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

  function emojiOf(data) {
    var e = data && data.emoji;
    return (e && typeof e === "object") ? e : null;
  }

  // ------------------------------------------------------------ 总览
  function overview(data, ctx) {
    var e = emojiOf(data);
    if (!e || !e.overview) return { node: null, filled: false };
    var o = e.overview;
    var box = U.el("div", "blk-eov");
    var hero = U.el("div", "eo-hero");
    var glyph = U.el("div", "eo-glyph", U.s(o.all && o.all[0] && o.all[0][0]));
    U.add(hero, glyph);
    var facts = U.el("div", "eo-facts");
    [
      ["出现次数", U.num(o.occ)],
      ["含表情消息", U.num(o.msgs)],
      ["占比", (Number(o.pct) || 0).toFixed(2) + "%"],
      ["不同表情", U.num(o.distinct)],
      ["用过的人", U.num(o.people)]
    ].forEach(function (r) {
      var c = U.el("div", "eo-cell");
      U.add(c, U.el("div", "eo-v", r[1]), U.el("div", "eo-k", r[0]));
      U.add(facts, c);
    });
    U.add(hero, facts);
    U.add(box, hero);

    var all = Array.isArray(o.all) ? o.all.slice(0, lim(ctx, "maxChips", 32)) : [];
    if (all.length) {
      var strip = U.el("div", "eo-strip");
      var mx = U.max(all.map(function (x) { return x[1]; })) || 1;
      all.forEach(function (it, i) {
        var c = U.el("span", "eo-chip");
        var t = Math.log(Number(it[1]) + 1) / Math.log(mx + 1);
        c.style.fontSize = (0.9 + t * 1.9) + "rem";
        c.style.opacity = String(0.5 + t * 0.5);
        c.style.setProperty("--i", String(i));
        U.add(c, U.s(it[0]));
        c.title = U.num(it[1]) + " 次 · " + U.num(it[2]) + " 人";
        U.add(strip, c);
      });
      U.add(box, strip);
    }
    return { node: box, filled: true };
  }

  // ------------------------------------------------------------ 分时 / 分月 / 分星期
  function byHour(data, ctx) {
    var e = emojiOf(data);
    if (!e || !Array.isArray(e.byHour) || e.byHour.length !== 24) return { node: null, filled: false };
    var box = U.el("div", "blk-ehour");
    var mx = U.max(e.byHour) || 1;
    var grid = U.el("div", "eh-grid");
    e.byHour.forEach(function (v, i) {
      var col = U.el("div", "eh-col");
      var bar = U.el("div", "eh-bar");
      bar.style.height = Math.max(2, Math.round((v / mx) * 100)) + "%";
      if (v >= mx) bar.className = "eh-bar eh-peak";
      U.add(col, bar);
      var top = Array.isArray(e.hTop) && e.hTop[i] ? e.hTop[i][0] : "";
      U.add(col, U.el("div", "eh-glyph", U.s(top)));
      U.add(col, U.el("div", "eh-x", i % 3 === 0 ? String(i) : ""));
      col.title = i + " 点 · " + U.num(v) + " 次";
      U.add(grid, col);
    });
    U.add(box, grid);
    var peak = U.argmax(e.byHour);
    var pt = Array.isArray(e.hTop) && e.hTop[peak] ? e.hTop[peak][0] : "";
    U.add(box, U.el("div", "eh-note",
      peak + " 点是表情的高峰，" + U.num(e.byHour[peak]) + " 次" + (pt ? "，大家最爱发 " + U.s(pt) : "") + "。"));
    return { node: box, filled: true };
  }

  function byMonth(data, ctx) {
    var e = emojiOf(data);
    if (!e || !Array.isArray(e.byMonth)) return { node: null, filled: false };
    var box = U.el("div", "blk-emonth");
    var active = e.byMonth.map(function (v, i) { return { v: v, i: i }; })
      .filter(function (x) { return x.v > 0; });
    if (!active.length) return { node: null, filled: false };
    var mx = U.max(e.byMonth) || 1;
    var grid = U.el("div", "em-grid");
    active.forEach(function (x) {
      var col = U.el("div", "em-col");
      var bar = U.el("div", "em-bar");
      bar.style.height = Math.max(3, Math.round((x.v / mx) * 100)) + "%";
      U.add(col, bar);
      var top = Array.isArray(e.mTop) && e.mTop[x.i] ? e.mTop[x.i][0] : "";
      U.add(col, U.el("div", "em-glyph", U.s(top)));
      U.add(col, U.el("div", "em-x", (x.i + 1) + "月"));
      U.add(col, U.el("div", "em-v", U.num(x.v)));
      U.add(grid, col);
    });
    U.add(box, grid);
    return { node: box, filled: true };
  }

  function byWeek(data, ctx) {
    var e = emojiOf(data);
    if (!e || !Array.isArray(e.byWeek) || !e.byWeek.length) return { node: null, filled: false };
    var names = Array.isArray(e.weekNames) && e.weekNames.length === 7
      ? e.weekNames : ["周一", "周二", "周三", "周四", "周五", "周六", "周日"];
    var box = U.el("div", "blk-eweek");
    var mx = U.max(e.byWeek) || 1;
    e.byWeek.forEach(function (v, i) {
      var row = U.el("div", "ew-row");
      var glyph = U.el("div", "ew-glyph", U.s(Array.isArray(e.wTop) && e.wTop[i] ? e.wTop[i][0] : ""));
      var mid = U.el("div", "ew-mid");
      var track = U.el("div", "ew-track");
      var fill = U.el("div", "ew-fill");
      fill.style.width = Math.max(2, Math.round((v / mx) * 100)) + "%";
      U.add(track, fill);
      U.add(mid, U.el("div", "ew-k", names[i]), track);
      U.add(row, glyph, mid, U.el("div", "ew-v", U.num(v)));
      U.add(box, row);
    });
    var pk = U.argmax(e.byWeek);
    U.add(box, U.el("div", "ew-note", names[pk] + " 表情最多，" + U.num(e.byWeek[pk]) + " 次。"));
    return { node: box, filled: true };
  }

  // ------------------------------------------------------------ 热力图
  function heat(data, ctx) {
    var e = emojiOf(data);
    if (!e || !Array.isArray(e.heat) || e.heat.length !== 7) return { node: null, filled: false };
    var box = U.el("div", "blk-eheat");
    var mx = 0;
    e.heat.forEach(function (row) { mx = Math.max(mx, U.max(row)); });
    mx = mx || 1;
    var names = Array.isArray(e.weekNames) && e.weekNames.length === 7
      ? e.weekNames : ["周一", "周二", "周三", "周四", "周五", "周六", "周日"];
    var wrap = U.el("div", "ht-wrap");
    var axis = U.el("div", "ht-axis");
    U.add(axis, U.el("div", "ht-corner", ""));
    for (var h = 0; h < 24; h++) {
      U.add(axis, U.el("div", "ht-hx", h % 6 === 0 ? String(h) : ""));
    }
    U.add(wrap, axis);
    e.heat.forEach(function (row, w) {
      var line = U.el("div", "ht-line");
      U.add(line, U.el("div", "ht-wy", names[w]));
      row.forEach(function (v, h) {
        var cell = U.el("div", "ht-cell");
        var t = Number(v) / mx;
        cell.style.opacity = String(0.06 + Math.pow(t, 0.55) * 0.94);
        cell.title = names[w] + " " + h + " 点 · " + U.num(v) + " 次";
        if (t >= 0.999) cell.className = "ht-cell ht-hot";
        U.add(line, cell);
      });
      U.add(wrap, line);
    });
    U.add(box, wrap);
    var best = { w: 0, h: 0, v: -1 };
    e.heat.forEach(function (row, w) { row.forEach(function (v, h) { if (v > best.v) { best.v = v; best.w = w; best.h = h; } }); });
    U.add(box, U.el("div", "ht-note", "最烫的一格是 " + names[best.w] + " " + best.h + " 点，" + U.num(best.v) + " 次。"));
    return { node: box, filled: true };
  }

  // ------------------------------------------------------------ 情绪分类
  function cats(data, ctx) {
    var e = emojiOf(data);
    if (!e || !e.cats) return { node: null, filled: false };
    var c = e.cats;
    var keys = Object.keys(c).filter(function (k) { return c[k] > 0; });
    if (!keys.length) return { node: null, filled: false };
    var total = keys.reduce(function (s, k) { return s + c[k]; }, 0) || 1;
    var box = U.el("div", "blk-ecats");
    var grid = U.el("div", "ec-grid");
    keys.forEach(function (k, i) {
      var card = U.el("div", "ec-card");
      card.style.setProperty("--i", String(i));
      var head = U.el("div", "ec-head");
      var tops = (e.catTop && Array.isArray(e.catTop[k])) ? e.catTop[k].slice(0, lim(ctx, "maxCatGlyphs", 3)) : [];
      var glyphs = U.el("div", "ec-glyphs");
      tops.forEach(function (g) { U.add(glyphs, U.el("span", "ec-g", U.s(g[0]))); });
      U.add(head, U.el("div", "ec-k", k), glyphs);
      var bar = U.el("div", "ec-bar");
      var fill = U.el("div", "ec-fill");
      fill.style.width = Math.max(2, Math.round((c[k] / total) * 100)) + "%";
      U.add(bar, fill);
      U.add(card, head, bar,
        U.el("div", "ec-v", U.num(c[k]) + " 次 · " + Math.round((c[k] / total) * 100) + "%"));
      U.add(grid, card);
    });
    U.add(box, grid);
    return { node: box, filled: true };
  }

  // ------------------------------------------------------------ 多表情
  function multi(data, ctx) {
    var e = emojiOf(data);
    if (!e || !e.multi) return { node: null, filled: false };
    var m = e.multi;
    var box = U.el("div", "blk-emulti");
    var head = U.el("div", "mu-head");
    [
      ["多表情消息", U.num(m.msgs)],
      ["同字重复", U.num(m.repeatCount)],
      ["混搭", U.num(m.mixCount)]
    ].forEach(function (r) {
      var c = U.el("div", "mu-cell");
      U.add(c, U.el("div", "mu-v", r[1]), U.el("div", "mu-k", r[0]));
      U.add(head, c);
    });
    U.add(box, head);

    function topList(title, arr) {
      if (!Array.isArray(arr) || !arr.length) return null;
      var col = U.el("div", "mu-col");
      U.add(col, U.el("div", "mu-t", title));
      arr.slice(0, lim(ctx, "maxRows", 8)).forEach(function (it) {
        var row = U.el("div", "mu-row");
        U.add(row, U.el("span", "mu-g", U.s(it[0])), U.el("span", "mu-n", U.num(it[1]) + " 次"));
        var who = Array.isArray(it[2]) ? it[2].slice(0, 2).map(function (w) { return U.s(w[0]); }).filter(Boolean) : [];
        if (who.length) U.add(row, U.el("span", "mu-who", who.join("、")));
        U.add(col, row);
      });
      return col;
    }
    var duo = U.el("div", "mu-duo");
    var a = topList("同字重复", m.repeatTop);
    var b = topList("混搭", m.mixTop);
    if (a) U.add(duo, a);
    if (b) U.add(duo, b);
    if (duo.childNodes.length) U.add(box, duo);

    var people = U.el("div", "mu-people");
    [["发得最多", m.peopleTop], ["爱重复", m.repeatPeople], ["爱混搭", m.mixPeople]].forEach(function (g) {
      if (!Array.isArray(g[1]) || !g[1].length) return;
      var col = U.el("div", "mu-pcol");
      U.add(col, U.el("div", "mu-pt", g[0]));
      g[1].slice(0, lim(ctx, "maxPeoplePerCol", 4)).forEach(function (p) {
        U.add(col, U.el("div", "mu-p", U.s(p[0]) + " · " + U.num(p[1])));
      });
      U.add(people, col);
    });
    if (people.childNodes.length) U.add(box, people);
    return { node: box, filled: true };
  }

  // ------------------------------------------------------------ 裸发
  function bare(data, ctx) {
    var e = emojiOf(data);
    if (!e || !e.bare) return { node: null, filled: false };
    var b = e.bare;
    var items = Array.isArray(b.items) ? b.items : [];
    if (!items.length) return { node: null, filled: false };
    var box = U.el("div", "blk-ebare");
    var total = Number(b.total) || 0;
    var hero = U.el("div", "ba-hero");
    U.add(hero,
      U.el("div", "ba-n", U.num(total)),
      U.el("div", "ba-k", "条消息整条只有一个表情"),
      U.el("div", "ba-p", U.num(b.people) + " 个人干过这事"));
    U.add(box, hero);
    var grid = U.el("div", "ba-grid");
    var mx = U.max(items.map(function (x) { return x[1]; })) || 1;
    items.slice(0, lim(ctx, "maxBare", 10)).forEach(function (it) {
      var c = U.el("div", "ba-cell");
      var t = Math.log(Number(it[1]) + 1) / Math.log(mx + 1);
      U.add(c, U.el("span", "ba-g", U.s(it[0])));
      c.style.setProperty("--k", String(0.9 + t * 1.5));
      U.add(c, U.el("span", "ba-v", U.num(it[1])));
      U.add(grid, c);
    });
    U.add(box, grid);
    var top = Array.isArray(b.top) ? b.top.slice(0, lim(ctx, "maxBareWho", 5)) : [];
    if (top.length) {
      var who = U.el("div", "ba-who");
      top.forEach(function (p) { U.add(who, U.el("span", "ba-w", U.s(p[0]) + " " + U.num(p[1]))); });
      U.add(box, who);
    }
    return { node: box, filled: true };
  }

  // ------------------------------------------------------------ 独占 / 只出现一次 / 新宠
  function solo(data, ctx) {
    var e = emojiOf(data);
    if (!e || !e.solo) return { node: null, filled: false };
    var s = e.solo;
    var maxSolo = lim(ctx, "maxSolo", 12);
    var maxFresh = lim(ctx, "maxFresh", 16);
    var maxOnce = lim(ctx, "maxOnce", 40);
    var list = maxSolo ? (Array.isArray(s.solo) ? s.solo : []) : [];
    var once = maxOnce ? (Array.isArray(s.once) ? s.once : []) : [];
    var fresh = maxFresh ? (Array.isArray(s.fresh) ? s.fresh : []) : [];
    if (!list.length && !once.length && !fresh.length) return { node: null, filled: false };
    var box = U.el("div", "blk-esolo");

    if (list.length) {
      var wrap = U.el("div", "so-sec");
      U.add(wrap, U.el("div", "so-h", "只有一个人在用（" + U.num(s.soloCount || list.length) + " 个）"));
      var grid = U.el("div", "so-grid");
      list.slice(0, maxSolo).forEach(function (it, i) {
        var c = U.el("div", "so-card");
        c.style.setProperty("--i", String(i));
        U.add(c, U.el("div", "so-g", U.s(it.e)),
          U.el("div", "so-w", U.s(it.who)),
          U.el("div", "so-n", U.num(it.n) + " 次"));
        U.add(grid, c);
      });
      U.add(wrap, grid);
      U.add(box, wrap);
    }

    if (fresh.length) {
      var fw = U.el("div", "so-sec");
      U.add(fw, U.el("div", "so-h", "下半年才冒出来的新宠"));
      var fgrid = U.el("div", "fr-grid");
      fresh.slice(0, maxFresh).forEach(function (it) {
        var c = U.el("div", "fr-cell");
        U.add(c, U.el("span", "fr-g", U.s(it.e)),
          U.el("span", "fr-d", U.s(it.d) + " · " + U.num(it.n)));
        U.add(fgrid, c);
      });
      U.add(fw, fgrid);
      U.add(box, fw);
    }

    if (once.length) {
      var ow = U.el("div", "so-sec");
      U.add(ow, U.el("div", "so-h", "全年只出现过一次（" + U.num(s.onceCount || once.length) + " 个）"));
      var ogrid = U.el("div", "on-grid");
      once.slice(0, maxOnce).forEach(function (it) {
        var c = U.el("span", "on-cell");
        U.add(c, U.s(it.e));
        c.title = U.s(it.e) + " · " + U.s(it.d);
        U.add(ogrid, c);
      });
      U.add(ow, ogrid);
      U.add(box, ow);
    }
    return { node: box, filled: true };
  }

  // ------------------------------------------------------------ 传染链
  function contagion(data, ctx) {
    var e = emojiOf(data);
    var list = e && Array.isArray(e.contagion) ? e.contagion : [];
    if (!list.length) return { node: null, filled: false };
    var box = U.el("div", "blk-econt");
    U.add(box, U.el("div", "ct-h", "同一个表情，两分钟内被别人接走"));
    var grid = U.el("div", "ct-grid");
    list.slice(0, lim(ctx, "maxCards", 10)).forEach(function (it, i) {
      var card = U.el("div", "ct-card");
      card.style.setProperty("--i", String(i));
      U.add(card, U.el("div", "ct-g", U.s(it.e)));
      var flow = U.el("div", "ct-flow");
      U.add(flow, U.el("span", "ct-from", U.s(it.from)));
      var arrow = U.el("span", "ct-arrow", "→");
      U.add(flow, arrow);
      U.add(flow, U.el("span", "ct-to", U.s(it.to)));
      U.add(card, flow, U.el("div", "ct-n", U.num(it.n) + " 次"));
      U.add(grid, card);
    });
    U.add(box, grid);
    return { node: box, filled: true };
  }

  // ------------------------------------------------------------ 年度表情
  function champion(data, ctx) {
    var e = emojiOf(data);
    if (!e || !e.champion || !e.champion.e) return { node: null, filled: false };
    var c = e.champion;
    var box = U.el("div", "blk-echamp");
    var hero = U.el("div", "ch-hero");
    var glyph = U.el("div", "ch-g", U.s(c.e));
    U.add(hero, glyph);
    var facts = U.el("div", "ch-facts");
    [
      ["出现次数", U.num(c.n)],
      ["用过的人", U.num(c.p)],
      ["第一次", U.s(c.first) || "—"],
      ["最后一次", U.s(c.last) || "—"],
      ["平均每天", (Number(c.perDay) || 0).toFixed(2)],
      ["每隔", U.num(c.every) + " 天一次"]
    ].forEach(function (r) {
      var cell = U.el("div", "ch-cell");
      U.add(cell, U.el("div", "ch-v", r[1]), U.el("div", "ch-k", r[0]));
      U.add(facts, cell);
    });
    U.add(hero, facts);
    U.add(box, hero);

    var series = Array.isArray(c.series) ? c.series : [];
    if (series.length > 1) {
      var spark = U.el("div", "ch-spark");
      var mx = U.max(series) || 1;
      series.forEach(function (v) {
        var bar = U.el("div", "ch-bar");
        bar.style.height = Math.max(1, Math.round((Number(v) / mx) * 100)) + "%";
        bar.title = U.num(v) + " 次";
        U.add(spark, bar);
      });
      U.add(box, spark);
    }

    var users = Array.isArray(c.users) ? c.users.slice(0, lim(ctx, "maxUsers", 8)) : [];
    if (users.length) {
      var ug = U.el("div", "ch-users");
      var mxu = U.max(users.map(function (u) { return u.n; })) || 1;
      users.forEach(function (u) {
        var row = U.el("div", "ch-urow");
        var track = U.el("div", "ch-utrack");
        var fill = U.el("div", "ch-ufill");
        fill.style.width = Math.max(2, Math.round((Number(u.n) / mxu) * 100)) + "%";
        U.add(track, fill);
        U.add(row, U.el("span", "ch-un", U.s(u.name)), track, U.el("span", "ch-uv", U.num(u.n)));
        U.add(ug, row);
      });
      U.add(box, ug);
    }
    return { node: box, filled: true };
  }

  // ------------------------------------------------------------ 逐日丝带
  function ribbon(data, ctx) {
    var e = emojiOf(data);
    if (!e || !e.ribbon) return { node: null, filled: false };
    var r = e.ribbon;
    var day = Array.isArray(r.day) ? r.day : [];
    var msgs = Array.isArray(r.msgs) ? r.msgs : [];
    var dens = Array.isArray(r.density) ? r.density : [];
    if (!day.length) return { node: null, filled: false };
    // 铁律：三数组必须等长，否则整块跳过
    if (msgs.length && msgs.length !== day.length) return { node: null, filled: false };
    if (dens.length && dens.length !== day.length) return { node: null, filled: false };

    var box = U.el("div", "blk-eribbon");
    var mx = U.max(day) || 1;
    var cols = day.length;
    var strip = U.el("div", "rb-strip");
    strip.style.gridTemplateColumns = "repeat(" + cols + ", minmax(0, 1fr))";
    strip.style.gap = cols > 360 ? "0px" : (cols > 180 ? "1px" : "2px");
    day.forEach(function (v, i) {
      var bar = U.el("div", "rb-bar");
      var t = Number(v) / mx;
      bar.style.height = Math.max(1, Math.round(t * 100)) + "%";
      if (!Number(v)) bar.className = "rb-bar rb-empty";
      bar.title = "第 " + (i + 1) + " 天 · " + U.num(v) + " 次" +
        (dens[i] !== undefined ? " · 每百条 " + Number(dens[i]).toFixed(1) : "");
      U.add(strip, bar);
    });
    U.add(box, strip);
    var total = U.sum(day);
    var peak = U.argmax(day);
    U.add(box, U.el("div", "rb-note",
      "全年 " + cols + " 天里，表情一共 " + U.num(total) + " 次，最多的一天是第 " +
      (peak + 1) + " 天（" + U.num(day[peak]) + " 次）。"));
    return { node: box, filled: true };
  }

  // ------------------------------------------------------------ 人格四维（待产，但 emoji.people 已有）
  function persona(data, ctx) {
    var e = emojiOf(data);
    var list = e && Array.isArray(e.people) ? e.people : [];
    var withP = list.filter(function (p) { return p && p.persona; });
    if (!withP.length) return { node: null, filled: false };
    var box = U.el("div", "blk-persona");
    U.add(box, U.el("div", "pe-h", "谁的表达最" + "「有形状」"));
    var grid = U.el("div", "pe-grid");
    withP.slice(0, lim(ctx, "maxPeople", 12)).forEach(function (p, i) {
      var card = U.el("div", "pe-card");
      card.style.setProperty("--i", String(i));
      var tags = [];
      if (p.persona.dense) tags.push("话痨");
      if (p.persona.single) tags.push("专一");
      if (p.persona.night) tags.push("夜行");
      if (p.persona.emo) tags.push("情绪化");
      U.add(card, U.el("div", "pe-n", U.s(p.name) || "（无名）"));
      var tg = U.el("div", "pe-tags");
      if (tags.length) tags.forEach(function (t) { U.add(tg, U.el("span", "pe-tag", t)); });
      else U.add(tg, U.el("span", "pe-tag pe-tag-none", "平均派"));
      U.add(card, tg);
      var tops = Array.isArray(p.top) ? p.top.slice(0, 3) : [];
      var gl = U.el("div", "pe-glyphs");
      tops.forEach(function (t) { U.add(gl, U.el("span", "pe-g", U.s(t[0]))); });
      U.add(card, gl, U.el("div", "pe-v", U.num(p.n) + " 次 · 头号占 " +
        Math.round(Number(p.share) || 0) + "%"));
      U.add(grid, card);
    });
    U.add(box, grid);
    return { node: box, filled: true };
  }

  // ------------------------------------------------------------ 拼词建议（待产）
  function pairs(data, ctx) {
    var list = data && data.wordPairs;
    var arr = Array.isArray(list) ? list : (list && Array.isArray(list.suggested) ? list.suggested : []);
    if (!arr.length) return { node: null, filled: false };
    var box = U.el("div", "blk-pairs");
    var grid = U.el("div", "pr-grid");
    arr.slice(0, lim(ctx, "maxPairs", 18)).forEach(function (it) {
      var c = U.el("div", "pr-chip");
      U.add(c, U.el("span", "pr-t", U.s(it.ab) || (U.s(it.a) + U.s(it.b))),
        U.el("span", "pr-n", U.num(it.freq) + " 次"));
      U.add(grid, c);
    });
    U.add(box, grid, U.el("div", "pr-note", "共 " + U.num(arr.length) + " 组候选，需人工确认后才并入词表"));
    return { node: box, filled: true };
  }

  // ------------------------------------------------------------ 互动动词（待产）
  function interactVerbs(data, ctx) {
    var v = data && (data.interactVerbs || (data.extra && data.extra.interactVerbs));
    if (!v || typeof v !== "object") return { node: null, filled: false };
    var keys = Object.keys(v).filter(function (k) { return Number(v[k]) > 0; });
    if (!keys.length) return { node: null, filled: false };
    keys.sort(function (a, b) { return Number(v[b]) - Number(v[a]); });
    var total = keys.reduce(function (s, k) { return s + Number(v[k]); }, 0) || 1;
    var box = U.el("div", "blk-verbs");
    var mx = Number(v[keys[0]]) || 1;
    keys.forEach(function (k) {
      var row = U.el("div", "vb-row");
      var track = U.el("div", "vb-track");
      var fill = U.el("div", "vb-fill");
      fill.style.width = Math.max(2, Math.round((Number(v[k]) / mx) * 100)) + "%";
      U.add(track, fill);
      U.add(row, U.el("span", "vb-k", k), track,
        U.el("span", "vb-v", U.num(v[k]) + " · " + Math.round((Number(v[k]) / total) * 100) + "%"));
      U.add(box, row);
    });
    return { node: box, filled: true };
  }

  // ------------------------------------------------------------ 时间线（待产）
  function timeline(data, ctx) {
    var t = data && data.timeline;
    if (!Array.isArray(t) || !t.length) return { node: null, filled: false };
    var box = U.el("div", "blk-timeline");
    var mx = U.max(t.map(function (x) { return Number(x && x.n) || 0; })) || 1;
    t.slice(0, lim(ctx, "maxTimeline", 60)).forEach(function (x) {
      var row = U.el("div", "tl-row");
      var d = U.el("div", "tl-d", U.s(x.d));
      var track = U.el("div", "tl-track");
      var fill = U.el("div", "tl-fill");
      fill.style.width = Math.max(2, Math.round(((Number(x.n) || 0) / mx) * 100)) + "%";
      U.add(track, fill);
      U.add(row, d, track, U.el("div", "tl-v", U.num(x.n)));
      U.add(box, row);
    });
    return { node: box, filled: true };
  }

  window.QQ_BLOCKS_EMOJI = {
    "emojiOverview": overview,
    "emojiByHour": byHour,
    "emojiByMonth": byMonth,
    "emojiByWeek": byWeek,
    "emojiHeat": heat,
    "emojiCats": cats,
    "emojiMulti": multi,
    "emojiBare": bare,
    "emojiSolo": solo,
    "emojiContagion": contagion,
    "emojiChampion": champion,
    "emojiRibbon": ribbon,
    "persona": persona,
    "pairs": pairs,
    "interactVerbs": interactVerbs,
    "timeline": timeline
  };
})();
