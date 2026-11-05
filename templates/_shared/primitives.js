/* 12 原语默认设计渲染器（primitives）—— Phase H-3 核心交付。
 *
 * 定位：18 个设计单元里「没有单独设计时的兜底」。用户原话（m31974）：
 *   「没做单独设计、用户又选了的，要走原语默认设计」。
 * 也就是说 —— 任何分析项（207 项 insight）只要声明里写了 prim，模板就调这里的
 * 同名渲染器把它画出来；模板只认原语，不认具体 id。
 *
 * 签名：(data, ctx) -> {node, filled}（旧目录块渲染器退场后，这是模板层唯一的渲染器族）
 *   data = 原语 payload（{prim, rows|pairs|bins|points|checks|words|nodes|cells, unit, note}）；
 *          也接受外层包了一层的分析项对象（data.payload 优先）。
 *   ctx  = { block, spec, theme, avatarUrl, sceneId, manifest, limits }
 *
 * 铁律（沿用旧目录块渲染器那套，XSS 与静默截断的约束不变）：
 *   1. 绝不写 innerHTML / insertAdjacentHTML —— 全部 U.el / U.add / createTextNode
 *      （群名、昵称、梗文本、文件名全是用户原话，拼 HTML 就是 XSS）
 *   2. 空数据返回 {node:null, filled:false}，引擎据此不画空框
 *   3. 数值只走 U.num；display 是后端算好的最终展示文本，优先直接用，不重算
 *   4. 每个渲染器自己按 ctx.limits 截断，并在截断处写明「显示前 N …」——静默截断等于骗人
 *   5. CSS 类名一律 pr- 前缀，结构尽量扁平：div.pr-<prim> > div.pr-row > span.pr-val
 *   6. limits 里的 0 是合法值 = 这一段不画（用于把同一块拆到多屏时不重复）
 */
