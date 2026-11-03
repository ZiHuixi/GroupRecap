/* 模板 manifest 的加载与校验 —— 逐条实现 docs/TEMPLATE-STANDARD.md §2.1 的十条规则。
 * 任何一条失败都返回 {ok:false, errors:[...]}，调用方据此拒绝渲染并给出可操作提示，
 * 绝不允许「静默用默认值」蒙混过去。 */
(function () {
  "use strict";

  var C = window.QQ_CATALOG;

  var REQUIRED_KEYS = ["standard", "id", "name", "tagline", "version", "theme",
                       "supports", "requires", "unsupported", "levels", "recommended", "layout"];
  var ID_RE = /^[a-z][a-z0-9-]{1,31}$/;
  var SCENE_RE = /^[a-z][a-z0-9-]*$/;
  var MAX_TITLE = 60, MAX_CELL = 120, MAX_REASON = 40;

  function isArr(v) { return Array.isArray(v); }
  function isObj(v) { return v !== null && typeof v === "object" && !isArr(v); }

  function validate(man, dirName) {
    var errs = [];
    if (!isObj(man)) return { ok: false, errors: ["manifest 不是一个对象"] };

    REQUIRED_KEYS.forEach(function (k) {
      if (!(k in man)) errs.push("缺少必填键 " + k);
    });
    if (errs.length) return { ok: false, errors: errs };

    if (man.standard !== 1) {
      errs.push("模板要求的标准版本 " + man.standard + "，当前只支持 1");
    }
    if (dirName && man.id !== dirName) {
      errs.push("id（" + man.id + "）与目录名（" + dirName + "）不一致");
    }
    if (!ID_RE.test(String(man.id || ""))) errs.push("id 不符合 ^[a-z][a-z0-9-]{1,31}$");
    if (String(man.name || "").length > 12) errs.push("name 超过 12 字");
    if (String(man.tagline || "").length > 24) errs.push("tagline 超过 24 字");

    // ---- supports / requires / unsupported
    var supports = isArr(man.supports) ? man.supports : [];
    if (!isArr(man.supports)) errs.push("supports 必须是数组");
    if (supports.length < 3) errs.push("supports 少于 3 个块，它不是一个报告模板");
    var unknown = supports.filter(function (id) { return !C.byId[id]; });
    if (unknown.length) errs.push("supports 里有目录里不存在的块：" + unknown.join("、"));
    var dup = supports.filter(function (id, i) { return supports.indexOf(id) !== i; });
    if (dup.length) errs.push("supports 里有重复块：" + dup.join("、"));

    var requires = isArr(man.requires) ? man.requires : [];
    var badReq = requires.filter(function (id) { return supports.indexOf(id) < 0; });
    if (badReq.length) errs.push("requires 不是 supports 的子集：" + badReq.join("、"));

    var unsup = isArr(man.unsupported) ? man.unsupported : [];
    if (!isArr(man.unsupported)) errs.push("unsupported 必须是数组");
    var unsupIds = [];
    unsup.forEach(function (u) {
      if (isObj(u) && typeof u.block === "string") {
        unsupIds.push(u.block);
        if (!C.byId[u.block]) errs.push("unsupported 里有目录里不存在的块：" + u.block);
        if (!u.reason || !String(u.reason).trim()) {
          errs.push("unsupported 的 " + u.block + " 缺 reason");
        } else if (String(u.reason).length > MAX_REASON) {
          errs.push("unsupported 的 " + u.block + " 的 reason 超过 " + MAX_REASON + " 字");
        }
      } else {
        errs.push("unsupported 的元素必须是 {block, reason} 对象");
      }
    });
    var overlap = unsupIds.filter(function (id) { return supports.indexOf(id) >= 0; });
    if (overlap.length) errs.push("同一块既支持又不支持：" + overlap.join("、"));

    // 全覆盖：supports ∪ unsupported = 目录全集
    var declared = supports.concat(unsupIds);
    var missing = C.ids.filter(function (id) { return declared.indexOf(id) < 0; });
    if (missing.length) {
      errs.push("模板没有声明对 " + missing.length + " 个块的态度：" + missing.slice(0, 6).join("、") +
                (missing.length > 6 ? " 等" : ""));
    }

    // ---- levels：键必须在 supports 里，粒度不能超过目录允许的
    var levels = isObj(man.levels) ? man.levels : {};
    if (!isObj(man.levels)) errs.push("levels 必须是对象");
    Object.keys(levels).forEach(function (id) {
      if (supports.indexOf(id) < 0) { errs.push("levels 里的 " + id + " 不在 supports 里"); return; }
      var allowed = C.byId[id] ? C.byId[id].levels : ["board"];
      var got = isArr(levels[id]) ? levels[id] : [];
      if (!isArr(levels[id])) { errs.push("levels[" + id + "] 必须是数组"); return; }
      got.forEach(function (lv) {
        if (["board", "row", "cell"].indexOf(lv) < 0) errs.push("levels[" + id + "] 有未知粒度 " + lv);
        else if (allowed.indexOf(lv) < 0) {
          errs.push("levels[" + id + "] 声明了数据层不支持的粒度 " + lv);
        }
      });
    });

    // ---- layout
    var layout = isArr(man.layout) ? man.layout : [];
    if (!isArr(man.layout)) errs.push("layout 必须是数组");
    var seenScene = {};
    layout.forEach(function (sc, i) {
      if (!isObj(sc)) { errs.push("layout[" + i + "] 不是对象"); return; }
      if (!SCENE_RE.test(String(sc.id || ""))) errs.push("layout[" + i + "] 的屏 id 不合法：" + sc.id);
      if (seenScene[sc.id]) errs.push("layout 里屏 id 重复：" + sc.id);
      seenScene[sc.id] = true;
      var bs = isArr(sc.blocks) ? sc.blocks : [];
      if (!isArr(sc.blocks) || bs.length === 0) errs.push("layout[" + i + "] 没有 blocks");
      bs.forEach(function (id) {
        if (supports.indexOf(id) < 0) errs.push("layout[" + i + "] 引用了 supports 之外的块 " + id);
      });
      if (sc.columns !== undefined) {
        if (typeof sc.columns !== "number" || sc.columns < 1 || sc.columns > 4) {
          errs.push("layout[" + i + "].columns 只能是 1–4 的整数");
        }
      }
      if (sc.limits !== undefined) {
        if (!isObj(sc.limits)) errs.push("layout[" + i + "].limits 必须是对象");
        else {
          var lim = sc.limits;
          Object.keys(lim).forEach(function (k) {
            if (typeof lim[k] !== "number" || lim[k] < 0) {
              errs.push("layout[" + i + "].limits." + k + " 必须是非负整数");
            }
          });
        }
      }
    });
    if (layout.length && layout[0].id !== "cover") errs.push("第一屏必须是 cover");
    if (layout.length && layout[layout.length - 1].id !== "end") errs.push("最后一屏必须是 end");

    // ---- recommended：必须覆盖 supports 全集
    var rec = isObj(man.recommended) ? man.recommended : null;
    if (!isObj(man.recommended)) errs.push("recommended 必须是对象");
    if (rec) {
      var rb = isObj(rec.boards) ? rec.boards : {};
      if (!isObj(rec.boards)) errs.push("recommended.boards 必须是对象");
      var notCovered = supports.filter(function (id) { return !(id in rb); });
      if (notCovered.length) {
        errs.push("recommended.boards 没有覆盖 supports：" + notCovered.join("、"));
      }
      Object.keys(rb).forEach(function (id) {
        if (supports.indexOf(id) < 0) errs.push("recommended.boards 里的 " + id + " 不在 supports 里");
        var spec = rb[id];
        if (!isObj(spec)) { errs.push("recommended.boards[" + id + "] 不是对象"); return; }
        if (typeof spec.title === "string" && spec.title.length > MAX_TITLE) {
          errs.push("recommended.boards[" + id + "] 的 title 超过 " + MAX_TITLE + " 字");
        }
      });
      if (isObj(rec.cells)) {
        Object.keys(rec.cells).forEach(function (id) {
          var cs = rec.cells[id];
          if (!isObj(cs)) return;
          Object.keys(cs).forEach(function (rowKey) {
            var c = cs[rowKey];
            if (!isObj(c)) return;
            ["name", "display"].forEach(function (f) {
              if (typeof c[f] === "string" && c[f].length > MAX_CELL) {
                errs.push("recommended.cells[" + id + "][" + rowKey + "]." + f + " 超过 " + MAX_CELL + " 字");
              }
            });
            Object.keys(c).forEach(function (f) {
              if (f !== "name" && f !== "display") {
                errs.push("recommended.cells 只能改 name/display，发现了 " + f);
              }
            });
          });
        });
      }
    }

    // ---- featured / accepts（§9.5.4）：可选键，老模板没有这两个键也合法。
    // 这里只校验形状与「featured ⊆ accepts」，**不校验单元 id 存不存在** ——
    // 18 个设计单元的唯一事实源是 Python 的 app/core/insights/units.py，
    // 前端再抄一份就等于两份真相，迟早会分叉。
    var accepts = null, featured = null;
    if ("accepts" in man) {
      if (!isArr(man.accepts)) errs.push("accepts 必须是数组");
      else {
        accepts = [];
        man.accepts.forEach(function (u) {
          if (typeof u !== "string" || !u.trim()) errs.push("accepts 里有非字符串的设计单元 id");
          else if (accepts.indexOf(u) < 0) accepts.push(u);
        });
      }
    }
    if ("featured" in man) {
      if (!isArr(man.featured)) errs.push("featured 必须是数组");
      else {
        featured = [];
        man.featured.forEach(function (u) {
          if (typeof u !== "string" || !u.trim()) errs.push("featured 里有非字符串的设计单元 id");
          else if (featured.indexOf(u) < 0) featured.push(u);
        });
      }
    }
    if (featured && accepts) {
      var extra = featured.filter(function (u) { return accepts.indexOf(u) < 0; });
      if (extra.length) errs.push("featured 不是 accepts 的子集：" + extra.join("、"));
    }
    if (featured && !accepts) {
      errs.push("声明了 featured 就必须同时声明 accepts（featured ⊆ accepts）");
    }

    // ---- theme
    var th = isObj(man.theme) ? man.theme : null;
    if (!isObj(man.theme)) errs.push("theme 必须是对象");
    if (th) {
      ["name", "accent", "accent2", "paper", "ink"].forEach(function (k) {
        if (typeof th[k] !== "string") errs.push("theme." + k + " 必须是字符串");
      });
      if (typeof th.motion !== "number") errs.push("theme.motion 必须是数字");
      if (typeof th.motif !== "number") errs.push("theme.motif 必须是数字");
      if (!isObj(th.weights)) errs.push("theme.weights 必须是对象");
    }

    if (errs.length) return { ok: false, errors: errs };
    return { ok: true, manifest: man };
  }

  /* 数据可用性检查：requires 里声明了「待产」块，或者候选包里根本缺这块 → 不可渲染。
   * 返回 {ok, missing:[{id, name, why}]}。 */
  function availability(man, data) {
    var missing = [];
    (man.requires || []).forEach(function (id) {
      var blk = C.byId[id];
      if (!blk) return;
      if (blk.avail !== "live") {
        missing.push({ id: id, name: blk.name, why: "这块数据后端还没产出（目录标记为待产）" });
        return;
      }
      if (!hasBlock(data, id)) {
        missing.push({ id: id, name: blk.name, why: "候选包里没有这块数据" });
      }
    });
    return { ok: missing.length === 0, missing: missing };
  }

  /* 块在候选包里到底有没有东西 —— 空数组 / 空对象都算没有。 */
  function hasBlock(data, id) {
    if (!isObj(data)) return false;
    var dom = id.split(".")[0];
    var key = id.slice(dom.length + 1);
    if (dom === "group") {
      var meta = data.meta || {};
      if (key === "profile") return !!meta.group_name;
      if (key === "span") return !!meta.time_range;
      if (key === "volume") return typeof meta.analyzed_messages === "number";
      if (key === "filter") return !!meta.filter;
      if (key === "identity") return !!meta.identity;
      if (key === "resources") return !!meta.resourceStats;
      if (key === "notices") return isArr(meta.warnings) && meta.warnings.length > 0;
      return false;
    }
    if (dom === "board") {
      var b = (data.leaderboards || {})[key];
      if (!b) return false;
      return isArr(b.entries) ? b.entries.length > 0 : isArr(b.items) && b.items.length > 0;
    }
    if (dom === "word") {
      if (key === "frequency") return isArr(data.topWords) && data.topWords.length > 0;
      return false;   // word.pairs 不在候选包里
    }
    if (dom === "time") {
      var arr = { hour: data.hourDistribution, month: data.monthDistribution, weekday: data.weekdayDistribution }[key];
      return isArr(arr) && arr.some(function (v) { return v > 0; });
    }
    if (dom === "person") {
      if (key === "roster") return isArr(data.senders) && data.senders.length > 0;
      if (key === "avatar") return isObj(data.avatars) && Object.keys(data.avatars).length > 0;
      return false;
    }
    if (dom === "meme") {
      var mm = (data.leaderboards || {}).meme;
      if (!mm) return false;
      if (key === "long") return isArr(mm.items) && mm.items.length > 0;
      if (key === "verdicts") return isObj(mm.verdictCounts);
      if (key === "short") return isArr(mm.shortItems) && mm.shortItems.length > 0;
      if (key === "numeric") return isArr(mm.numericItems) && mm.numericItems.length > 0;
      if (key === "stats") return isObj(mm.stats);
      if (key === "shortStats") return isObj(mm.shortStats);
      if (key === "numericStats") return isObj(mm.numericStats);
      return false;
    }
    if (dom === "emoji") {
      var em = data.emoji;
      if (!isObj(em)) return false;
      var v = em[key];
      if (key === "ribbon") return isObj(v) && isArr(v.day) && v.day.length > 0;
      if (key === "champion") return isObj(v) && typeof v.e === "string" && v.e.length > 0;
      if (isArr(v)) return v.length > 0;
      if (isObj(v)) return Object.keys(v).length > 0;
      return typeof v === "number" && v > 0;
    }
    if (dom === "extra") return false;   // 两块都待产
    return false;
  }

  /* 按 manifest 的 layout + theme.weights 排出实际要画的屏与块（§8 五条规则）。
   * plan 用来判断「这块被用户关了没有」。 */
  function planScenes(man, plan, opts) {
    var o = opts || {};
    var onSet = o.onSet;                 // (blockId) -> bool，由 plan 算出
    var weights = (man.theme && man.theme.weights) || {};
    var w = function (id) {
      var v = weights[id];
      return typeof v === "number" ? v : 50;
    };

    var scenes = (man.layout || []).map(function (sc, idx) {
      var blocks = (sc.blocks || []).filter(function (id) { return onSet ? onSet(id) : true; });
      // 屏内按权重降序；同权重保持书写顺序
      var decorated = blocks.map(function (id, i) { return { id: id, w: w(id), i: i }; });
      decorated.sort(function (a, b) { return b.w - a.w || a.i - b.i; });
      return {
        id: sc.id,
        label: sc.label || sc.id,
        title: sc.title || sc.label || sc.id,
        lede: sc.lede || "",
        glyph: sc.glyph || "",
        accent: sc.accent || "yolk",
        foot: sc.foot || "",
        limits: isObj(sc.limits) ? sc.limits : {},
        columns: typeof sc.columns === "number" && sc.columns >= 1 && sc.columns <= 4 ? Math.floor(sc.columns) : 1,
        blocks: decorated.map(function (d) { return d.id; }),
        weight: typeof sc.weight === "number" ? sc.weight : 50,
        origIndex: idx,
        isCover: sc.id === "cover",
        isEnd: sc.id === "end"
      };
    });

    // cover 恒首、end 恒尾，中间按权重降序（同权重保持书写顺序）
    var cover = scenes.filter(function (s) { return s.isCover; });
    var end = scenes.filter(function (s) { return s.isEnd; });
    var mid = scenes.filter(function (s) { return !s.isCover && !s.isEnd; });
    mid.sort(function (a, b) { return b.weight - a.weight || a.origIndex - b.origIndex; });

    var ordered = cover.concat(mid, end);
    // 一屏里全部块都被关 → 该屏不出现（cover/end 例外，它们承载「报告」本身的骨架）
    var kept = ordered.filter(function (s) {
      if (s.isCover || s.isEnd) return true;
      return s.blocks.length > 0;
    });
    // 屏号在排完序之后才算：manifest 里写死的 01/02 会和实际位置对不上
    kept.forEach(function (s, i) {
      s.no = (i + 1 < 10 ? "0" : "") + (i + 1);
    });
    return kept;
  }

  window.QQ_MANIFEST = {
    REQUIRED_KEYS: REQUIRED_KEYS,
    validate: validate,
    availability: availability,
    hasBlock: hasBlock,
    planScenes: planScenes,
    MAX_TITLE: MAX_TITLE,
    MAX_CELL: MAX_CELL,
    MAX_REASON: MAX_REASON
  };
})();
