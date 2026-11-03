/* 模板引擎：把（候选包 + 取舍 plan + 模板 manifest）变成一份可翻页的 H5 报告。
 *
 * 三份输入（TEMPLATE-STANDARD §10）：
 *   window.__REPORT_DATA__     候选包（candidates.json）
 *   window.__REPORT_PLAN__     plan（可缺省 = 全选默认）
 *   window.__REPORT_TEMPLATE__ manifest（由 index.html 的 <script> 注入或 fetch）
 *
 * 分工（§12）：后端算数 / 目录决定有哪些数据 / plan 决定取舍 / 模板决定排序大小颜色动效。
 * 引擎不发明数据，也不发明哪个块影响什么 —— 一切以 catalog + manifest 为准。
 */
(function () {
  "use strict";

  var U = window.QQ_UTIL;
  var CAT = window.QQ_CATALOG;
  var MAN = window.QQ_MANIFEST;
  var CORE = window.QQ_BLOCKS_CORE;
  var EMOJI = window.QQ_BLOCKS_EMOJI;
  // 12 原语的默认设计（TEMPLATE-STANDARD §9.5）。目录块（catalog 的 60 个）走 CORE / EMOJI，
  // 分析项（report.blocks 的 133 项）一律走 PRIM —— 模板只认原语，不认具体 id。
  var PRIM = window.QQ_BLOCKS_PRIM;

  function rendererFor(kind) {
    if (CORE && CORE[kind]) return CORE[kind];
    if (EMOJI && EMOJI[kind]) return EMOJI[kind];
    if (PRIM && PRIM[kind]) return PRIM[kind];
    return null;
  }

  // 一个 blockId 在屏的 layout 里出现时，它到底是「目录块」还是「分析项」，
  // 只能靠数据本身回答：目录块恒在，分析项得看 report.blocks.items 里还有没有它
  // （取舍页关掉的项、以及后端 apply_plan 已经摘掉的项，在这里都查不到）。
  // 排版阶段就用它过滤屏内块，这样「整屏的块全被关掉」的屏会在排屏序时直接消失，
  // 屏号不会跳号 —— 只靠 buildScene 事后返回 null 会留下一串空号。
  function blockAvailable(data, id) {
    if (CAT && CAT.byId && CAT.byId[id]) return true;
    var items = (data && data.blocks && data.blocks.items) || null;
    return !!(items && items[id]);
  }

  // 一个 blockId 可能是目录块（catalog），也可能是分析项（report.blocks.items）。
  // 分析项没有目录条目，所以现场造一个：kind = 它自己声明的原语，渲染器据此分派。
  function resolveBlock(data, id) {
    if (CAT && CAT.byId && CAT.byId[id]) return CAT.byId[id];
    var items = (data && data.blocks && data.blocks.items) || null;
    var item = items ? items[id] : null;
    if (!item) return null;
    return {
      id: item.id || id,
      name: U.s(item.name) || id,
      domain: "insight",
      kind: U.s(item.prim),
      levels: ["board"],
      insight: item
    };
  }

  // ------------------------------------------------------- plan 本地镜像
  // 必须与 app/render/plans.py 的 apply_plan 逐格一致，否则预览与导出会对不上。
  // 铁律：value 永远不被 plan 碰到；只改 name / display / title / unit / 顺序 / 显隐。

  function rowKey(row) {
    var k = U.s(row && row.sender_key);
    if (k) return k;
    var u = U.s(row && row.uin);
    if (u) return u;
    return U.s(row && row.name);
  }

  function orderKeys(keys, boards) {
    var order = {};
    var has = false;
    (boards || []).forEach(function (b) {
      var raw = b && b.order;
      if (typeof raw === "number" && isFinite(raw) && typeof raw !== "boolean") {
        order[b.key] = raw;
        has = true;
      }
    });
    if (!has) return keys.slice();
    var head = keys.filter(function (k) { return order[k] !== undefined; });
    head.sort(function (a, b) {
      if (order[a] !== order[b]) return order[a] - order[b];
      return keys.indexOf(a) - keys.indexOf(b);
    });
    return head.concat(keys.filter(function (k) { return order[k] === undefined; }));
  }

  // plan.blocks → {key: on}。只认显式写了的项：没写 = 交给数据本身（后端已按规格默认值裁过）。
  function planBlocks(plan) {
    var out = {};
    (plan && Array.isArray(plan.blocks) ? plan.blocks : []).forEach(function (b) {
      if (b && typeof b.key === "string" && b.key) out[b.key] = b.on !== false;
    });
    return out;
  }

  function applyPlan(data, plan) {
    var out = applyBoards(data, plan);
    return applyBlocks(out, plan);
  }

  // 项级：把用户关掉的分析项从 items 与 order 一起摘掉（不新增顶层键，不碰别的段）。
  // 幂等 —— 后端 apply_plan 已经裁过一遍时，这里找不到可摘的项，直接返回入参本身。
  function applyBlocks(data, plan) {
    var spec = planBlocks(plan);
    var block = data && data.blocks;
    if (!block || typeof block !== "object") return data;
    var items = block.items;
    if (!items || typeof items !== "object") return data;
    var order = Array.isArray(block.order) ? block.order : Object.keys(items);
    var kept = {};
    var keptOrder = [];
    order.forEach(function (key) {
      if (spec[key] === false) return;
      if (items[key] === undefined) return;
      kept[key] = items[key];
      keptOrder.push(key);
    });
    if (keptOrder.length === order.filter(function (k) { return items[k] !== undefined; }).length) return data;
    var copy = {};
    Object.keys(data).forEach(function (k) { copy[k] = data[k]; });
    var next = {};
    Object.keys(block).forEach(function (k) { next[k] = block[k]; });
    next.items = kept;
    next.order = keptOrder;
    copy.blocks = next;
    return copy;
  }

  function applyBoards(data, plan) {
    if (!plan || !Array.isArray(plan.boards) || !plan.boards.length) return data;
    var out = {};
    Object.keys(data).forEach(function (k) { out[k] = data[k]; });
    var boards = data.leaderboards || {};
    var specs = {};
    plan.boards.forEach(function (b) { if (b && b.key) specs[b.key] = b; });

    var kept = {};
    Object.keys(boards).forEach(function (key) {
      var spec = specs[key];
      if (spec && spec.on === false) return;      // 关掉的榜整个剔除
      var board = boards[key];
      var copy = {};
      Object.keys(board).forEach(function (k) { copy[k] = board[k]; });
      if (spec) copy = applyBoard(copy, spec);
      kept[key] = copy;
    });

    var ordered = {};
    orderKeys(Object.keys(kept), plan.boards).forEach(function (k) { ordered[k] = kept[k]; });
    out.leaderboards = ordered;
    return out;
  }

  function applyBoard(board, spec) {
    var out = {};
    Object.keys(board).forEach(function (k) { out[k] = board[k]; });
    if (typeof spec.title === "string" && spec.title) {
      out.title = spec.title.slice(0, MAN.MAX_TITLE);
      out.customTitle = true;
    }
    if (typeof spec.unit === "string" && spec.unit) out.unit = spec.unit.slice(0, 12);

    var isEntries = Array.isArray(board.entries);
    var rows = isEntries ? board.entries.slice() : (Array.isArray(board.items) ? board.items.slice() : []);
    if (!rows.length) return out;

    var drop = {};
    (Array.isArray(spec.drop) ? spec.drop : []).forEach(function (k) { drop[U.s(k)] = true; });
    var pin = Array.isArray(spec.pin) ? spec.pin : [];
    var cells = {};
    (Array.isArray(spec.cells) ? spec.cells : []).forEach(function (c) {
      if (!c || !c.key) return;
      var clean = {};
      if (typeof c.name === "string") clean.name = c.name.slice(0, MAN.MAX_CELL);
      if (typeof c.display === "string") clean.display = c.display.slice(0, MAN.MAX_CELL);
      if (Object.keys(clean).length) cells[U.s(c.key)] = clean;
    });

    var kept = rows.filter(function (r) { return !drop[rowKey(r)]; });
    // pin：置顶。pin 里越靠前的越靠上，其余保持原序。
    if (pin.length) {
      var weight = {};
      pin.forEach(function (k, i) { weight[U.s(k)] = i; });
      var head = [], rest = [];
      kept.forEach(function (r, i) {
        var k = rowKey(r);
        if (weight[k] !== undefined) head.push({ r: r, w: weight[k], i: i });
        else rest.push(r);
      });
      head.sort(function (a, b) { return a.w - b.w || a.i - b.i; });
      kept = head.map(function (x) { return x.r; }).concat(rest);
    }

    kept = kept.map(function (r, i) {
      var k = rowKey(r);
      var copy = {};
      Object.keys(r).forEach(function (f) { copy[f] = r[f]; });
      if (cells[k]) {
        if (cells[k].name !== undefined) copy.name = cells[k].name;
        if (cells[k].display !== undefined) copy.display = cells[k].display;
      }
      copy.rank = i + 1;
      return copy;
    });

    if (isEntries) out.entries = kept;
    else out.items = kept;
    return out;
  }

  // ------------------------------------------------------- 渲染

  // 头像地址解析。三种取值形状对应三条来源，不靠全局开关猜：
  //   data:...         → 已经是内嵌图片（用户选了「头像包」档，导出时内联好了）
  //   纯数字（uin）     → 头像走腾讯接口。开发态走后端同源代理（那边没 CORS，浏览器
  //                     直连取不到）；单文件 HTML 直接取腾讯 —— img 不受 CORS 限制，
  //                     而且那份文件通常被放到用户自己的服务器上，没有我们的后端。
  //   a0001.webp 之类  → 候选包里的头像文件，只有本机后端有；单文件版返回空串，
  //                     模板会退成昵称首字占位（这也是「断网也能看」的兜底）。
  var UIN_RE = /^[0-9]{5,12}$/;

  function avatarUrlFn(rid) {
    var standalone = !!window.__REPORT_STANDALONE__;
    return function (file) {
      if (!file) return "";
      var name = U.s(file);
      if (name.slice(0, 5) === "data:") return name;
      if (UIN_RE.test(name)) return "https://q1.qlogo.cn/g?b=qq&nk=" + name + "&s=140";
      if (standalone) return "";
      return "/api/avatar/" + encodeURIComponent(rid || "") + "/" + encodeURIComponent(name);
    };
  }

  // 小屏（矮于 700px）自动收紧模板自定的行数上限，保证一屏一屏地翻。
  //
  // 模板的 limits 用的是 §9 的 6 个键（maxRowsPerBoard / maxItems / …），原语渲染器读的是
  // §9.5 的 9 个键（maxRank / maxPairs / maxBins / …）。两张表不同名，这里做一次映射 ——
  // 模板作者只需要写他认识的键，原语照样能跟着屏幕收缩。
  var LIMIT_ALIAS = {
    maxRank: "maxItems", maxPairs: "maxItems", maxNodes: "maxItems",
    maxWords: "maxItems", maxChecks: "maxItems", maxBins: "maxRowsPerBoard"
  };

  function fitLimits(limits) {
    var src = limits || {};
    var vh = (window.innerHeight || 800);
    var f = vh < 640 ? 0.5 : (vh < 700 ? 0.62 : 1);
    var out = {};
    Object.keys(src).forEach(function (k) {
      var v = src[k];
      if (typeof v !== "number" || v < 0) return;
      out[k] = v === 0 ? 0 : Math.max(1, Math.floor(v * f));
    });
    Object.keys(LIMIT_ALIAS).forEach(function (k) {
      if (out[k] !== undefined) return;
      var src2 = LIMIT_ALIAS[k];
      if (out[src2] === undefined) return;
      out[k] = out[src2];
    });
    return out;
  }

  function buildScene(scene, data, manifest, theme, avatarUrl) {
    var sec = U.el("section", "scene");
    sec.id = "sc-" + scene.id;
    sec.setAttribute("data-scene", scene.id);
    sec.setAttribute("data-accent", scene.accent || "yolk");

    // 背景巨型字形
    var bg = U.el("div", "sc-glyph");
    bg.setAttribute("aria-hidden", "true");
    bg.appendChild(document.createTextNode(scene.glyph || ""));
    sec.appendChild(bg);

    var wrap = U.el("div", "wrap");
    var eyebrow = U.el("div", "eyebrow");
    U.add(eyebrow, U.el("span", "no", scene.no), U.el("span", "eb-t", scene.label));
    wrap.appendChild(eyebrow);

    var title = U.el("h2", "sc-title", scene.title);
    wrap.appendChild(title);
    if (scene.lede) wrap.appendChild(U.el("p", "lede", scene.lede));

    var body = U.el("div", "sc-body");
    var cols = scene.columns || 1;
    if (cols > 1) body.setAttribute("data-cols", String(cols));
    var filledCount = 0;
    var missing = [];
    (scene.blocks || []).forEach(function (blockId, i) {
      var block = resolveBlock(data, blockId);
      if (!block) { missing.push(blockId); return; }
      var render = rendererFor(block.kind);
      if (!render) { missing.push(blockId); return; }
      var spec = (scene.specs || {})[blockId] || null;
      // 目录块吃整份报告数据（blocks-core 自己知道去 leaderboards / topWords 取）；
      // 分析项吃它自己那一条（primitives 的 payload() 会再解一层 payload）。
      var input = block.insight ? block.insight : data;
      var res = render(input, {
        block: block, spec: spec, theme: theme,
        avatarUrl: avatarUrl, sceneId: scene.id,
        manifest: manifest, avatars: (data && data.avatars) || {},
        limits: fitLimits(scene.limits)
      });
      if (!res || !res.node || res.filled === false) return;
      var holder = U.el("div", "blk");
      holder.setAttribute("data-block", blockId);
      holder.style.setProperty("--i", String(i));
      holder.appendChild(res.node);
      body.appendChild(holder);
      filledCount++;
    });

    if (!filledCount) return null;
    wrap.appendChild(body);
    if (scene.foot) wrap.appendChild(U.el("div", "sc-foot", scene.foot));
    sec.appendChild(wrap);
    return sec;
  }

  function render(data, manifest, plan) {
    var deck = document.getElementById("deck");
    U.clear(deck);
    var theme = manifest.theme || {};
    var rid = U.s((data.meta || {}).report_id) || "";
    var avatarUrl = avatarUrlFn(rid);

    // onSet 让「被关掉的分析项」在排屏序阶段就退出，而不是等 buildScene 画不出来再跳过。
    // 判据与 resolveBlock 同一套（见 blockAvailable），所以预览与导出不会各说各话。
    var scenes = MAN.planScenes(manifest, plan, {
      data: data,
      catalog: CAT,
      onSet: function (id) { return blockAvailable(data, id); }
    });
    var built = [];
    scenes.forEach(function (scene) {
      var node = buildScene(scene, data, manifest, theme, avatarUrl);
      if (node) { deck.appendChild(node); built.push(scene); }
    });

    // 兜底：一屏都没画出来（数据全空）也要有话说，不许白屏
    if (!built.length) {
      var fallback = U.el("section", "scene");
      var fw = U.el("div", "wrap");
      U.add(fw, U.el("h2", "sc-title", "这份报告没有可呈现的数据"),
        U.el("p", "lede", "取舍页把全部内容都关掉了，或者候选包里没有数据。"));
      fallback.appendChild(fw);
      deck.appendChild(fallback);
    }

    buildRail(built);
    applyTheme(theme);
    return built;
  }

  function buildRail(scenes) {
    var rail = document.getElementById("rail");
    if (!rail) return;
    U.clear(rail);
    scenes.forEach(function (s, i) {
      var b = U.el("button", "rail-dot");
      b.setAttribute("type", "button");
      b.setAttribute("aria-label", s.label + "：" + s.title);
      b.title = s.label + " · " + s.title;
      b.addEventListener("click", function () { goTo(i); });
      rail.appendChild(b);
    });
  }

  function applyTheme(theme) {
    var root = document.documentElement;
    var map = {
      accent: "--acc", accent2: "--acc2", paper: "--paper",
      ink: "--ink", motion: "--motion"
    };
    Object.keys(map).forEach(function (k) {
      if (theme[k] !== undefined) root.style.setProperty(map[k], String(theme[k]));
    });
    if (theme.paper) {
      ["--dim", "--faint", "--ghost", "--line"].forEach(function (v, i) {
        var pct = [62, 44, 20, 16][i];
        root.style.setProperty(v, "color-mix(in srgb, " + theme.paper + " " + pct + "%, transparent)");
      });
    }
    var accents = theme.accents || {};
    Object.keys(accents).forEach(function (name) {
      var pair = accents[name] || [];
      // 每屏的 data-accent 在 style.css 里用 var(--acc) 取色；这里把映射表写成 CSS 变量族
      root.style.setProperty("--acc-" + name, U.s(pair[0]));
      root.style.setProperty("--acc2-" + name, U.s(pair[1]));
    });
  }

  var scenesCache = [];
  var activeIndex = 0;

  function goTo(i) {
    var all = document.querySelectorAll(".scene");
    if (!all.length) return;
    var idx = Math.max(0, Math.min(all.length - 1, i));
    all[idx].scrollIntoView({ behavior: "smooth", block: "start" });
    markActive(idx);
  }

  function markActive(idx) {
    activeIndex = idx;
    var dots = document.querySelectorAll(".rail-dot");
    dots.forEach(function (d, i) {
      if (i === idx) d.classList.add("on");
      else d.classList.remove("on");
    });
  }

  function onScroll() {
    var all = document.querySelectorAll(".scene");
    if (!all.length) return;
    var y = window.scrollY + window.innerHeight * 0.35;
    var idx = 0;
    all.forEach(function (s, i) { if (s.offsetTop <= y) idx = i; });
    markActive(idx);
  }

  function boot() {
    var data = window.__REPORT_DATA__;
    var manifest = window.__REPORT_TEMPLATE__;
    var plan = window.__REPORT_PLAN__ || null;
    // 记下「模板作者写的那份 manifest」：reboot 切换预设时以它为底，
    // 而不是以上一次切换的结果为底（否则来回点两次会把权重叠着改）。
    if (manifest && !window.__REPORT_MANIFEST_ORIGINAL__) {
      window.__REPORT_MANIFEST_ORIGINAL__ = manifest;
    }

    if (!manifest) {
      document.body.appendChild(U.el("div", "boot-error", "缺少 manifest：模板没有注入 __REPORT_TEMPLATE__。"));
      return;
    }
    var check = MAN.validate(manifest, manifest.id || "");
    if (!check.ok) {
      var box = U.el("div", "boot-error");
      U.add(box, U.el("div", "be-t", "模板 manifest 校验未通过"));
      check.errors.slice(0, 8).forEach(function (e) { U.add(box, U.el("div", "be-row", e)); });
      document.body.appendChild(box);
      return;
    }
    if (!data) {
      document.body.appendChild(U.el("div", "boot-error", "缺少数据：没有找到 __REPORT_DATA__。"));
      return;
    }

    var avail = MAN.availability(manifest, data);
    if (avail.blocked) {
      var bb = U.el("div", "boot-error");
      U.add(bb, U.el("div", "be-t", "这份数据缺了模板声明的必需内容"));
      avail.missing.forEach(function (id) {
        var blk = CAT.byId[id];
        U.add(bb, U.el("div", "be-row", (blk ? blk.name : id) + "（" + id + "）"));
      });
      document.body.appendChild(bb);
      return;
    }

    var prepared = applyPlan(data, plan);
    var built = render(prepared, manifest, plan);
    scenesCache = built;
    window.addEventListener("scroll", onScroll, { passive: true });
    onScroll();
    window.__TEMPLATE_READY__ = true;
    window.__TEMPLATE_SCENES__ = built.map(function (s) { return s.id; });

    document.addEventListener("keydown", function (e) {
      if (e.key === "ArrowDown" || e.key === "PageDown" || e.key === " ") { e.preventDefault(); goTo(activeIndex + 1); }
      if (e.key === "ArrowUp" || e.key === "PageUp") { e.preventDefault(); goTo(activeIndex - 1); }
      if (e.key === "Home") goTo(0);
      if (e.key === "End") goTo(document.querySelectorAll(".scene").length - 1);
    });
  }

  // 主题预设切换用：换一份 manifest 重新渲染，不重新拉数据
  function reboot(manifest) {
    var data = window.__REPORT_DATA__;
    var plan = window.__REPORT_PLAN__ || null;
    if (!data || !manifest) return [];
    // 网页版下 manifest 是 XHR 拿的，fetch 只允许 GET —— 页面打开着的时候文件被
    // 重写一次，浏览器就会把它当成「拿不到了」。所以模板可以先把一份原始 manifest
    // 存到 __REPORT_MANIFEST_ORIGINAL__，reboot 一律从它出发，不依赖那次 fetch。
    var base = window.__REPORT_MANIFEST_ORIGINAL__ || manifest;
    window.__REPORT_TEMPLATE__ = manifest;
    var prepared = applyPlan(data, plan);
    var built = render(prepared, base, plan);
    scenesCache = built;
    window.__TEMPLATE_SCENES__ = built.map(function (s) { return s.id; });
    goTo(0);
    return built;
  }

  window.QQ_ENGINE = {
    boot: boot, reboot: reboot, applyPlan: applyPlan, goTo: goTo,
    get scenes() { return scenesCache; }
  };

  // 模板自己的 app.js 可能要先把 manifest.json fetch 回来再启动，
  // 所以允许它设 __REPORT_BOOT_MANUAL__ = true 接管启动时机。
  if (window.__REPORT_BOOT_MANUAL__) {
    // 由调用方执行 QQ_ENGINE.boot()
  } else if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }
})();