(function () {
  "use strict";

  var U = window.QQ_UTIL;
  var EMPTY = { node: null, filled: false };
  var TEXT_CLIP = 90;      // record 的 text 是「摘句」，不是全文（rec.longest 有 4485 字）

  // 模板可以比后端更保守：每屏用 limits 声明自己愿意画多少条，缺省用这里的默认值。
  function lim(ctx, key, dflt) {
    var l = (ctx && ctx.limits) || {};
    var v = l[key];
    return (typeof v === "number" && v >= 0) ? v : dflt;
  }

  // ---------------------------------------------------------------- 公共小件

  function payload(data) {
    if (data && data.payload && typeof data.payload === "object" && data.payload.prim) {
      return data.payload;
    }
    return data || {};
  }

  function unitOf(p, ctx) {
    var spec = (ctx && ctx.spec) || {};
    return U.s(spec.unit) || U.s(p && p.unit);
  }

  // 把文本末尾那个「原语自带的单位」换成用户指定的单位（plan.pages[].specs 的 unit）。
  // 只认「整段以 base 结尾」这一种情形 —— 复合文案（「中位 204 秒 · 12 次」）不动：
  // 猜错单位比不改更糟，宁可原样。
  function unitSwap(text, base, want) {
    if (!text || !base || !want || base === want) return text;
    if (text.slice(-base.length) !== base) return text;
    return text.slice(0, text.length - base.length) + want;
  }

  // display 已经是后端算好的最终文本 → 直接用；缺了才用 value + 单位兜底（不重算）
  function valueText(row, p, ctx) {
    var d = U.s(row && row.display);
    var want = U.s((ctx && ctx.spec && ctx.spec.unit) || "");
    var base = U.s(p && p.unit);
    if (d) return want ? unitSwap(d, base, want) : d;
    var u = unitOf(p, ctx);
    return U.num(row && row.value) + (u ? " " + u : "");
  }

  function nameOf(row) {
    return U.s(row && row.name) || U.s(row && row.label) || U.s(row && row.key) || "（无名）";
  }

  // 头像占位用的首字：代理对（emoji）要取两个码元，否则会切出半个字符
  function firstChar(v) {
    var t = U.s(v);
    if (!t) return "·";
    var c = t.charCodeAt(0);
    if (c >= 0xD800 && c <= 0xDBFF && t.length > 1) return t.slice(0, 2);
    return t.slice(0, 1);
  }

  function clip(v, n) {
    var t = U.s(v);
    return t.length > n ? t.slice(0, n) + "…" : t;
  }

  // 头像文件名：payload 里没有 avatars（只有 row.uin），所以要三级来源都试一遍
  function avatarsOf(data, p, ctx) {
    if (data && data.avatars) return data.avatars;
    if (p && p.avatars) return p.avatars;
    if (ctx && ctx.avatars) return ctx.avatars;
    return {};
  }

  function avatarUrlOf(ctx) {
    var f = ctx && ctx.avatarUrl;
    return typeof f === "function" ? f : function () { return ""; };
  }

  function addNote(box, text) {
    var t = U.s(text);
    if (t) U.add(box, U.el("div", "pr-note", t));
  }

  function addMore(box, shown, total, kind) {
    if (total > shown) {
      U.add(box, U.el("div", "pr-more",
        "显示前 " + U.num(shown) + " " + kind + "，共 " + U.num(total) + " " + kind));
    }
  }

  function numOf(v) {
    var n = Number(v);
    return isFinite(n) ? n : 0;
  }

  function minOf(arr) {
    var m = Infinity;
    for (var i = 0; i < (arr || []).length; i++) {
      var v = numOf(arr[i]);
      if (v < m) m = v;
    }
    return m === Infinity ? 0 : m;
  }

  // SVG 只能走 createElementNS；class 在 SVG 上要用 setAttribute（className 是只读对象）
  function svgEl(tag, cls) {
    var n = document.createElementNS("http://www.w3.org/2000/svg", tag);
    if (cls) n.setAttribute("class", cls);
    return n;
  }

  // ---------------------------------------------------------------- 1. rank

  function rank(data, ctx) {
    var p = payload(data);
    var rows = Array.isArray(p.rows) ? p.rows : [];
    if (!rows.length) return EMPTY;
    var L = function (k, d) { return lim(ctx, k, d); };
    var cap = L("maxRank", 10);
    if (!cap) return EMPTY;

    var box = U.el("div", "pr-rank");
    var list = U.el("div", "pr-rows");
    var av = avatarsOf(data, p, ctx);
    var url = avatarUrlOf(ctx);

    rows.slice(0, cap).forEach(function (r, i) {
      var row = U.el("div", "pr-row");
      U.add(row, U.el("span", "pr-no", U.num(r.rank !== undefined ? r.rank : i + 1)));
      var file = U.avatarFile(av, r);
      if (file) {
        var img = U.el("img", "pr-av");
        img.loading = "lazy";
        img.alt = "";
        img.src = url(file);
        U.add(row, img);
      } else {
        U.add(row, U.el("span", "pr-av pr-av-blank", firstChar(r.name || r.label || r.key)));
      }
      U.add(row, U.el("span", "pr-name", nameOf(r)));
      U.add(row, U.el("span", "pr-val", valueText(r, p, ctx)));
      U.add(list, row);
    });

    U.add(box, list);
    addMore(box, Math.min(rows.length, cap), rows.length, "条");

    // 部分 rank 会额外挂一条「冠军详情」：msg.longPost 的 record（最长正文）
    // 与 rec.emojiBomb 的 best（单条表情最多）。榜单本身只有计数，
    // 真正的内容（那段 4485 字的正文）只在这个字段里 —— 不画就等于丢了。
    var hl = p.record || p.best;
    if (hl && typeof hl === "object") {
      var hbox = U.el("div", "pr-rank-hl");
      var hwho = U.s(hl.who);
      var hmeta = [U.s(hl.chars) ? U.num(hl.chars) + " 字" : "", U.s(hl.count) ? U.num(hl.count) + " 个" : "",
        U.s(hl.time)].filter(Boolean).join(" · ");
      U.add(hbox,
        hwho ? U.el("span", "pr-rank-hl-who", hwho) : null,
        hmeta ? U.el("span", "pr-rank-hl-meta", hmeta) : null);
      var htext = U.s(hl.text);
      if (htext) U.add(hbox, U.el("div", "pr-rec-text", clip(htext, TEXT_CLIP)));
      U.add(box, hbox);
    }

    addNote(box, p.note);
    return { node: box, filled: true };
  }

  // ---------------------------------------------------------------- 2. pairs

  function pairs(data, ctx) {
    var p = payload(data);
    var list0 = Array.isArray(p.pairs) ? p.pairs : [];
    if (!list0.length) return EMPTY;
    var L = function (k, d) { return lim(ctx, k, d); };
    var cap = L("maxPairs", 8);
    if (!cap) return EMPTY;

    var box = U.el("div", "pr-pairs");
    var list = U.el("div", "pr-pairs-list");

    list0.slice(0, cap).forEach(function (r, i) {
      var card = U.el("div", "pr-pair");
      // 两种 payload 都用：a/a_name/b/b_name 与 from/fromName/to/toName
      var a = U.s(r.a_name) || U.s(r.a) || U.s(r.fromName) || U.s(r.from) || "（空）";
      var b = U.s(r.b_name) || U.s(r.b) || U.s(r.toName) || U.s(r.to) || "（空）";
      U.add(card,
        U.el("span", "pr-pair-no", U.num(r.rank !== undefined ? r.rank : i + 1)),
        U.el("span", "pr-pair-a", a),
        U.el("span", "pr-pair-mid", "↔"),
        U.el("span", "pr-pair-b", b),
        U.el("span", "pr-val", valueText(r, p, ctx)));
      U.add(list, card);
    });

    U.add(box, list);
    addMore(box, Math.min(list0.length, cap), list0.length, "对");
    addNote(box, p.note);
    return { node: box, filled: true };
  }

  // ---------------------------------------------------------------- 3. dist

  // 横向条形图，三种子型靠 bin 数量自适应：
  //   ≤8 个 bin = 定类 / 交叉（每个 bin 是一个类别或一个时段的占比）
  //   >8 个 bin = 长尾（zipf、扩展名谱），默认只画前 maxBins 条并注明
  function dist(data, ctx) {
    var p = payload(data);
    var bins = Array.isArray(p.bins) ? p.bins : [];
    if (!bins.length) return EMPTY;
    var L = function (k, d) { return lim(ctx, k, d); };
    var cap = L("maxBins", 12);
    if (!cap) return EMPTY;

    var box = U.el("div", "pr-dist" + (bins.length > 8 ? " pr-dist-long" : " pr-dist-cat"));
    var vals = bins.map(function (b) { return numOf(b.value); });
    var mx = U.max(vals);
    if (mx <= 0) mx = 1;
    var list = U.el("div", "pr-bars");

    bins.slice(0, cap).forEach(function (b) {
      var v = numOf(b.value);
      var row = U.el("div", "pr-row pr-bar-row");
      var track = U.el("div", "pr-track");
      var bar = U.el("div", "pr-bar");
      bar.style.width = (v > 0 ? Math.max(2, Math.round((v / mx) * 100)) : 0) + "%";
      U.add(track, bar);
      U.add(row,
        U.el("span", "pr-bin", U.s(b.x) || U.s(b.label) || U.s(b.key) || "—"),
        track,
        U.el("span", "pr-val", valueText(b, p, ctx)));
      U.add(list, row);
    });

    U.add(box, list);
    addMore(box, Math.min(bins.length, cap), bins.length, "条");

    // struct.zipf 这类长尾会给拟合参数：有就补一行，没有就不编
    if (typeof p.slope === "number") {
      var fit = "幂律拟合：斜率 " + U.num(p.slope);
      if (typeof p.intercept === "number") fit += " · 截距 " + U.num(p.intercept);
      U.add(box, U.el("div", "pr-dist-fit", fit));
    }
    addNote(box, p.note);
    return { node: box, filled: true };
  }

  // ---------------------------------------------------------------- 4. series

  // 折线：0 值必须断开 —— 连起来会画出「假谷」，把「那天没人说话」变成「活跃度掉到 0 又回升」。
  function series(data, ctx) {
    var p = payload(data);
    var pts = Array.isArray(p.points) ? p.points : [];
    if (!pts.length) return EMPTY;
    var L = function (k, d) { return lim(ctx, k, d); };
    var capDots = L("maxPoints", 24);
    if (!capDots) return EMPTY;

    var ys = pts.map(function (o) { return numOf(o.value !== undefined ? o.value : o.y); });
    var hi = U.max(ys);
    var lo = minOf(ys);
    if (lo > 0) lo = 0;                    // 基线固定 0：条数/体积/占比都不许「从中间开始画」
    if (hi === lo) hi = lo + 1;
    var n = pts.length;
    var xOf = function (i) { return n === 1 ? 50 : (i / (n - 1)) * 100; };
    var yOf = function (v) { return 100 - ((v - lo) / (hi - lo)) * 100; };

    var box = U.el("div", "pr-series");
    var svg = svgEl("svg", "pr-svg");
    svg.setAttribute("viewBox", "0 0 100 100");
    svg.setAttribute("preserveAspectRatio", "none");
    svg.setAttribute("aria-hidden", "true");

    // 0 基线
    var base = svgEl("line", "pr-base");
    base.setAttribute("x1", "0");
    base.setAttribute("x2", "100");
    base.setAttribute("y1", String(Math.round(yOf(Math.max(lo, 0)) * 100) / 100));
    base.setAttribute("y2", String(Math.round(yOf(Math.max(lo, 0)) * 100) / 100));
    base.setAttribute("vector-effect", "non-scaling-stroke");
    svg.appendChild(base);

    // 连续正值的每一段画一条折线；value<=0 处断段（不连成假谷）
    var run = [];
    var flush = function () {
      if (run.length >= 2) {
        var line = svgEl("polyline", "pr-line");
        line.setAttribute("points", run.map(function (q) {
          return (Math.round(q[0] * 100) / 100) + "," + (Math.round(q[1] * 100) / 100);
        }).join(" "));
        line.setAttribute("vector-effect", "non-scaling-stroke");
        svg.appendChild(line);
      }
      run = [];
    };
    ys.forEach(function (v, i) {
      if (v > 0) run.push([xOf(i), yOf(v)]);
      else flush();
    });
    flush();

    // 峰值标注（点 + 下方一行小字）
    var pk = U.argmax(ys);
    if (ys[pk] > 0) {
      var dot = svgEl("circle", "pr-peak-dot");
      dot.setAttribute("cx", String(Math.round(xOf(pk) * 100) / 100));
      dot.setAttribute("cy", String(Math.round(yOf(ys[pk]) * 100) / 100));
      dot.setAttribute("r", "2.4");
      dot.setAttribute("vector-effect", "non-scaling-stroke");
      svg.appendChild(dot);
    }
    // 点标只在点不太多时才画（300 点的逐日曲线不画 300 个圆，折线本身已经把形状说清了）
    if (n <= capDots) {
      ys.forEach(function (v, i) {
        if (v <= 0) return;
        var c = svgEl("circle", "pr-dot");
        c.setAttribute("cx", String(Math.round(xOf(i) * 100) / 100));
        c.setAttribute("cy", String(Math.round(yOf(v) * 100) / 100));
        c.setAttribute("r", "1.6");
        c.setAttribute("vector-effect", "non-scaling-stroke");
        svg.appendChild(c);
      });
    }
    U.add(box, svg);

    // 横轴：首 / 峰 / 尾
    var axis = U.el("div", "pr-axis");
    U.add(axis,
      U.el("span", "pr-axis-l", U.s(pts[0].x)),
      U.el("span", "pr-axis-c", U.s(pts[pk].x)),
      U.el("span", "pr-axis-r", U.s(pts[n - 1].x)));
    U.add(box, axis);

    var pv = ys[pk];
    var pkText = U.s(pts[pk].display) || U.s(pts[pk].label) || U.s(pts[pk].name) ||
      (U.num(pv) + (unitOf(p, ctx) ? " " + unitOf(p, ctx) : ""));
    U.add(box, U.el("div", "pr-peak-note",
      "峰值 " + U.s(pts[pk].x) + "：" + pkText));
    // 点数超过上限时折线仍然全画（少画点会把曲线画歪），但逐点圆标记省略 —— 说出来，别装成画全了
    if (n > capDots) {
      U.add(box, U.el("div", "pr-more",
        "共 " + U.num(n) + " 个点，逐点标记已省略（折线本身未截断）"));
    }
    addNote(box, p.note);
    return { node: box, filled: true };
  }

  // ---------------------------------------------------------------- 5. stat

  function stat(data, ctx) {
    var p = payload(data);
    var display = U.s(p.display);
    if (!display) return EMPTY;

    var box = U.el("div", "pr-stat");
    var unit = unitOf(p, ctx);
    // 用户改过单位就换掉 display 末尾那个自带单位（同上，只认整段结尾匹配）。
    var want = U.s((ctx && ctx.spec && ctx.spec.unit) || "");
    if (want) display = unitSwap(display, U.s(p.unit), want);
    var v = U.el("div", "pr-stat-v");
    U.add(v, U.el("span", "pr-stat-n", display));
    if (unit && display.indexOf(unit) < 0) U.add(v, U.el("span", "pr-stat-u", unit));
    U.add(box, v);

    // detail：数组 = 一组小格子；对象/字符串 = 一行兜底（U.s 会取 text/name/label）
    if (Array.isArray(p.detail) && p.detail.length) {
      var grid = U.el("div", "pr-details");
      p.detail.forEach(function (d) {
        var cell = U.el("div", "pr-detail");
        U.add(cell,
          U.el("span", "pr-detail-k", U.s(d && d.label)),
          U.el("span", "pr-detail-v", U.s(d && d.display) || U.num(d && d.value)));
        U.add(grid, cell);
      });
      U.add(box, grid);
    } else if (p.detail !== undefined && p.detail !== null) {
      U.add(box, U.el("div", "pr-detail-line", U.s(p.detail)));
    }

    addNote(box, p.note);
    return { node: box, filled: true };
  }

  // ---------------------------------------------------------------- 6. record

  function record(data, ctx) {
    var p = payload(data);
    var display = U.s(p.display);
    if (!display) return EMPTY;

    var box = U.el("div", "pr-record");
    var top = U.el("div", "pr-rec-top");
    if (p.who) U.add(top, U.el("span", "pr-rec-who", p.who));
    if (p.time) U.add(top, U.el("span", "pr-rec-time", p.time));
    if (top.firstChild) U.add(box, top);

    U.add(box, U.el("div", "pr-rec-v", display));

    var text = U.s(p.text);
    if (text) {
      var t = U.el("div", "pr-rec-text", clip(text, TEXT_CLIP));
      if (text.length <= 300) t.title = text;   // 超长正文不塞 title，避免属性爆炸
      U.add(box, t);
    }
    addNote(box, p.note);
    return { node: box, filled: true };
  }

  // ---------------------------------------------------------------- 7. compare

  function compare(data, ctx) {
    var p = payload(data);
    var left = p.left, right = p.right;
    if (!left || !right) return EMPTY;
    var lv = numOf(left.value), rv = numOf(right.value);
    if (!U.s(left.display) && !U.s(right.display) && !lv && !rv) return EMPTY;

    var box = U.el("div", "pr-compare");
    var mx = Math.max(lv, rv, 0);
    if (mx <= 0) mx = 1;

    [left, right].forEach(function (side, i) {
      var row = U.el("div", "pr-cmp-row" + (i ? " pr-cmp-b" : " pr-cmp-a"));
      var v = numOf(side.value);
      var track = U.el("div", "pr-track");
      var bar = U.el("div", "pr-bar");
      bar.style.width = (v > 0 ? Math.max(2, Math.round((v / mx) * 100)) : 0) + "%";
      U.add(track, bar);
      U.add(row,
        U.el("span", "pr-cmp-k", U.s(side.label) || (i ? "右" : "左")),
        track,
        U.el("span", "pr-val", U.s(side.display) || U.num(v)));
      U.add(box, row);

      // cross.replyBond 这类对比两侧各自还带一份 rows：默认只摘前 3 行，不做成表格
      if (Array.isArray(side.rows) && side.rows.length) {
        var sub = U.el("div", "pr-cmp-rows");
        side.rows.slice(0, 3).forEach(function (q) {
          var a = U.s(q.fromName) || U.s(q.from) || "—";
          var b = U.s(q.toName) || U.s(q.to) || "—";
          U.add(sub, U.el("div", "pr-cmp-row-sub",
            a + " ↔ " + b + "　" + (U.s(q.display) || U.num(q.value))));
        });
        if (side.rows.length > 3) {
          U.add(sub, U.el("div", "pr-cmp-row-sub pr-more",
            "显示前 3 对，共 " + U.num(side.rows.length) + " 对"));
        }
        U.add(box, sub);
      }
    });

    if (p.delta) U.add(box, U.el("div", "pr-cmp-delta", U.s(p.delta)));

    // cmp.monthOverMonth 之类的 transitions：有就画一行小结（不画表格，默认设计只给一句话）
    if (Array.isArray(p.transitions) && p.transitions.length) {
      var tr = p.transitions;
      var last = tr[tr.length - 1] || {};
      U.add(box, U.el("div", "pr-cmp-trans",
        "共 " + U.num(tr.length) + " 次对比，最近一次 " +
        (U.s(last.fromName) || U.s(last.from)) + " → " + (U.s(last.toName) || U.s(last.to)) +
        "：" + (U.s(last.display) || U.num(last.value))));
    }
    addNote(box, p.note);
    return { node: box, filled: true };
  }

  // ---------------------------------------------------------------- 8. meta

  function meta(data, ctx) {
    var p = payload(data);
    var checks = Array.isArray(p.checks) ? p.checks : [];
    if (!checks.length) return EMPTY;
    var L = function (k, d) { return lim(ctx, k, d); };
    var cap = L("maxChecks", 8);
    if (!cap) return EMPTY;

    var box = U.el("div", "pr-meta");
    var list = U.el("div", "pr-checks");
    checks.slice(0, cap).forEach(function (c) {
      var bad = c && c.ok === false;
      var row = U.el("div", "pr-check" + (bad ? " pr-check-bad" : ""));
      U.add(row,
        U.el("span", "pr-check-ic", bad ? "✗" : "✓"),
        U.el("span", "pr-check-k", U.s(c && c.label)),
        U.el("span", "pr-val", U.s(c && c.display) || U.num(c && c.value)));
      U.add(list, row);
      if (bad && c.hint) U.add(list, U.el("div", "pr-check-hint", U.s(c.hint)));
    });
    U.add(box, list);
    addMore(box, Math.min(checks.length, cap), checks.length, "条");
    addNote(box, p.note);
    return { node: box, filled: true };
  }

  // ---------------------------------------------------------------- 9. graph

  // 力导向在纯 DOM 里做不出来（要布局迭代 + 命中测试），默认设计降级成
  // 邻接矩阵热力图：行 = 起点、列 = 终点、格子深浅 = 边权。取 top maxNodes 个节点。
  function graph(data, ctx) {
    var p = payload(data);
    var nodes = Array.isArray(p.nodes) ? p.nodes : [];
    if (!nodes.length) return EMPTY;
    var L = function (k, d) { return lim(ctx, k, d); };
    var cap = L("maxNodes", 12);
    if (!cap) return EMPTY;
    var edges = Array.isArray(p.edges) ? p.edges : [];

    var keyOf = function (o) { return U.s(o && (o.key || o.id || o.name || o.label)); };
    var labelOf = function (o) { return U.s(o && (o.name || o.label || o.key || o.id)) || keyOf(o) || "—"; };

    var top = nodes.slice().sort(function (a, b) {
      return numOf(b && b.value) - numOf(a && a.value);
    }).slice(0, cap);

    var idx = {}, names = [];
    top.forEach(function (o, i) { idx[keyOf(o)] = i; names.push(labelOf(o)); });
    var n = top.length;

    // 有向边：edgeMax[src][dst] = 最大边权（同向多条只留最大，避免叠色）
    var edgeMax = {}, mxEdge = 0, hasEdge = false;
    edges.forEach(function (e) {
      var si = idx[U.s(e && e.source)], ti = idx[U.s(e && e.target)];
      if (si === undefined || ti === undefined) return;
      var v = numOf(e.value);
      var k = si + ">" + ti;
      if (!(k in edgeMax) || v > edgeMax[k]) edgeMax[k] = v;
      if (v > mxEdge) mxEdge = v;
      if (v > 0) hasEdge = true;      // 边权全 0 等于没有连线，仍要给出「没有连线数据」的说明
    });
    if (mxEdge <= 0) mxEdge = 1;

    var accent = U.s((ctx && ctx.theme && ctx.theme.accent) || "#f2c94c");
    var box = U.el("div", "pr-graph");
    var grid = U.el("div", "pr-matrix");
    grid.style.gridTemplateColumns = "auto repeat(" + n + ", minmax(0,1fr))";

    // 表头（列 = 终点）
    U.add(grid, U.el("div", "pr-mx-h", ""));
    names.forEach(function (nm) {
      var h = U.el("div", "pr-mx-h", clip(nm, 2));
      h.title = nm;
      U.add(grid, h);
    });

    for (var i = 0; i < n; i++) {
      var lab = U.el("div", "pr-mx-lab", clip(names[i], 6));
      lab.title = names[i];
      U.add(grid, lab);
      for (var j = 0; j < n; j++) {
        var v2 = edgeMax[i + ">" + j];
        var cell = U.el("div", "pr-mx-cell");
        if (v2 !== undefined && v2 > 0) {
          var t = v2 / mxEdge;
          cell.style.background = U.alpha(accent, 0.12 + 0.88 * t);
          cell.title = names[i] + " → " + names[j] + "：" + U.num(v2);
        }
        U.add(grid, cell);
      }
    }
    U.add(box, grid);

    if (!hasEdge) U.add(box, U.el("div", "pr-graph-none", "这张图只给了节点，没有连线数据"));
    addMore(box, n, nodes.length, "个");
    addNote(box, p.note);
    return { node: box, filled: true };
  }

  // ---------------------------------------------------------------- 10. cloud

  function cloud(data, ctx) {
    var p = payload(data);
    var words = Array.isArray(p.words) ? p.words : [];
    if (!words.length) return EMPTY;
    var L = function (k, d) { return lim(ctx, k, d); };
    var cap = L("maxWords", 40);
    if (!cap) return EMPTY;

    var box = U.el("div", "pr-cloud");
    var wall = U.el("div", "pr-words");
    var mx = U.max(words.map(function (w) { return numOf(w.value); }));
    if (mx <= 0) mx = 1;

    words.slice(0, cap).forEach(function (w) {
      var v = numOf(w.value);
      var t = v / mx;
      // 三档字号：≥0.66 大 / ≥0.25 中 / 其余小
      var tier = t >= 0.66 ? 1 : (t >= 0.25 ? 2 : 3);
      var span = U.el("span", "pr-word pr-w" + tier,
        U.s(w.word) || U.s(w.label) || U.s(w.key));
      span.style.fontSize = (tier === 1 ? 1.9 : (tier === 2 ? 1.35 : 1.0)) + "rem";
      span.title = (U.s(w.display) || U.num(v));
      U.add(wall, span);
    });

    U.add(box, wall);
    addMore(box, Math.min(words.length, cap), words.length, "个");
    addNote(box, p.note);
    return { node: box, filled: true };
  }

  // ---------------------------------------------------------------- 11. person

  function person(data, ctx) {
    var p = payload(data);
    var rows = Array.isArray(p.rows) ? p.rows : [];
    if (!rows.length) return EMPTY;
    var L = function (k, d) { return lim(ctx, k, d); };
    var cap = L("maxPeople", 10);
    if (!cap) return EMPTY;

    var box = U.el("div", "pr-person");
    var av = avatarsOf(data, p, ctx);
    var url = avatarUrlOf(ctx);

    rows.slice(0, cap).forEach(function (r, i) {
      var card = U.el("div", "pr-person-row");
      var head = U.el("div", "pr-person-head");
      U.add(head, U.el("span", "pr-no", U.num(r.rank !== undefined ? r.rank : i + 1)));
      var file = U.avatarFile(av, r);
      if (file) {
        var img = U.el("img", "pr-av");
        img.loading = "lazy";
        img.alt = "";
        img.src = url(file);
        U.add(head, img);
      }
      U.add(head,
        U.el("span", "pr-name", nameOf(r)),
        U.el("span", "pr-val", valueText(r, p, ctx)));
      U.add(card, head);

      // 行上的额外事实：label（word.punctPersona 的类型名）、messageCount、activeDays
      var bits = [];
      if (U.s(r.label) && U.s(r.label) !== nameOf(r)) bits.push(U.s(r.label));
      if (r.messageCount !== undefined) bits.push(U.num(r.messageCount) + " 条消息");
      if (r.activeDays !== undefined) bits.push("活跃 " + U.num(r.activeDays) + " 天");
      if (bits.length) U.add(card, U.el("div", "pr-person-meta", bits.join(" · ")));

      // words / names：竖排字段卡下面的标签串（口头禅、改名史都用得上）
      var tags = Array.isArray(r.words) ? r.words : (Array.isArray(r.names) ? r.names : []);
      if (tags.length) {
        var line = U.el("div", "pr-tags");
        tags.slice(0, 8).forEach(function (w) {
          U.add(line, U.el("span", "pr-tag", U.s(w)));
        });
        if (tags.length > 8) U.add(line, U.el("span", "pr-tag pr-tag-more", "+" + (tags.length - 8)));
        U.add(card, line);
      }
      U.add(box, card);
    });

    addMore(box, Math.min(rows.length, cap), rows.length, "人");

    // play.mbti 会额外给「判不出来的人」和四轴阈值：这是结论的一部分，不能只画能判定的那批
    if (p.undetermined !== undefined) {
      var extra = "另有 " + U.num(p.undetermined) + " 人四轴证据不足、判不出类型";
      if (p.cutoffs && typeof p.cutoffs === "object") {
        var ks = Object.keys(p.cutoffs).map(function (k) {
          return k + " " + U.num(p.cutoffs[k]);
        });
        if (ks.length) extra += "（阈值 " + ks.join(" / ") + "）";
      }
      U.add(box, U.el("div", "pr-person-extra", extra));
    }
    addNote(box, p.note);
    return { node: box, filled: true };
  }

  // ---------------------------------------------------------------- 12. calendar

  function calendar(data, ctx) {
    var p = payload(data);
    var cells = Array.isArray(p.cells) ? p.cells : [];
    if (!cells.length) return EMPTY;
    var L = function (k, d) { return lim(ctx, k, d); };
    var cap = L("maxCells", 12);
    if (!cap) return EMPTY;

    // 按 x 分组（x 是「02 月」这类时间标签），组的顺序 = 首次出现顺序
    var groups = [], seen = {};
    cells.forEach(function (c) {
      var x = U.s(c && c.x) || "—";
      if (!seen[x]) { seen[x] = { x: x, cells: [] }; groups.push(seen[x]); }
      seen[x].cells.push(c);
    });

    var box = U.el("div", "pr-calendar");
    var grid = U.el("div", "pr-cal-grid");
    groups.slice(0, cap).forEach(function (g) {
      var col = U.el("div", "pr-cal-col");
      U.add(col, U.el("div", "pr-cal-x", g.x));
      g.cells.forEach(function (c) {
        var cell = U.el("div", "pr-cal-cell");
        U.add(cell,
          U.el("span", "pr-cal-name", U.s(c && c.label) || U.s(c && c.key)),
          U.el("span", "pr-val", U.s(c && c.display) || U.num(c && c.value)));
        U.add(col, cell);
      });
      U.add(grid, col);
    });
    U.add(box, grid);
    addMore(box, Math.min(groups.length, cap), groups.length, "组");
    addNote(box, p.note);
    return { node: box, filled: true };
  }

  window.QQ_BLOCKS_PRIM = {
    rank: rank,
    pairs: pairs,
    dist: dist,
    series: series,
    stat: stat,
    record: record,
    compare: compare,
    meta: meta,
    graph: graph,
    cloud: cloud,
    person: person,
    calendar: calendar
  };
})();
