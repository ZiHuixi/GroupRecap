/* 年轮（ring）· 主题脚本
 *
 * 这个文件决定「长什么样」的全部内容：每一屏怎么切、每个模块长什么样、
 * 模块之间怎么过渡、有没有装饰与页脚。舞台只把数据、版式树、头像地址交过来，
 * 不预设任何视觉（见 docs/THEME-CONTRACT.md §4）。
 *
 * 版式树由后端算好：layout.scenes 是扁平列表，每屏带 {id, tier, background,
 * modules, transition, index, no}。transition 已经按「同组用组过渡、跨组用默认
 * 过渡」解析完毕，这里只管把它翻成一个 CSS 能认的动效名。
 */
(function () {
  "use strict";

  var U = window.QQ_UTIL;
  var PRIM = window.QQ_PRIM || {};
  var SVG_NS = "http://www.w3.org/2000/svg";
  var SLOTS = { full: 1, half: 2, third: 3 };

  var data = {};
  var manifest = {};
  var layout = {};
  var ctx = {};

  // ---------------------------------------------------------------- 小工具

  function svg(tag, attrs) {
    var n = document.createElementNS(SVG_NS, tag);
    if (attrs) {
      Object.keys(attrs).forEach(function (k) { n.setAttribute(k, String(attrs[k])); });
    }
    return n;
  }

  function baseName(id) {
    return U.s(id).replace(/^(half|third)-/, "");
  }

  function definition(moduleId) {
    var mods = manifest.modules || {};
    return mods[U.s(moduleId)] || {};
  }

  // 模块声明的选项里，实例给了就用实例的，没给就用默认值
  function optionsOf(instance) {
    var schema = definition(instance && instance.module).options || {};
    var given = (instance && instance.options) || {};
    var out = {};
    Object.keys(schema).forEach(function (key) {
      var spec = schema[key] || {};
      out[key] = Object.prototype.hasOwnProperty.call(given, key) ? given[key] : spec.default;
    });
    return out;
  }

  function itemOf(instance) {
    var items = (data.blocks && data.blocks.items) || {};
    return items[U.s(instance && instance.source)] || null;
  }

  // 标题优先取模块选项，其次取分析项自己的名字 —— 同一个模块承接多项时才不会张冠李戴
  function heading(instance, opts) {
    var given = U.s(opts && opts.headline);
    if (given) return given;
    var it = itemOf(instance);
    return it ? U.s(it.name) : "";
  }

  function blk(className) {
    return U.el("div", "blk" + (className ? " " + className : ""));
  }

  function withHead(box, instance, opts) {
    var text = heading(instance, opts);
    if (text) U.add(box, U.el("h2", "blk-h", text));
    return box;
  }

  function primCtx() {
    return { avatarUrl: ctx.avatarUrl, avatars: ctx.data.avatars || {}, accent: ctx.accent };
  }

  // ---------------------------------------------------------------- 各模块画法

  function drawCover(instance, opts) {
    var p = instance.payload || {};
    var checks = Array.isArray(p.checks) ? p.checks : [];
    var name = "";
    var gid = "";
    var people = "";
    checks.forEach(function (c) {
      var label = U.s(c && c.label);
      var value = U.s(c && c.display) || U.num(c && c.value);
      if (label === "群名") name = value;
      else if (label === "群号") gid = value;
      else if (label === "发言人数") people = value;
    });
    var meta = ctx.data.meta || {};
    if (!name) name = U.s(meta.group_name);
    if (!gid) gid = U.s(meta.group_id);

    var range = meta.time_range || {};
    var from = U.s(range.start);
    var to = U.s(range.end);
    var days = meta.days || range.days;

    var box = blk("blk-cover");

    // 年轮：几圈同心圆，粗细随半径递减
    var rings = svg("svg", { viewBox: "0 0 200 200", "class": "cover-rings", "aria-hidden": "true" });
    [86, 70, 55, 41, 28].forEach(function (r, i) {
      rings.appendChild(svg("circle", {
        cx: 100, cy: 100, r: r,
        "class": "cover-ring cover-ring-" + i
      }));
    });
    U.add(box, rings);

    var inner = U.el("div", "cover-inner");
    var kicker = U.s(opts && opts.kicker);
    if (kicker) U.add(inner, U.el("p", "cover-kicker", kicker));
    U.add(inner, U.el("h1", "cover-name", name || "这个群"));

    var bits = [];
    if (gid) bits.push("群号 " + gid);
    if (people) bits.push(people + " 人说过话");
    if (bits.length) U.add(inner, U.el("p", "cover-meta", bits.join("　·　")));

    if (from || to) {
      var line = U.el("p", "cover-range");
      U.add(line, U.el("span", "cover-from", from || "—"));
      U.add(line, U.el("span", "cover-dash", "—"));
      U.add(line, U.el("span", "cover-to", to || "—"));
      if (days) U.add(line, U.el("span", "cover-days", U.num(days) + " 天"));
      U.add(inner, line);
    }

    if (opts && opts.showNote !== false) {
      var note = U.s(p.note);
      if (note) U.add(inner, U.el("p", "cover-note", note));
    }
    U.add(box, inner);
    return box;
  }

  function drawOrnament(instance, opts) {
    var box = blk("blk-ornament");
    var glyph = U.s(opts && opts.glyph);
    if (glyph) U.add(box, U.el("div", "orn-glyph", glyph));
    var text = U.s(opts && opts.text);
    if (text) U.add(box, U.el("p", "orn-text", text));
    return box;
  }

  function drawEnd(instance, opts) {
    var box = blk("blk-end");
    var one = U.s(opts && opts.line1);
    var two = U.s(opts && opts.line2);
    if (one) U.add(box, U.el("h1", "end-one", one));
    if (two) U.add(box, U.el("p", "end-two", two));
    return box;
  }

  // 大部分模块就是「标题 + 一个原语」，差别只在 CSS
  function primModule(primName) {
    return function (instance, opts) {
      var fn = PRIM[primName];
      if (typeof fn !== "function") return null;
      var node = fn(instance.payload, primCtx());
      if (!node) return null;
      var box = blk("blk-" + primName);
      withHead(box, instance, opts);
      U.add(box, node);
      return box;
    };
  }

  // 24 小时分布画成一圈年轮：每根辐条是一个小时，长度就是那一小时的分量
  function drawHourRing(instance, opts) {
    var p = instance.payload;
    var bins = p && Array.isArray(p.bins) ? p.bins : null;
    if (!bins || !bins.length) return null;

    var top = 0;
    var peak = null;
    bins.forEach(function (b) {
      var v = Number(b && b.value) || 0;
      if (v > top) { top = v; peak = b; }
    });
    if (top <= 0) top = 1;

    var box = blk("blk-hour");
    withHead(box, instance, opts);

    var cx = 100, cy = 100, r0 = 26, r1 = 86;
    var ring = svg("svg", { viewBox: "0 0 200 200", "class": "hour-svg" });
    ring.appendChild(svg("circle", { cx: cx, cy: cy, r: r0 - 3, "class": "hour-hub" }));
    ring.appendChild(svg("circle", { cx: cx, cy: cy, r: r1, "class": "hour-edge" }));

    bins.forEach(function (b, i) {
      var v = (Number(b && b.value) || 0) / top;
      var angle = (i / bins.length) * Math.PI * 2 - Math.PI / 2;
      var reach = r0 + (r1 - r0) * (0.12 + 0.88 * v);
      var spoke = svg("line", {
        x1: cx + Math.cos(angle) * r0,
        y1: cy + Math.sin(angle) * r0,
        x2: cx + Math.cos(angle) * reach,
        y2: cy + Math.sin(angle) * reach,
        "class": "hour-spoke" + (b === peak ? " hour-spoke-peak" : "")
      });
      var label = svg("title", {});
      label.textContent = U.s(b && b.x) + "　" + (U.s(b && b.display) || U.num(b && b.value));
      spoke.appendChild(label);
      ring.appendChild(spoke);
    });

    [0, 6, 12, 18].forEach(function (hour) {
      var angle = (hour / 24) * Math.PI * 2 - Math.PI / 2;
      var tick = svg("text", {
        x: cx + Math.cos(angle) * (r1 + 8),
        y: cy + Math.sin(angle) * (r1 + 8) + 3,
        "text-anchor": "middle",
        "class": "hour-tick"
      });
      tick.textContent = (hour < 10 ? "0" : "") + hour;
      ring.appendChild(tick);
    });

    var core = svg("text", { x: cx, y: cy + 2, "text-anchor": "middle", "class": "hour-core-v" });
    core.textContent = peak ? U.s(peak.x) : "—";
    ring.appendChild(core);
    var core2 = svg("text", { x: cx, y: cy + 14, "text-anchor": "middle", "class": "hour-core-k" });
    core2.textContent = peak ? (U.s(peak.display) || "") : "";
    ring.appendChild(core2);

    U.add(box, ring);
    var note = U.s(p.note);
    if (note) U.add(box, U.el("p", "pr-note", note));
    return box;
  }

  // 活跃度曲线：铺满整屏的面积图，峰值单独标出来
  function drawCurve(instance, opts) {
    var p = instance.payload;
    var points = p && Array.isArray(p.points) ? p.points : null;
    if (!points || points.length < 2) return null;

    var values = points.map(function (q) {
      var v = q && q.y !== undefined ? Number(q.y) : Number(q && q.value);
      return isFinite(v) ? v : 0;
    });
    var top = 0;
    var peakAt = 0;
    values.forEach(function (v, i) { if (v > top) { top = v; peakAt = i; } });
    if (top <= 0) top = 1;

    var box = blk("blk-curve");
    withHead(box, instance, opts);

    var chart = svg("svg", { viewBox: "0 0 100 100", "preserveAspectRatio": "none", "class": "curve-svg" });
    var step = values.length > 1 ? 100 / (values.length - 1) : 100;
    var path = [];
    var area = ["M 0 100"];
    values.forEach(function (v, i) {
      var x = i * step;
      var y = 100 - (v / top) * 96;
      path.push((i ? " L " : "M ") + x.toFixed(2) + " " + y.toFixed(2));
      area.push(" L " + x.toFixed(2) + " " + y.toFixed(2));
    });
    area.push(" L 100 100 Z");

    chart.appendChild(svg("path", { d: area.join(""), "class": "curve-area" }));
    chart.appendChild(svg("path", { d: path.join(""), "class": "curve-line" }));
    var peakX = peakAt * step;
    var peakY = 100 - (values[peakAt] / top) * 96;
    var dot = svg("circle", { cx: peakX, cy: peakY, r: 1.6, "class": "curve-peak" });
    var tip = svg("title", {});
    tip.textContent = "峰值 " + U.num(values[peakAt]);
    dot.appendChild(tip);
    chart.appendChild(dot);

    U.add(box, chart);

    var axis = U.el("div", "curve-axis");
    U.add(axis, U.el("span", "curve-x", U.s(points[0] && points[0].x)));
    U.add(axis, U.el("span", "curve-x", U.s(points[peakAt] && points[peakAt].x)));
    U.add(axis, U.el("span", "curve-x", U.s(points[points.length - 1] && points[points.length - 1].x)));
    U.add(box, axis);

    var units = U.s(p && p.unit);
    U.add(box, U.el("p", "curve-peak-note", "最高 " + U.num(values[peakAt]) + (units ? " " + units : "") + "　·　" + U.s(points[peakAt] && points[peakAt].x)));
    var note = U.s(p && p.note);
    if (note) U.add(box, U.el("p", "pr-note", note));
    return box;
  }

  // 表情热力：星期 × 小时的一张热力图；没有 y 的数据（月度冠军）退回原语的列式画法
  function drawHeat(instance, opts) {
    var p = instance.payload;
    var cells = p && Array.isArray(p.cells) ? p.cells : null;
    if (!cells || !cells.length) return null;
    var hasY = cells.some(function (c) { return U.s(c && c.y); });
    if (!hasY) return primModule("calendar")(instance, opts);

    var xs = [];
    var ys = [];
    var map = {};
    var top = 0;
    cells.forEach(function (c) {
      var x = U.s(c && c.x) || "—";
      var y = U.s(c && c.y) || "—";
      if (xs.indexOf(x) < 0) xs.push(x);
      if (ys.indexOf(y) < 0) ys.push(y);
      map[x + "|" + y] = c;
      var v = Number(c && c.value) || 0;
      if (v > top) top = v;
    });
    if (top <= 0) top = 1;

    // 「00 点 / 周一」这类标签按数字先后排，数据给的顺序未必是有序的
    function order(labels) {
      var nums = labels.map(function (t) { return parseInt(t, 10); });
      if (nums.some(function (n) { return !isFinite(n); })) return labels;
      return labels.slice().sort(function (a, b) { return parseInt(a, 10) - parseInt(b, 10); });
    }
    xs = order(xs);
    ys = order(ys);

    var box = blk("blk-heat");
    withHead(box, instance, opts);

    var grid = U.el("div", "heat-grid");
    grid.style.gridTemplateColumns = "auto repeat(" + xs.length + ", minmax(0, 1fr))";

    U.add(grid, U.el("div", "heat-corner", ""));
    xs.forEach(function (x) { U.add(grid, U.el("div", "heat-col", x)); });

    ys.forEach(function (y) {
      U.add(grid, U.el("div", "heat-row", y));
      xs.forEach(function (x) {
        var c = map[x + "|" + y];
        var v = Number(c && c.value) || 0;
        var cell = U.el("div", "heat-cell");
        if (v > 0) {
          cell.style.background = U.alpha(ctx.accent, 0.08 + 0.92 * (v / top));
          cell.title = x + " " + y + "：" + (U.s(c.display) || U.num(v));
        }
        U.add(grid, cell);
      });
    });

    U.add(box, grid);
    var note = U.s(p.note);
    if (note) U.add(box, U.el("p", "pr-note", note));
    return box;
  }

  // MBTI 墙：名字 + 类型徽章 + 消息数
  function drawMbti(instance, opts) {
    var p = instance.payload;
    var rows = p && Array.isArray(p.rows) ? p.rows : null;
    if (!rows || !rows.length) return primModule("person")(instance, opts);

    var box = blk("blk-mbti");
    withHead(box, instance, opts);

    var wall = U.el("div", "mbti-wall");
    rows.forEach(function (r, i) {
      var cell = U.el("div", "mbti-cell");
      U.add(cell, U.el("span", "mbti-no", U.num(r.rank !== undefined ? r.rank : i + 1)));
      U.add(cell, U.el("span", "mbti-name", PRIM.nameOf ? PRIM.nameOf(r) : (U.s(r.name) || U.s(r.key))));
      U.add(cell, U.el("span", "mbti-type", U.s(r.type) || "—"));
      U.add(wall, cell);
    });
    U.add(box, wall);

    if (p.undetermined !== undefined) {
      U.add(box, U.el("p", "mbti-extra", "另有 " + U.num(p.undetermined) + " 人四轴证据不足，判不出类型"));
    }
    var note = U.s(p.note);
    if (note) U.add(box, U.el("p", "pr-note", note));
    return box;
  }

  /* 这些模块有自己的画法，不是「标题 + 一个原语」。
     其余模块一律看它拿到的数据是什么原语 —— 模块 id 只决定 CSS 皮肤
     （data-mod 属性），同一原语在不同主题里因此可以长成完全不同的样子。 */
  var SPECIAL = {
    cover: drawCover,
    ornament: drawOrnament,
    "end-card": drawEnd,
    "hour-ring": drawHourRing,
    curve: drawCurve,
    "heat-grid": drawHeat,
    "mbti-wall": drawMbti
  };

  function primOf(instance) {
    var it = itemOf(instance);
    var fromItem = U.s(it && it.prim);
    if (fromItem) return fromItem;
    return U.s(instance && instance.payload && instance.payload.prim);
  }

  function drawModule(instance) {
    if (!instance) return null;
    var modId = U.s(instance.module);
    var special = SPECIAL[baseName(modId)];
    if (typeof special === "function") {
      //: 编辑器靠 data-mod 认出「这一处是哪个模块」，所以特有画法也要打上标记 ——
      //: 少了这一句，封面 / 时环 / 热格这些屏在编辑器里就没有可点的地方（实测踩过）。
      var made = special(instance, optionsOf(instance));
      if (made) made.setAttribute("data-mod", modId);
      return made;
    }

    var prim = primOf(instance);
    var fn = PRIM[prim];
    if (typeof fn !== "function") return null;
    var node = fn(instance.payload, primCtx());
    if (!node) return null;

    var box = blk("blk-" + prim);
    box.setAttribute("data-mod", modId);
    withHead(box, instance, optionsOf(instance));
    U.add(box, node);
    return box;
  }

  // 一屏里那个槽（half / third 才有）
  function drawSlot(scene, index) {
    var instance = (scene.modules || [])[index];
    var slot = U.el("div", "slot");
    if (!instance) {
      U.add(slot, U.el("div", "slot-empty"));
      return slot;
    }
    var node = drawModule(instance);
    if (!node) {
      U.add(slot, U.el("div", "slot-empty"));
      return slot;
    }
    U.add(slot, node);
    return slot;
  }

  // ---------------------------------------------------------------- 屏

  function motionName(transition) {
    var map = manifest.transitions || {};
    return U.s(map[U.s(transition)]) || "none";
  }

  function buildScene(scene) {
    var tier = U.s(scene.tier) || "full";
    var sec = U.el("section", "sc");
    sec.setAttribute("data-scene", U.s(scene.id) || "scene");
    sec.setAttribute("data-tier", tier);
    sec.setAttribute("data-m", motionName(scene.transition));

    var inner = U.el("div", "sc-inner");

    if (tier === "full") {
      var node = drawModule((scene.modules || [])[0]);
      if (!node) return null;
      U.add(inner, node);
    } else {
      var bg = scene.background || {};
      var frame = U.el("div", "sc-bg");
      frame.setAttribute("data-bg", U.s(bg.module) || "bg");
      var opts = optionsOf({ module: bg.module, options: bg.options });
      var label = U.s(opts.headline);
      if (label) U.add(frame, U.el("p", "bg-head", label));
      var slots = U.el("div", "bg-slots");
      var count = SLOTS[tier] || 1;
      for (var i = 0; i < count; i++) U.add(slots, drawSlot(scene, i));
      U.add(frame, slots);
      U.add(inner, frame);
    }

    U.add(sec, inner);
    return sec;
  }

  // ---------------------------------------------------------------- 进度环

  var railBar = null;

  function paintRail(index) {
    if (!railBar) return;
    var total = window.QQ_STAGE && window.QQ_STAGE.scenes ? window.QQ_STAGE.scenes().length : 0;
    if (total < 2) { railBar.style.height = "100%"; return; }
    railBar.style.height = ((index + 1) / total * 100).toFixed(2) + "%";
  }

  function buildRail() {
    var rail = document.getElementById("rail");
    if (!rail) return;
    U.clear(rail);
    railBar = U.el("span", "rail-bar");
    U.add(rail, railBar);
    paintRail(0);
  }

  // ---------------------------------------------------------------- 入场

  var observer = null;

  function watch(scenes) {
    if (typeof window.IntersectionObserver !== "function") {
      scenes.forEach(function (el) { el.classList.add("is-in"); });
      return;
    }
    observer = new window.IntersectionObserver(function (entries) {
      entries.forEach(function (entry) {
        if (!entry.isIntersecting) return;
        entry.target.classList.add("is-in");
        observer.unobserve(entry.target);
      });
    }, { threshold: 0.18 });
    scenes.forEach(function (el) { observer.observe(el); });
  }

  function unwatch() {
    if (observer) { observer.disconnect(); observer = null; }
  }

  // ---------------------------------------------------------------- 入口

  // 清单里的颜色写进 CSS 变量，样式表只管怎么用，不管用哪几个色
  function paintTheme() {
    var theme = manifest.theme || {};
    var root = document.documentElement;
    var vars = {
      accent: theme.accent,
      accent2: theme.accent2,
      paper: theme.paper,
      ink: theme.ink
    };
    Object.keys(vars).forEach(function (key) {
      var value = U.s(vars[key]);
      if (value) root.style.setProperty("--" + key, value);
    });
  }

  function render(reportData, reportManifest, reportLayout) {
    data = reportData || {};
    manifest = reportManifest || {};
    layout = reportLayout || {};
    var stage = window.QQ_STAGE || {};
    var theme = manifest.theme || {};
    ctx = {
      data: data,
      manifest: manifest,
      accent: U.s(theme.accent) || "#d8a13f",
      avatarUrl: typeof stage.avatarUrl === "function" ? stage.avatarUrl : function () { return ""; }
    };

    paintTheme();

    var deck = document.getElementById("deck");
    if (!deck) return;
    U.clear(deck);
    unwatch();

    var list = Array.isArray(layout.scenes) ? layout.scenes : [];
    var built = [];
    list.forEach(function (scene) {
      var node = buildScene(scene);
      if (!node) return;
      U.add(deck, node);
      built.push(node);
    });

    if (!built.length) {
      var empty = U.el("section", "sc sc-empty");
      U.add(empty, U.el("p", "empty-text", "这份报告没有可呈现的数据"));
      U.add(deck, empty);
      built.push(empty);
    }

    buildRail();
    watch(built);

    if (stage.onSceneEnter) stage.onSceneEnter(function (el, index) { paintRail(index); });
  }

  function destroy() {
    unwatch();
    railBar = null;
  }

  window.QQ_THEME = { render: render, destroy: destroy };

  // 单文件版里由启动块把 __REPORT_BOOT_MANUAL__ 置为 true，交给这里主动开演
  if (window.__REPORT_BOOT_MANUAL__) {
    if (window.QQ_STAGE && typeof window.QQ_STAGE.start === "function") window.QQ_STAGE.start();
  }
})();