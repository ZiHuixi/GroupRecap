/* 12 个原语的一版默认画法 —— 主题的**可选工具**，不是引擎的一部分。
 *
 * 契约见 docs/REPORT-TEMPLATE-EDITOR-STANDARD.md §6.4：原语库降级为可选工具，主题可以完全不用它，
 * 自己 createElement 画成任何样子。用它的唯一理由是「这项数据长什么样我懒得再想」。
 *
 * 签名：(payload, ctx) -> Element | null
 *   payload = 一个分析项的 payload（{prim, rows|pairs|bins|points|checks|words|nodes|cells, unit, note}）
 *             已经由后端按实例的 data（limit / drop / rename / caption）处理过
 *             —— 所以这里**不再截断**，画几条是数据层的事。
 *   ctx     = { avatarUrl, avatars, accent }   全部可选
 * 返回 null 表示这份数据画不出东西，主题据此跳过。
 *
 * 铁律：
 *   1. 绝不写 innerHTML —— 昵称、梗文本、群名都是用户原话，拼 HTML 就是 XSS
 *   2. 数值只走 U.num；display 是后端算好的最终文本，不重算
 *   3. CSS 类名一律 pr- 前缀，结构尽量扁平
 */
(function () {
  "use strict";

  var U = window.QQ_UTIL;
  var TEXT_CLIP = 90;      // record 的 text 是摘句，不是全文

  function payload(data) {
    if (data && data.payload && typeof data.payload === "object" && data.payload.prim) return data.payload;
    return data || {};
  }

  function unitOf(p) {
    return U.s(p && p.unit);
  }

  function valueText(row, p) {
    var d = U.s(row && row.display);
    if (!d) {
      var u = unitOf(p);
      d = U.num(row && row.value) + (u ? " " + u : "");
    }
    // 文件名是独立键（隐私裁剪按这个键名抹它），展示时再拼回去 ——
    // 与 web/src/components/RankList.vue 的 withFilename() 同一口径。
    var name = U.s(row && row.filename);
    return name ? d + " · " + name : d;
  }

  function nameOf(row) {
    return U.s(row && row.name) || U.s(row && row.label) || U.s(row && row.key) || "（无名）";
  }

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

  function addNote(box, text) {
    var t = U.s(text);
    if (t) U.add(box, U.el("div", "pr-note", t));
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

  function svgEl(tag, cls) {
    var n = document.createElementNS("http://www.w3.org/2000/svg", tag);
    if (cls) n.setAttribute("class", cls);
    return n;
  }

  function avatarUrlOf(ctx) {
    var f = ctx && ctx.avatarUrl;
    return typeof f === "function" ? f : function () { return ""; };
  }

  function avatarOf(ctx, row) {
    var url = avatarUrlOf(ctx);
    var key = U.s(row && (row.uin || row.sender_key || row.key));
    return key ? url(key) : "";
  }

  function head(row, ctx, withAvatar) {
    var box = U.el("div", "pr-head");
    if (withAvatar !== false) {
      var src = avatarOf(ctx, row);
      if (src) {
        var img = U.el("img", "pr-av");
        img.loading = "lazy";
        img.alt = "";
        //: 取不到图就退回首字。线上是 /api/avatar/<rid>/<uin>，报告被拷到别处、
        //: 或者这个群压根没导过头像包时，那个地址是 404 —— 不接这一手就是一片碎图。
        img.onerror = function () {
          var blank = U.el("span", "pr-av pr-av-blank", firstChar(nameOf(row)));
          if (img.parentNode) img.parentNode.replaceChild(blank, img);
        };
        img.src = src;
        U.add(box, img);
      } else {
        U.add(box, U.el("span", "pr-av pr-av-blank", firstChar(nameOf(row))));
      }
    }
    return box;
  }

  // ---------------------------------------------------------------- 1. rank

  function rank(data, ctx) {
    var p = payload(data);
    var rows = Array.isArray(p.rows) ? p.rows : [];
    if (!rows.length) return null;

    var box = U.el("div", "pr-rank");
    var list = U.el("div", "pr-rows");
    rows.forEach(function (r, i) {
      var row = U.el("div", "pr-row");
      U.add(row, U.el("span", "pr-no", U.num(r.rank !== undefined ? r.rank : i + 1)));
      U.add(row, head(r, ctx));
      U.add(row, U.el("span", "pr-name", nameOf(r)));
      U.add(row, U.el("span", "pr-val", valueText(r, p)));
      U.add(list, row);
    });
    U.add(box, list);

    // 部分 rank 还挂一条冠军详情：msg.longPost 的最长正文只在这个字段里
    var hl = p.record || p.best;
    if (hl && typeof hl === "object") {
      var hbox = U.el("div", "pr-rank-hl");
      var hmeta = [U.s(hl.chars) ? U.num(hl.chars) + " 字" : "",
        U.s(hl.count) ? U.num(hl.count) + " 个" : "", U.s(hl.time)].filter(Boolean).join(" · ");
      U.add(hbox, U.s(hl.who) ? U.el("span", "pr-rank-hl-who", hl.who) : null,
        hmeta ? U.el("span", "pr-rank-hl-meta", hmeta) : null);
      var htext = U.s(hl.text);
      if (htext) U.add(hbox, U.el("div", "pr-rec-text", clip(htext, TEXT_CLIP)));
      U.add(box, hbox);
    }

    addNote(box, p.note);
    return box;
  }

  // ---------------------------------------------------------------- 2. pairs

  function pairs(data, ctx) {
    var p = payload(data);
    var list0 = Array.isArray(p.pairs) ? p.pairs : [];
    if (!list0.length) return null;

    var box = U.el("div", "pr-pairs");
    var list = U.el("div", "pr-pairs-list");
    list0.forEach(function (r, i) {
      var card = U.el("div", "pr-pair");
      var a = U.s(r.a_name) || U.s(r.a) || U.s(r.fromName) || U.s(r.from) || "（空）";
      var b = U.s(r.b_name) || U.s(r.b) || U.s(r.toName) || U.s(r.to) || "（空）";
      U.add(card,
        U.el("span", "pr-pair-no", U.num(r.rank !== undefined ? r.rank : i + 1)),
        U.el("span", "pr-pair-a", a),
        U.el("span", "pr-pair-mid", "↔"),
        U.el("span", "pr-pair-b", b),
        U.el("span", "pr-val", valueText(r, p)));
      U.add(list, card);
    });

    U.add(box, list);
    addNote(box, p.note);
    return box;
  }

  // ---------------------------------------------------------------- 3. dist

  function dist(data, ctx) {
    var p = payload(data);
    var bins = Array.isArray(p.bins) ? p.bins : [];
    if (!bins.length) return null;

    var box = U.el("div", "pr-dist");
    var mx = U.max(bins.map(function (b) { return numOf(b.value); }));
    if (mx <= 0) mx = 1;
    var list = U.el("div", "pr-bars");

    bins.forEach(function (b) {
      var v = numOf(b.value);
      var row = U.el("div", "pr-row pr-bar-row");
      var track = U.el("div", "pr-track");
      var bar = U.el("div", "pr-bar");
      bar.style.width = (v > 0 ? Math.max(2, Math.round((v / mx) * 100)) : 0) + "%";
      U.add(track, bar);
      U.add(row,
        U.el("span", "pr-bin", U.s(b.x) || U.s(b.label) || U.s(b.key) || "—"),
        track,
        U.el("span", "pr-val", valueText(b, p)));
      U.add(list, row);
    });
    U.add(box, list);

    if (typeof p.slope === "number") {
      var fit = "幂律拟合：斜率 " + U.num(p.slope);
      if (typeof p.intercept === "number") fit += " · 截距 " + U.num(p.intercept);
      U.add(box, U.el("div", "pr-dist-fit", fit));
    }
    addNote(box, p.note);
    return box;
  }

  // ---------------------------------------------------------------- 4. series

  function series(data, ctx) {
    var p = payload(data);
    var pts = Array.isArray(p.points) ? p.points : [];
    if (!pts.length) return null;

    var ys = pts.map(function (o) { return numOf(o.value !== undefined ? o.value : o.y); });
    var hi = U.max(ys);
    var lo = minOf(ys);
    if (lo > 0) lo = 0;
    if (hi === lo) hi = lo + 1;
    var n = pts.length;
    var xOf = function (i) { return n === 1 ? 50 : (i / (n - 1)) * 100; };
    var yOf = function (v) { return 100 - ((v - lo) / (hi - lo)) * 100; };

    var box = U.el("div", "pr-series");
    var svg = svgEl("svg", "pr-svg");
    svg.setAttribute("viewBox", "0 0 100 100");
    svg.setAttribute("preserveAspectRatio", "none");
    svg.setAttribute("aria-hidden", "true");

    var base = svgEl("line", "pr-base");
    base.setAttribute("x1", "0");
    base.setAttribute("x2", "100");
    base.setAttribute("y1", String(Math.round(yOf(Math.max(lo, 0)) * 100) / 100));
    base.setAttribute("y2", String(Math.round(yOf(Math.max(lo, 0)) * 100) / 100));
    base.setAttribute("vector-effect", "non-scaling-stroke");
    svg.appendChild(base);

    // 0 值必须断段，连起来会画出「假谷」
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

    var pk = U.argmax(ys);
    if (ys[pk] > 0) {
      var dot = svgEl("circle", "pr-peak-dot");
      dot.setAttribute("cx", String(Math.round(xOf(pk) * 100) / 100));
      dot.setAttribute("cy", String(Math.round(yOf(ys[pk]) * 100) / 100));
      dot.setAttribute("r", "2.4");
      dot.setAttribute("vector-effect", "non-scaling-stroke");
      svg.appendChild(dot);
    }
    U.add(box, svg);

    var axis = U.el("div", "pr-axis");
    U.add(axis,
      U.el("span", "pr-axis-l", U.s(pts[0].x)),
      U.el("span", "pr-axis-c", U.s(pts[pk].x)),
      U.el("span", "pr-axis-r", U.s(pts[n - 1].x)));
    U.add(box, axis);

    var pv = ys[pk];
    var pkText = U.s(pts[pk].display) || U.s(pts[pk].label) || U.s(pts[pk].name) ||
      (U.num(pv) + (unitOf(p) ? " " + unitOf(p) : ""));
    U.add(box, U.el("div", "pr-peak-note", "峰值 " + U.s(pts[pk].x) + "：" + pkText));
    addNote(box, p.note);
    return box;
  }

  // ---------------------------------------------------------------- 5. stat

  function stat(data, ctx) {
    var p = payload(data);
    var display = U.s(p.display);
    if (!display) return null;

    var box = U.el("div", "pr-stat");
    var unit = unitOf(p);
    var v = U.el("div", "pr-stat-v");
    U.add(v, U.el("span", "pr-stat-n", display));
    if (unit && display.indexOf(unit) < 0) U.add(v, U.el("span", "pr-stat-u", unit));
    U.add(box, v);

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
    return box;
  }

  // ---------------------------------------------------------------- 6. record

  function record(data, ctx) {
    var p = payload(data);
    var display = U.s(p.display);
    if (!display) return null;

    var box = U.el("div", "pr-record");
    var top = U.el("div", "pr-rec-top");
    if (p.who) U.add(top, U.el("span", "pr-rec-who", p.who));
    if (p.time) U.add(top, U.el("span", "pr-rec-time", p.time));
    if (top.firstChild) U.add(box, top);

    U.add(box, U.el("div", "pr-rec-v", display));

    // 文件名是独立键（隐私裁剪按这个键名抹它），与 display 分两行画：
    // display 是「1560.6 MB」这种量，文件名可能很长，混在一起会把量挤没。
    var file = U.s(p.filename);
    if (file) U.add(box, U.el("div", "pr-rec-file", file));

    var text = U.s(p.text);
    if (text) {
      var t = U.el("div", "pr-rec-text", clip(text, TEXT_CLIP));
      if (text.length <= 300) t.title = text;
      U.add(box, t);
    }
    addNote(box, p.note);
    return box;
  }

  // ---------------------------------------------------------------- 7. compare

  function compare(data, ctx) {
    var p = payload(data);
    var left = p.left, right = p.right;
    if (!left || !right) return null;
    var lv = numOf(left.value), rv = numOf(right.value);
    if (!U.s(left.display) && !U.s(right.display) && !lv && !rv) return null;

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

      if (Array.isArray(side.rows) && side.rows.length) {
        var sub = U.el("div", "pr-cmp-rows");
        side.rows.slice(0, 3).forEach(function (q) {
          var a = U.s(q.fromName) || U.s(q.from) || "—";
          var b = U.s(q.toName) || U.s(q.to) || "—";
          U.add(sub, U.el("div", "pr-cmp-row-sub",
            a + " ↔ " + b + "　" + (U.s(q.display) || U.num(q.value))));
        });
        U.add(box, sub);
      }
    });

    if (p.delta) U.add(box, U.el("div", "pr-cmp-delta", U.s(p.delta)));
    addNote(box, p.note);
    return box;
  }

  // ---------------------------------------------------------------- 8. meta

  function meta(data, ctx) {
    var p = payload(data);
    var checks = Array.isArray(p.checks) ? p.checks : [];
    if (!checks.length) return null;

    var box = U.el("div", "pr-meta");
    var list = U.el("div", "pr-checks");
    checks.forEach(function (c) {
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
    addNote(box, p.note);
    return box;
  }

  // ---------------------------------------------------------------- 9. graph

  function graph(data, ctx) {
    var p = payload(data);
    var nodes = Array.isArray(p.nodes) ? p.nodes : [];
    if (!nodes.length) return null;
    var edges = Array.isArray(p.edges) ? p.edges : [];

    var keyOf = function (o) { return U.s(o && (o.key || o.id || o.name || o.label)); };
    var labelOf = function (o) { return U.s(o && (o.name || o.label || o.key || o.id)) || keyOf(o) || "—"; };

    var top = nodes.slice().sort(function (a, b) {
      return numOf(b && b.value) - numOf(a && a.value);
    });

    var idx = {}, names = [];
    top.forEach(function (o, i) { idx[keyOf(o)] = i; names.push(labelOf(o)); });
    var n = top.length;

    var edgeMax = {}, mxEdge = 0, hasEdge = false;
    edges.forEach(function (e) {
      var si = idx[U.s(e && e.source)], ti = idx[U.s(e && e.target)];
      if (si === undefined || ti === undefined) return;
      var v = numOf(e.value);
      var k = si + ">" + ti;
      if (!(k in edgeMax) || v > edgeMax[k]) edgeMax[k] = v;
      if (v > mxEdge) mxEdge = v;
      if (v > 0) hasEdge = true;
    });
    if (mxEdge <= 0) mxEdge = 1;

    var accent = U.s((ctx && ctx.accent) || "#f2c94c");
    var box = U.el("div", "pr-graph");
    var grid = U.el("div", "pr-matrix");
    grid.style.gridTemplateColumns = "auto repeat(" + n + ", minmax(0,1fr))";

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
    addNote(box, p.note);
    return box;
  }

  // ---------------------------------------------------------------- 10. cloud

  function cloud(data, ctx) {
    var p = payload(data);
    var words = Array.isArray(p.words) ? p.words : [];
    if (!words.length) return null;

    var box = U.el("div", "pr-cloud");
    var wall = U.el("div", "pr-words");
    var mx = U.max(words.map(function (w) { return numOf(w.value); }));
    if (mx <= 0) mx = 1;

    words.forEach(function (w) {
      var v = numOf(w.value);
      var t = v / mx;
      var tier = t >= 0.66 ? 1 : (t >= 0.25 ? 2 : 3);
      var span = U.el("span", "pr-word pr-w" + tier,
        U.s(w.word) || U.s(w.label) || U.s(w.key));
      span.style.fontSize = (tier === 1 ? 1.9 : (tier === 2 ? 1.35 : 1.0)) + "rem";
      span.title = (U.s(w.display) || U.num(v));
      U.add(wall, span);
    });

    U.add(box, wall);
    addNote(box, p.note);
    return box;
  }

  // ---------------------------------------------------------------- 11. person

  function person(data, ctx) {
    var p = payload(data);
    var rows = Array.isArray(p.rows) ? p.rows : [];
    if (!rows.length) return null;

    var box = U.el("div", "pr-person");
    rows.forEach(function (r, i) {
      var card = U.el("div", "pr-person-row");
      var line = head(r, ctx);
      U.add(line,
        U.el("span", "pr-no", U.num(r.rank !== undefined ? r.rank : i + 1)),
        U.el("span", "pr-name", nameOf(r)),
        U.el("span", "pr-val", valueText(r, p)));
      U.add(card, line);

      var bits = [];
      if (U.s(r.label) && U.s(r.label) !== nameOf(r)) bits.push(U.s(r.label));
      if (r.messageCount !== undefined) bits.push(U.num(r.messageCount) + " 条消息");
      if (r.activeDays !== undefined) bits.push("活跃 " + U.num(r.activeDays) + " 天");
      if (bits.length) U.add(card, U.el("div", "pr-person-meta", bits.join(" · ")));

      var tags = Array.isArray(r.words) ? r.words : (Array.isArray(r.names) ? r.names : []);
      if (tags.length) {
        var line2 = U.el("div", "pr-tags");
        tags.slice(0, 8).forEach(function (w) { U.add(line2, U.el("span", "pr-tag", U.s(w))); });
        U.add(card, line2);
      }
      U.add(box, card);
    });

    if (p.undetermined !== undefined) {
      U.add(box, U.el("div", "pr-person-extra",
        "另有 " + U.num(p.undetermined) + " 人四轴证据不足、判不出类型"));
    }
    addNote(box, p.note);
    return box;
  }

  // ---------------------------------------------------------------- 12. calendar

  function calendar(data, ctx) {
    var p = payload(data);
    var cells = Array.isArray(p.cells) ? p.cells : [];
    if (!cells.length) return null;

    var groups = [], seen = {};
    cells.forEach(function (c) {
      var x = U.s(c && c.x) || "—";
      if (!seen[x]) { seen[x] = { x: x, cells: [] }; groups.push(seen[x]); }
      seen[x].cells.push(c);
    });

    var box = U.el("div", "pr-calendar");
    var grid = U.el("div", "pr-cal-grid");
    groups.forEach(function (g) {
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
    addNote(box, p.note);
    return box;
  }

  window.QQ_PRIM = {
    rank: rank, pairs: pairs, dist: dist, series: series, stat: stat, record: record,
    compare: compare, meta: meta, graph: graph, cloud: cloud, person: person, calendar: calendar,
    // 主题自绘时也能复用的小件
    payload: payload, nameOf: nameOf, firstChar: firstChar, clip: clip, numOf: numOf,
    valueText: valueText, addNote: addNote
  };
})();