/* 模板引擎：把（候选包 + 取舍 plan + 模板 manifest）变成一份可翻页的 H5 报告。
 *
 * 三份输入（TEMPLATE-STANDARD §10）：
 *   window.__REPORT_DATA__     候选包（candidates.json）
 *   window.__REPORT_PLAN__     plan（可缺省 = 全选默认）
 *   window.__REPORT_TEMPLATE__ manifest（由 index.html 的 <script> 注入或 fetch）
 *
 * 分工（§12）：后端算数 / 分析项决定有哪些数据 / plan 决定取舍 / 模板决定排序大小颜色动效。
 * 引擎不发明数据 —— 只认 report.blocks.items 里的分析项，按它自己声明的原语（prim）分派渲染器。
 * 旧的「目录块」体系（catalog + blocks-core + blocks-emoji）已随 PLAN-207 退场。
 */
(function () {
  "use strict";

  var U = window.QQ_UTIL;
  var MAN = window.QQ_MANIFEST;
  // 12 原语的默认设计（TEMPLATE-STANDARD §9.5）。分析项（report.blocks 的 207 项）一律走 PRIM ——
  // 模板只认原语，不认具体 id：每个分析项自己声明 prim，渲染器据此分派。
  var PRIM = window.QQ_BLOCKS_PRIM;

  function rendererFor(kind) {
    if (PRIM && PRIM[kind]) return PRIM[kind];
    return null;
  }

  // 一个 blockId 在屏的 layout 里出现时，它到底有没有东西可画，
  // 只能靠数据本身回答：看 report.blocks.items 里还有没有它
  // （取舍页关掉的项、以及后端 apply_plan 已经摘掉的项，在这里都查不到）。
  // 排版阶段就用它过滤屏内块，这样「整屏的块全被关掉」的屏会在排屏序时直接消失，
  // 屏号不会跳号 —— 只靠 buildScene 事后返回 null 会留下一串空号。
  function blockAvailable(data, id) {
    var items = (data && data.blocks && data.blocks.items) || null;
    return !!(items && items[id]);
  }

  // 分析项没有目录条目，所以现场造一个：kind = 它自己声明的原语，渲染器据此分派。
  function resolveBlock(data, id) {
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

  // 一行的「plan 地址」，与 blocks.py 的 _row_key 同一套退化链。
  var ROW_KEY_FIELDS = ["key", "sender_key", "uin", "name", "label", "word", "x"];
  // 每种原语的行槽位，与 blocks.py 的 ROW_SLOTS 同名同序。
  var ROW_SLOTS = {
    rank: ["rows"], person: ["rows"], dist: ["bins"], series: ["points"],
    calendar: ["cells"], cloud: ["words"], graph: ["nodes"]
  };

  function rowKey(row) {
    if (!row || typeof row !== "object") return "";
    for (var i = 0; i < ROW_KEY_FIELDS.length; i += 1) {
      var v = row[ROW_KEY_FIELDS[i]];
      if (typeof v === "string" && v) return v;
    }
    return "";
  }

  // plan.blocks -> {key: spec}。只认显式写了的项：没写 = 交给数据本身（后端已按规格默认值裁过）。
  function planSpecs(plan) {
    var out = {};
    (plan && Array.isArray(plan.blocks) ? plan.blocks : []).forEach(function (b) {
      if (b && typeof b.key === "string" && b.key) out[b.key] = b;
    });
    return out;
  }

  // 显式 order 的项排前，其余保持报告原顺序。与 blocks.py 的 _order_keys 同一套规矩。
  function orderKeys(keys, specs) {
    var order = {};
    var has = false;
    Object.keys(specs || {}).forEach(function (key) {
      var raw = specs[key] && specs[key].order;
      if (typeof raw === "number" && isFinite(raw)) { order[key] = raw; has = true; }
    });
    if (!has) return keys.slice();
    var head = keys.filter(function (k) { return order[k] !== undefined; });
    head.sort(function (a, b) {
      if (order[a] !== order[b]) return order[a] - order[b];
      return a < b ? -1 : (a > b ? 1 : 0);
    });
    return head.concat(keys.filter(function (k) { return order[k] === undefined; }));
  }

  // 行级 + 值级：删行 / 置顶 / 改格。返回是否真的改过（payload 会被就地改写）。
  function applyRows(payload, prim, spec) {
    var drop = Array.isArray(spec.drop) ? spec.drop : [];
    var pin = Array.isArray(spec.pin) ? spec.pin : [];
    var cells = spec.cells && typeof spec.cells === "object" ? spec.cells : {};
    if (!drop.length && !pin.length && !Object.keys(cells).length) return false;

    var slots = ROW_SLOTS[prim] || [];
    var slot = null;
    for (var i = 0; i < slots.length; i += 1) {
      if (Array.isArray(payload[slots[i]])) { slot = slots[i]; break; }
    }
    if (!slot) return false;
    var rows = payload[slot];

    var dropSet = {};
    drop.forEach(function (k) { dropSet[U.s(k)] = true; });

    var kept = [];
    var pinned = {};
    rows.forEach(function (row) {
      if (!row || typeof row !== "object") { kept.push(row); return; }
      var k = rowKey(row);
      if (k && dropSet[k]) return;
      var cell = k ? cells[k] : null;
      if (cell && typeof cell === "object") {
        // 值级只放行这三个字段：value 永远不许被 plan 碰到。
        var merged = {};
        Object.keys(row).forEach(function (f) { merged[f] = row[f]; });
        ["name", "label", "display"].forEach(function (f) {
          if (typeof cell[f] === "string" && cell[f]) merged[f] = cell[f];
        });
        row = merged;
      }
      if (k && pin.indexOf(k) >= 0) { pinned[k] = row; return; }
      kept.push(row);
    });

    // 置顶按 plan 里给的先后排（不是按原来的名次），否则「拖到前面」等于没拖。
    var head = [];
    pin.forEach(function (k) { if (pinned[U.s(k)]) head.push(pinned[U.s(k)]); });
    var next = head.concat(kept);

    var same = next.length === rows.length;
    if (same) {
      for (var j = 0; j < rows.length; j += 1) {
        if (next[j] !== rows[j]) { same = false; break; }
      }
    }
    if (same) return false;

    // 重排名次：删行会让后面的人往前挪，名次是派生值不是原始值。
    // 逐行复制 —— 只复制列表不复制元素的话，原地写 rank 会改掉调用方报告里的名次。
    payload[slot] = next.map(function (row, index) {
      if (!row || typeof row !== "object") return row;
      var copy = {};
      Object.keys(row).forEach(function (f) { copy[f] = row[f]; });
      if ("rank" in copy) copy.rank = index + 1;
      return copy;
    });
    return true;
  }

  // 项级 + 行级 + 值级，整份套用。不新增顶层键，不碰别的段。
  function applyBlocks(data, plan) {
    var block = data && data.blocks;
    if (!block || typeof block !== "object") return data;
    var items = block.items;
    if (!items || typeof items !== "object") return data;
    var specs = planSpecs(plan);
    var order = Array.isArray(block.order) ? block.order : Object.keys(items);

    var kept = {};
    var changed = false;
    Object.keys(items).forEach(function (key) {
      var spec = specs[key];
      var entry = items[key];
      if (spec && spec.on === false) { changed = true; return; }
      if (!spec || !entry || typeof entry !== "object") { kept[key] = entry; return; }
      var fresh = {};
      Object.keys(entry).forEach(function (f) { fresh[f] = entry[f]; });
      var touched = false;
      if (typeof spec.title === "string" && spec.title) {
        fresh.title = spec.title.slice(0, MAN.MAX_TITLE);
        touched = true;
      }
      if (typeof spec.unit === "string" && spec.unit) {
        fresh.unit = spec.unit.slice(0, MAN.MAX_TITLE);
        touched = true;
      }
      var payload = fresh.payload;
      if (payload && typeof payload === "object") {
        var prim = U.s(payload.prim) || U.s(fresh.prim);
        var copy = {};
        Object.keys(payload).forEach(function (f) { copy[f] = payload[f]; });
        if (applyRows(copy, prim, spec)) { fresh.payload = copy; touched = true; }
      }
      kept[key] = fresh;
      if (touched) changed = true;
    });

    var keptOrder = order.filter(function (k) { return Object.prototype.hasOwnProperty.call(kept, k); });
    var nextOrder = orderKeys(keptOrder, specs);
    if (nextOrder.length !== order.length) {
      changed = true;
    } else {
      for (var i = 0; i < order.length; i += 1) {
        if (nextOrder[i] !== order[i]) { changed = true; break; }
      }
    }
    if (!changed) return data;

    var out = {};
    Object.keys(data).forEach(function (k) { out[k] = data[k]; });
    var nextBlock = {};
    Object.keys(block).forEach(function (k) { nextBlock[k] = block[k]; });
    nextBlock.items = kept;
    nextBlock.order = nextOrder;
    out.blocks = nextBlock;
    return out;
  }

  function applyPlan(data, plan) {
    return applyBlocks(data, plan);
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
    // 屏内占比（PLAN-SELECT §2.2）：{blockId: 1..cols}，缺省 = 每块 1 列。
    // 只有 >1 才写属性 —— 没有 spans 的老 plan 导出 HTML 逐字节不变。
    var spans = (scene && scene.spans) || {};
    var filledCount = 0;
    var missing = [];
    (scene.blocks || []).forEach(function (blockId, i) {
      var block = resolveBlock(data, blockId);
      if (!block) { missing.push(blockId); return; }
      var render = rendererFor(block.kind);
      if (!render) { missing.push(blockId); return; }
      var spec = (scene.specs || {})[blockId] || null;
      // 分析项恒吃它自己那一条（primitives 的 payload() 会再解一层 payload）。
      // 没有「吃整份报告数据」的目录块了，所以这里不再有 data 这个分支。
      var input = block.insight;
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
      var span = spans[blockId];
      if (typeof span === "number" && span === Math.floor(span) && span > 1 && span <= cols) {
        holder.setAttribute("data-span", String(span));
      }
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
    if (!avail.ok) {
      var bb = U.el("div", "boot-error");
      U.add(bb, U.el("div", "be-t", "这份数据缺了模板声明的必需内容"));
      avail.missing.forEach(function (m) {
        var id = m && m.id ? m.id : String(m);
        var nm = m && m.name ? m.name : id;
        U.add(bb, U.el("div", "be-row", nm + "（" + id + "）"));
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