/* 年轮（ring）· 主题脚本
 *
 * 这个文件决定「长什么样」的全部内容：每一屏怎么切、每个模块长什么样、
 * 模块之间怎么过渡、有没有装饰与页脚。舞台只把数据、版式树、头像地址交过来，
 * 不预设任何视觉（见 docs/REPORT-TEMPLATE-EDITOR-STANDARD.md §6.8）。
 *
 * 版式树由后端算好：layout.scenes 是扁平列表，每屏带 {id, tier, background,
 * modules, motion, groupBoundary, group, index, no}（契约 §1.4）。
 * motion.css 是后端按清单 motions 映射好的 CSS 动效名，主题不该再查表 ——
 * 这里只管把它写到 data-m 上，剩下的事样式表做。
 */
(function () {
  "use strict";

  var U = window.QQ_UTIL;
  var PRIM = window.QQ_PRIM || {};
  var SVG_NS = "http://www.w3.org/2000/svg";
  var SLOTS = { full: 1, half: 2, third: 3 };

  /* 跨屏接力示范（契约 §2.4）：同一段里每屏挂一枚同名刻度，翻页时用
     stage.measureShared 量两屏的位置，让一枚珠子飞过去。这枚珠子是「这一段
     一直在继续」的视觉记号，所以只挑一段来做 —— 全篇都挂就成噪声了。 */
  var SHARE_GROUP = { voice: "voice-mark" };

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
    var p = (instance.inputs && instance.inputs.profile) || instance.payload || {};
    var checks = Array.isArray(p.checks) ? p.checks : [];
    var name = "";
    var gid = "";
    var people = "";
    checks.forEach(function (c) {
      var label = U.s(c && c.label);
      var value = U.s(c && c.display) || U.s(c && c.value);
      if (label === "群名") name = value;
      else if (label === "群号") gid = value;
      else if (label === "发言人数") people = c && c.value !== undefined ? U.num(c.value) : value.replace(/\s*人$/, "");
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
    slot.setAttribute("data-slot", String(index));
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

  /* 后端已经把清单里的 motions 表翻成 CSS 动效名（契约 §1.4 的 scene.motion.css），
     主题再查一遍 manifest 只会查出 undefined —— 这里只负责取值与兜底。 */
  function motionCss(scene) {
    return U.s(scene && scene.motion && scene.motion.css) || "none";
  }

  /* 动效参数是**主题自己解释**的（契约 §1.3：后端原样透传，不解释）。
     这里只认两个：duration（毫秒）与 stagger（毫秒）。
     认不出的键不报错也不画 —— 主题不该因为别人多塞了一个键就崩掉。
     参数落到 CSS 变量上，样式表按它算时长，这样同一份清单换数字就能改节奏。 */
  function applyMotionVars(sec, scene) {
    var params = (scene && scene.motion && scene.motion.params) || {};
    var duration = Number(params.duration);
    if (isFinite(duration) && duration > 0) {
      sec.style.setProperty("--m-dur", duration + "ms");
    }
    var stagger = Number(params.stagger);
    if (isFinite(stagger) && stagger >= 0) {
      sec.style.setProperty("--m-stagger", stagger + "ms");
    }
  }

  function buildScene(scene) {
    var tier = U.s(scene.tier) || "full";
    var sec = U.el("section", "sc");
    sec.setAttribute("data-scene", U.s(scene.id) || "scene");
    sec.setAttribute("data-tier", tier);
    sec.setAttribute("data-m", motionCss(scene));
    applyMotionVars(sec, scene);
    // 段边界与段名都落到 DOM 上：样式表按 data-gb 决定「这是不是一个段的首/末屏」，
    // 舞台在 layout 与 DOM 对不齐时也靠它们认段（契约 §2.4 的同段配对）。
    var groupBoundary = U.s(scene.groupBoundary) || "inside";
    var group = U.s(scene.group);
    sec.setAttribute("data-gb", groupBoundary);
    if (group) sec.setAttribute("data-group", group);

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

    // 跨屏接力示范（契约 §2.4）：voice 这一段的每一屏都挂一枚同名刻度。
    // key 只在这里出现一次 —— 同屏挂两个同 key 的元素会让舞台的索引只剩最后一个。
    var shareKey = SHARE_GROUP[U.s(scene.group)];
    if (shareKey) {
      var mark = U.el("span", "share-mark");
      mark.setAttribute("data-share", shareKey);
      U.add(sec, mark);
    }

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

  /* is-in 是可重播的：进场时先摘掉再挂上，退回上一屏才会重新入场（契约 §2.1）。
     用 observer 而不是翻页事件驱动，是为了在编辑器预览里也成立 —— 那边舞台
     可能还没起，但屏照样要能看见。 */
  function reveal(el) {
    el.classList.remove("is-in");
    void el.offsetWidth;          // 让「摘掉之后的初始姿态」真的落到样式上
    el.classList.add("is-in");
  }

  function watch(scenes) {
    if (typeof window.IntersectionObserver !== "function") {
      scenes.forEach(function (el) { el.classList.add("is-in"); });
      return;
    }
    observer = new window.IntersectionObserver(function (entries) {
      entries.forEach(function (entry) {
        if (entry.isIntersecting) reveal(entry.target);
        else if (entry.intersectionRatio <= 0) entry.target.classList.remove("is-in");
      });
    }, { threshold: [0, 0.18] });
    scenes.forEach(function (el) { observer.observe(el); });
  }

  function unwatch() {
    if (observer) { observer.disconnect(); observer = null; }
  }

  // ---------------------------------------------------------------- 跨屏接力

  var shareDot = null;
  var shareAnim = null;
  var shareHooked = false;

  function shareKeyIn(el) {
    if (!el || typeof el.querySelector !== "function") return "";
    var node = el.querySelector("[data-share]");
    return node ? U.s(node.getAttribute("data-share")) : "";
  }

  function shareDotNode() {
    var stage = window.QQ_STAGE || {};
    if (!stage.overlay) return null;
    if (shareDot && shareDot.isConnected) return shareDot;
    shareDot = U.el("span", "share-dot");
    stage.overlay.appendChild(shareDot);
    return shareDot;
  }

  /* 同一分段内换屏时，让一枚刻度从上一屏的量点飞向下一屏的量点。
     两个矩形都是在翻页事件这一刻量的 —— 上一屏已经退到视口上方，下一屏正从
     下方进来，所以这条轨迹正好跨过屏幕中部。舞台只报位置（measureShared），
     跨段时它返回 null，这里就什么都不做 —— 换章本来就是要断开的地方。 */
  function relay(info) {
    var stage = window.QQ_STAGE || {};
    if (!info || typeof stage.measureShared !== "function") return;
    var key = shareKeyIn(info.toEl);
    if (!key) return;
    var spot = stage.measureShared(key, { from: info.from, to: info.to });
    if (!spot) return;
    var dot = shareDotNode();
    if (!dot) return;

    /* 翻页事件到达时上一屏已经滚出视口，起点常常是个负数 —— 直接拿来当起点，
       珠子会在画面外飞掉大半程，只在最后一瞬闪一下。所以把起点夹到视口边缘：
       看起来就是「那枚刻度从屏幕上方滑进来、落到新一屏的刻度上」。 */
    var ax = clamp(spot.fromRect.left + spot.fromRect.width / 2, -6, window.innerWidth + 6);
    var ay = clamp(spot.fromRect.top + spot.fromRect.height / 2, -6, window.innerHeight + 6);

    /* 落点不能用这一刻的 toRect：滚动（smooth）驱动下事件是在半路上发的，等滚完
       刻度早又上移了一段，珠子会落在它下面几百像素。改用「刻度相对所在屏的偏移」
       —— 屏对齐到视口顶之后，这个偏移就是刻度在视口里的位置，与滚了多远无关。 */
    var sceneTop = info.toEl.getBoundingClientRect().top;
    var bx = spot.toRect.left + spot.toRect.width / 2;
    var by = spot.toRect.top + spot.toRect.height / 2 - sceneTop;

    if (shareAnim && typeof shareAnim.cancel === "function") shareAnim.cancel();
    dot.style.left = ax + "px";
    dot.style.top = ay + "px";
    dot.style.opacity = "0.9";
    if (typeof dot.animate !== "function") return;
    shareAnim = dot.animate(
      [
        { left: ax + "px", top: ay + "px", opacity: 0.9 },
        { left: bx + "px", top: by + "px", opacity: 0 }
      ],
      { duration: 620, easing: "cubic-bezier(0.22, 1, 0.36, 1)", fill: "forwards" }
    );
  }

  function clamp(value, min, max) {
    return value < min ? min : value > max ? max : value;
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
    // 换屏时量一次跨屏刻度（契约 §2.4）。render 可能被重复调用，
    // 舞台自己是按键去重的，但 ring 这边也别反复挂 —— 挂一次就够。
    if (!shareHooked && typeof stage.onPageChange === "function") {
      stage.onPageChange(relay);
      shareHooked = true;
    }
  }

  function destroy() {
    unwatch();
    if (shareAnim && typeof shareAnim.cancel === "function") shareAnim.cancel();
    shareAnim = null;
    if (shareDot) { shareDot.remove(); shareDot = null; }
    railBar = null;
  }

  window.QQ_THEME = { render: render, destroy: destroy };

  // 单文件版里由启动块把 __REPORT_BOOT_MANUAL__ 置为 true，交给这里主动开演
  if (window.__REPORT_BOOT_MANUAL__) {
    if (window.QQ_STAGE && typeof window.QQ_STAGE.start === "function") window.QQ_STAGE.start();
  }
})();
