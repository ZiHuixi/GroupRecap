/* 模板 manifest 的加载与校验 —— PLAN-207 §5.1 的白名单式契约。
 *
 * 白名单式的含义：manifest 只写它**特别对待**的项，没提到的项一律走兜底。
 *
 *   standard_items  标准模式的项（逐项可带模板自己的设计）
 *   adapted         常见项的单独适配（默认关）
 *   unsupported     明确不支持的项 + 原因
 *   fallback        兜底设计（12 原语各一套，模板自己定义）
 *   future          后来新增的项是否自动可选（"accept" / "reject" / "ask"）
 *
 * 不在三张表里的项 = 走 fallback —— 所以**新增项永远不会让老模板校验失败**。
 * 旧契约里那条「supports ∪ unsupported 必须覆盖目录全集」的硬校验已经删掉：
 * 它把「目录有多少块」写进了模板的合法性，目录一长就得改所有模板。
 *
 * 任何一条失败都返回 {ok:false, errors:[...]}，调用方据此拒绝渲染并给出可操作提示，
 * 绝不允许「静默用默认值」蒙混过去。 */
(function () {
  "use strict";

  // 12 原语（TEMPLATE-STANDARD §9.5）。fallback 只能按这 12 个键写。
  var PRIMS = ["rank", "pairs", "dist", "person", "stat", "record",
               "series", "compare", "meta", "graph", "cloud", "calendar"];

  // 必填只剩「这份 manifest 自己是谁 + 怎么排」；supports / requires / levels /
  // recommended / unsupported / standard_items / adapted / fallback / future 全部可选。
  var REQUIRED_KEYS = ["standard", "id", "name", "tagline", "version", "theme", "layout"];
  var ID_RE = /^[a-z][a-z0-9-]{1,31}$/;
  var SCENE_RE = /^[a-z][a-z0-9-]*$/;
  var MAX_TITLE = 60, MAX_CELL = 120, MAX_REASON = 40;

  function isArr(v) { return Array.isArray(v); }
  function isObj(v) { return v !== null && typeof v === "object" && !isArr(v); }

  // 一张白名单表 → 扁平 id 数组。元素可以是字符串 id，也可以是 {id, ...设计} 对象。
  function tableIds(list, label, errs) {
    var ids = [];
    list.forEach(function (entry) {
      if (typeof entry === "string") {
        var s = entry.trim();
        if (!s) { errs.push(label + " 里有空字符串"); return; }
        ids.push(s);
        return;
      }
      if (isObj(entry) && typeof entry.id === "string" && entry.id.trim()) {
        ids.push(entry.id.trim());
        return;
      }
      errs.push(label + " 的元素必须是 id 字符串或带 id 的对象");
    });
    return ids;
  }

  // 模板「声明过」的项：三张表 + supports（旧键，保留兼容）。layout 与 levels
  // 都对着这个集合检查 —— 它不再等于「目录全集」，只是这份模板自己点过名的那些。
  function declaredIds(man) {
    var out = [];
    var push = function (id) { if (out.indexOf(id) < 0) out.push(id); };
    (isArr(man.supports) ? man.supports : []).forEach(function (id) {
      if (typeof id === "string" && id) push(id);
    });
    [man.standard_items, man.adapted].forEach(function (list) {
      (isArr(list) ? list : []).forEach(function (entry) {
        var id = typeof entry === "string" ? entry : (isObj(entry) ? entry.id : null);
        if (typeof id === "string" && id) push(id);
      });
    });
    (isArr(man.unsupported) ? man.unsupported : []).forEach(function (u) {
      if (isObj(u) && typeof u.block === "string" && u.block) push(u.block);
    });
    return out;
  }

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

    // ---- future：新增项自动可选吗（白名单式里唯一一个「对未来表态」的键）
    if ("future" in man && ["accept", "reject", "ask"].indexOf(man.future) < 0) {
      errs.push("future 只能是 accept / reject / ask，收到了 " + man.future);
    }

    // ---- 三张白名单表：形状 + 去重 + 互斥。**不再**对着目录全集做覆盖校验。
    var standardIds = [], adaptedIds = [];
    if ("standard_items" in man) {
      if (!isArr(man.standard_items)) errs.push("standard_items 必须是数组");
      else standardIds = tableIds(man.standard_items, "standard_items", errs);
    }
    if ("adapted" in man) {
      if (!isArr(man.adapted)) errs.push("adapted 必须是数组");
      else adaptedIds = tableIds(man.adapted, "adapted", errs);
    }

    var supports = isArr(man.supports) ? man.supports : [];
    if ("supports" in man && !isArr(man.supports)) errs.push("supports 必须是数组");
    var badSup = supports.filter(function (id) { return typeof id !== "string" || !id.trim(); });
    if (badSup.length) errs.push("supports 里有非字符串或空 id");
    var dupSup = supports.filter(function (id, i) { return supports.indexOf(id) !== i; });
    if (dupSup.length) errs.push("supports 里有重复块：" + dupSup.join("、"));

    var unsup = isArr(man.unsupported) ? man.unsupported : [];
    if ("unsupported" in man && !isArr(man.unsupported)) errs.push("unsupported 必须是数组");
    var unsupIds = [];
    unsup.forEach(function (u) {
      if (isObj(u) && typeof u.block === "string" && u.block) {
        unsupIds.push(u.block);
        if (!u.reason || !String(u.reason).trim()) {
          errs.push("unsupported 的 " + u.block + " 缺 reason");
        } else if (String(u.reason).length > MAX_REASON) {
          errs.push("unsupported 的 " + u.block + " 的 reason 超过 " + MAX_REASON + " 字");
        }
      } else {
        errs.push("unsupported 的元素必须是 {block, reason} 对象");
      }
    });
    // 同一项不许既在标准/适配里、又被声明为不支持。
    var declaredOk = supports.concat(standardIds, adaptedIds);
    var overlap = unsupIds.filter(function (id) { return declaredOk.indexOf(id) >= 0; });
    if (overlap.length) errs.push("同一块既支持又不支持：" + overlap.join("、"));
    // 标准项与适配项不许重复（它们的语义是「默认开」与「默认关」）。
    var cross = adaptedIds.filter(function (id) { return standardIds.indexOf(id) >= 0; });
    if (cross.length) errs.push("同一块同时出现在 standard_items 与 adapted：" + cross.join("、"));

    // ---- fallback：12 原语各一套（键只能取这 12 个；缺的由引擎的默认设计兜底）
    if ("fallback" in man) {
      if (!isObj(man.fallback)) errs.push("fallback 必须是对象");
      else {
        Object.keys(man.fallback).forEach(function (prim) {
          if (PRIMS.indexOf(prim) < 0) {
            errs.push("fallback 里的 " + prim + " 不是 12 原语之一");
          } else if (man.fallback[prim] === null || man.fallback[prim] === undefined) {
            errs.push("fallback." + prim + " 是空的");
          }
        });
      }
    }

    // ---- requires：必须是模板自己点过名的项的子集
    var requires = isArr(man.requires) ? man.requires : [];
    var declared = declaredIds(man);
    var badReq = requires.filter(function (id) { return declared.indexOf(id) < 0; });
    if (badReq.length) errs.push("requires 不是白名单的子集：" + badReq.join("、"));

    // ---- levels：键必须在白名单里；粒度只能是 board / row / cell
    if ("levels" in man) {
      var levels = isObj(man.levels) ? man.levels : {};
      if (!isObj(man.levels)) errs.push("levels 必须是对象");
      Object.keys(levels).forEach(function (id) {
        if (declared.indexOf(id) < 0) { errs.push("levels 里的 " + id + " 不在白名单里"); return; }
        var got = isArr(levels[id]) ? levels[id] : [];
        if (!isArr(levels[id])) { errs.push("levels[" + id + "] 必须是数组"); return; }
        got.forEach(function (lv) {
          if (["board", "row", "cell"].indexOf(lv) < 0) errs.push("levels[" + id + "] 有未知粒度 " + lv);
        });
      });
    }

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
        if (typeof id !== "string" || !id.trim()) { errs.push("layout[" + i + "] 里有非字符串块 id"); return; }
        // 白名单式：future=accept 的模板允许直接排「还没写进三张表」的新项（它走 fallback）；
        // 其余模板排了没声明过的项 = 拼错或漏声明，照旧报错。
        if (man.future === "accept") return;
        if (declared.length && declared.indexOf(id) < 0) {
          errs.push("layout[" + i + "] 引用了白名单之外的块 " + id);
        }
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

    // ---- recommended：可选。键必须在白名单里，**不再要求覆盖 supports 全集**。
    if ("recommended" in man) {
      var rec = isObj(man.recommended) ? man.recommended : null;
      if (!isObj(man.recommended)) errs.push("recommended 必须是对象");
      if (rec) {
        var rb = isObj(rec.boards) ? rec.boards : {};
        if (rec.boards !== undefined && !isObj(rec.boards)) errs.push("recommended.boards 必须是对象");
        Object.keys(rb).forEach(function (id) {
          if (declared.length && declared.indexOf(id) < 0) {
            errs.push("recommended.boards 里的 " + id + " 不在白名单里");
          }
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
    }

    // ---- featured / accepts（§9.5.4）：可选键，只校验形状与「featured ⊆ accepts」，
    // **不校验单元 id 存不存在** —— 18 个设计单元的唯一事实源是 Python 的
    // app/core/insights/units.py，前端再抄一份就等于两份真相，迟早会分叉。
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

  /* 数据可用性检查：requires 里声明了、但候选包里根本没有那一条 → 不可渲染。
   * 返回 {ok, missing:[{id, name, why}]}。
   * 旧实现还会读目录的 avail 标记（「后端还没产出」）；目录退场之后这件事由
   * 候选包自己回答 —— 没这一项就是没这一项。 */
  function availability(man, data) {
    var missing = [];
    var items = (isObj(data) && isObj(data.blocks) && isObj(data.blocks.items)) ? data.blocks.items : {};
    (isArr(man.requires) ? man.requires : []).forEach(function (id) {
      if (hasBlock(data, id)) return;
      var item = items[id];
      var name = (isObj(item) && typeof item.name === "string" && item.name) ? item.name : id;
      missing.push({ id: id, name: name, why: "候选包里没有这项数据" });
    });
    return { ok: missing.length === 0, missing: missing };
  }

  /* 一项在候选包里到底有没有东西 —— 没有这一项、或者 payload 是空的，都算没有。
   * 分析项的载荷形状是 {id, name, prim, desc, payload}（见 app/core/insights/base.py
   * 的 InsightsResult），所以「有没有数据」只看 payload。 */
  function hasBlock(data, id) {
    if (!isObj(data) || typeof id !== "string" || !id) return false;
    var items = (isObj(data.blocks) && isObj(data.blocks.items)) ? data.blocks.items : null;
    if (!items) return false;
    var item = items[id];
    if (!isObj(item)) return false;
    var payload = item.payload;
    if (payload === null || payload === undefined) return false;
    if (isArr(payload)) return payload.length > 0;
    if (isObj(payload)) return Object.keys(payload).length > 0;
    if (typeof payload === "string") return payload.length > 0;
    return true;
  }

  /* 按 manifest 的 layout + theme.weights 排出实际要画的屏与块（§8 五条规则）。
   * plan 用来判断「这块被用户关了没有」。
   *
   * 模块化编辑器（PLAN-207 §5.3）：plan 里带 `pages` 时，**分屏以 plan 为准**，
   * manifest.layout 退化成「每个屏 id 的默认长相」。所以这里先按 id 建一张
   * 默认表，再拿 plan.pages 覆盖顺序、块清单、列数、标题。
   * 没有 pages（老 plan / 从没进过编辑器）时一个字节都不变。
   */
  // 一屏几列（1..4，缺省 1）—— 下面 spansOf 的上限也用它
  function colsOf(sc) {
    var c = sc && sc.columns;
    return (typeof c === "number" && c >= 1 && c <= 4) ? Math.floor(c) : 1;
  }

  // 屏内占比 {blockId: 1..columns}（PLAN-SELECT §2.2）。与后端 plans.py 的
  // _page_spans / 前端 plan.ts 的 normalizeSpans 同一条规矩，但这里是**渲染前的
  // 最后一道**：裁形已在两端做过，这里只做防御（key 必须在这屏的 blocks 里）。
  function spansOf(raw, blocks, cols) {
    if (!isObj(raw)) return {};
    var allowed = {};
    (blocks || []).forEach(function (id) { allowed[id] = true; });
    var out = {};
    Object.keys(raw).forEach(function (k) {
      var v = raw[k];
      if (!allowed[k]) return;
      if (typeof v !== "number" || v !== Math.floor(v)) return;
      if (v < 1 || v > cols) return;
      out[k] = v;
    });
    return out;
  }

  function planScenes(man, plan, opts) {
    var o = opts || {};
    var onSet = o.onSet;                 // (blockId) -> bool，由 plan 算出
    var weights = (man.theme && man.theme.weights) || {};
    var w = function (id) {
      var v = weights[id];
      return typeof v === "number" ? v : 50;
    };

    // 屏 id -> manifest 里的默认长相（用户新加的屏没有这一项，字段就全空）
    var base = {};
    (man.layout || []).forEach(function (sc) {
      if (isObj(sc) && typeof sc.id === "string" && !base[sc.id]) base[sc.id] = sc;
    });

    // plan.pages 是显式排版；空数组 = 用户把屏全删了，同样以 plan 为准
    var pages = (isObj(plan) && isArr(plan.pages)) ? plan.pages : null;
    var source = pages
      ? pages.filter(isObj).map(function (page) {
          var seed = base[page.id] || {};
          var row = {};
          ["id", "label", "title", "lede", "glyph", "accent", "foot", "limits", "columns", "weight", "spans", "specs"].forEach(function (k) {
            if (seed[k] !== undefined) row[k] = seed[k];
          });
          row.id = page.id;
          ["label", "title", "lede", "glyph", "accent"].forEach(function (k) {
            if (typeof page[k] === "string" && page[k]) row[k] = page[k];
          });
          if (typeof page.columns === "number") row.columns = page.columns;
          if (typeof page.weight === "number") row.weight = page.weight;
          // 占比（§2.2）与逐模块配置（§2.3）：两者都是可选键，缺省时行为一字不变
          if (isObj(page.spans)) row.spans = page.spans;
          if (isObj(page.specs)) row.specs = page.specs;
          // 块清单以 plan 为准：用户在编辑器里挪过的块，不该被模板默认值拽回来
          row.blocks = isArr(page.blocks) ? page.blocks : [];
          return row;
        })
      : (man.layout || []);

    var scenes = source.map(function (sc, idx) {
      var blocks = (sc.blocks || []).filter(function (id) { return onSet ? onSet(id) : true; });
      // 屏内按权重降序；同权重保持书写顺序
      var decorated = blocks.map(function (id, i) { return { id: id, w: w(id), i: i }; });
      decorated.sort(function (a, b) { return b.w - a.w || a.i - b.i; });
      var cols = colsOf(sc);
      var ids = decorated.map(function (d) { return d.id; });
      var scene = {
        id: sc.id,
        label: sc.label || sc.id,
        title: sc.title || sc.label || sc.id,
        lede: sc.lede || "",
        glyph: sc.glyph || "",
        accent: sc.accent || "yolk",
        foot: sc.foot || "",
        limits: isObj(sc.limits) ? sc.limits : {},
        columns: cols,
        blocks: ids,
        weight: typeof sc.weight === "number" ? sc.weight : 50,
        origIndex: idx,
        isCover: sc.id === "cover",
        isEnd: sc.id === "end"
      };
      // 两个可选键：没有就不放（老 plan / 老 manifest 的 scene 形状一字不变）。
      // 被 onSet 过滤掉的块在 spans 里留个没用的键无害 —— buildScene 只按 blockId 取。
      var spans = spansOf(sc.spans, ids, cols);
      if (Object.keys(spans).length) scene.spans = spans;
      if (isObj(sc.specs) && Object.keys(sc.specs).length) scene.specs = sc.specs;
      return scene;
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
    PRIMS: PRIMS,
    validate: validate,
    availability: availability,
    hasBlock: hasBlock,
    declaredIds: declaredIds,
    planScenes: planScenes,
    MAX_TITLE: MAX_TITLE,
    MAX_CELL: MAX_CELL,
    MAX_REASON: MAX_REASON
  };
})();
