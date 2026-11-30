/* 舞台：把后端算好的版式树、数据、头像地址交给主题，别的什么都不做。
 * 运行契约见 templates/_toolkit/CONTRACT.md。舞台把视觉决策交给主题。
 * 没有版头、没有标题、没有屏号、没有排序、没有空屏过滤、没有原语调用，也不往页面里
 * 写任何样式规则（连 overlay 也只给一个类名，长什么样由主题的样式表决定）。
 *
 * 舞台只负责三件事：
 *   1) 每屏的状态类 is-before / is-active / is-after（主题只写 CSS）；
 *   2) 翻页事件 onPageChange（含 direction 与 done）/ 既有的 onSceneEnter；
 *   3) 跨屏测量 measureShared 与 data-share 索引（只量，不克隆、不动画）。
 *
 * 主题的 index.html 加载顺序：util.js -> primitives.js -> stage.js ->
 * data.js -> layout.js -> 启动块 -> renderers.js（启动块设好 __REPORT_TEMPLATE__）。
 */
(function () {
  "use strict";

  var U = window.QQ_UTIL;
  var DATA_URL = /^data:/;

  var OVERLAY_CLASS = "stage-overlay";
  var UNLOCK_GRACE = 500;   // 契约 §2.2：params.duration + 500ms 还没 done 就强制解锁
  var WHEEL_STEP = 48;      // 主题驱动下滚轮累计多少像素算一次翻页
  var TOUCH_STEP = 40;
  var COOL_DOWN = 220;      // 一次转场刚落幕时的余震保护

  var NAV_KEYS = {
    ArrowDown: 1, ArrowUp: 1, PageDown: 1, PageUp: 1,
    " ": 1, Spacebar: 1, Home: 1, End: 1
  };

  var deck = null;
  var data = {};
  var manifest = {};
  var layout = { scenes: [], mode: "default", theme: "", issues: [] };
  var plan = null;
  var reportId = "";

  var enterListeners = [];  // onSceneEnter：fn(el, index)
  var pageListeners = [];   // onPageChange：fn({ from, to, fromEl, toEl, direction, done })
  var beforeListeners = []; // Capture shared elements while the outgoing page is still visible.

  var seen = [];            // 屏元素，按 DOM 顺序
  var segments = [];        // 每屏所属分段号，跨屏测量只在同一段内配对
  var shares = Object.create(null);   // data-share key -> [{ el, index }]
  var warned = Object.create(null);   // console.warn 去重，别把控制台刷爆

  var ticking = false;
  var active = -1;
  var readingAnchor = null;
  var readingWidth = 0;
  var resizeFrame = 0;

  var driver = "scroll";
  var reduced = false;
  var overlay = null;
  var wired = false;        // scroll / resize 只挂一次
  var gestures = false;     // 主题驱动下的输入接管只挂一次

  var locked = false;       // 主题驱动：等主题 done() 期间锁住输入
  var lockTimer = 0;
  var pending = -1;         // 转场期间用户又想翻到哪一屏
  var wheelSum = 0;
  var touchY = 0;
  var coolUntil = 0;

  // ---------------------------------------------------------------- 基础

  function warn(key, message) {
    if (warned[key]) return;
    warned[key] = 1;
    if (window.console && typeof window.console.warn === "function") {
      window.console.warn("[stage] " + message);
    }
  }

  // ZIP avatars are embedded/local assets; API avatars are constrained remote images.
  function avatarUrl(who) {
    var key = U.s(who);
    if (!key) return "";
    var raster = (data.media && data.media.rasterAvatars || {})[key];
    if (raster && /^(image\/webp|image\/png|image\/jpeg|image\/gif)$/.test(raster.mime) && raster.base64) {
      return "data:" + raster.mime + ";base64," + raster.base64;
    }
    var value = U.s((data.avatars || {})[key]);
    if (DATA_URL.test(value)) return value;
    if (/^\.\/assets\/[a-f0-9]{24}\.(webp|png|jpg|gif|svg)$/.test(value)) return value;
    if (/^https:\/\/q1\.qlogo\.cn\/g\?b=qq&nk=[0-9]{5,12}&s=140$/.test(value)) return value;
    return "";
  }

  function scenes() {
    return Array.isArray(layout.scenes) ? layout.scenes : [];
  }

  function sceneAt(index) {
    var list = scenes();
    return index >= 0 && index < list.length ? list[index] : null;
  }

  // DOM 里画出来的屏可能比 layout 少（模块画不出来时主题会跳过），
  // 两边的 index 只有一样长时才对得上；对不上就退回读 DOM 上既有的 data-gb。
  var aligned = function () { return scenes().length === seen.length; };

  function boundaryOf(index) {
    if (aligned()) {
      var scene = sceneAt(index);
      return U.s(scene && scene.groupBoundary);
    }
    var el = seen[index];
    return el && el.getAttribute ? U.s(el.getAttribute("data-gb")) : "";
  }

  function groupOf(index) {
    if (aligned()) {
      var scene = sceneAt(index);
      return U.s(scene && scene.group);
    }
    var el = seen[index];
    return el && el.getAttribute ? U.s(el.getAttribute("data-group")) : "";
  }

  // ---------------------------------------------------------------- 状态类

  function paintStates(next) {
    for (var i = 0; i < seen.length; i++) {
      var el = seen[i];
      if (!el || !el.classList) continue;
      var before = next >= 0 && i < next;
      var here = i === next;
      var after = next < 0 || i > next;
      if (el.classList.contains("is-before") !== before) el.classList.toggle("is-before", before);
      if (el.classList.contains("is-active") !== here) el.classList.toggle("is-active", here);
      if (el.classList.contains("is-after") !== after) el.classList.toggle("is-after", after);
    }
  }

  // ---------------------------------------------------------------- 事件

  function emitEnter(element, index) {
    for (var i = 0; i < enterListeners.length; i++) {
      try { enterListeners[i](element, index); } catch (err) { /* 主题自己的错别拖垮舞台 */ }
    }
  }

  function emitPage(info) {
    for (var i = 0; i < pageListeners.length; i++) {
      try { pageListeners[i](info); } catch (err) { /* 主题自己的错别拖垮舞台 */ }
    }
  }

  // 当前屏落到 next：先同步状态类，再广播。既有 onSceneEnter 与新增 onPageChange 同源，
  // 主题只实现旧 API 时行为与改造前一致。
  function activate(next) {
    var prev = active;
    active = next;
    paintStates(next);
    var el = seen[next] || null;
    emitEnter(el, next);
    emitPage({
      from: prev,
      to: next,
      fromEl: prev >= 0 ? seen[prev] || null : null,
      toEl: el,
      direction: prev >= 0 && next < prev ? "prev" : "next",
      done: finish
    });
  }

  function onSceneEnter(fn) {
    if (typeof fn === "function" && enterListeners.indexOf(fn) < 0) enterListeners.push(fn);
  }

  function onPageChange(fn) {
    if (typeof fn === "function" && pageListeners.indexOf(fn) < 0) pageListeners.push(fn);
  }

  function onBeforePageChange(fn) {
    if (typeof fn === 'function' && beforeListeners.indexOf(fn) < 0) beforeListeners.push(fn);
  }

  // ---------------------------------------------------------------- 滚动驱动

  // 按视口 35% 处反查当前屏：已经滚过这条线的最后一屏就是它。
  function track() {
    ticking = false;
    if (!deck || driver !== "scroll") return;
    var line = window.scrollY + window.innerHeight * 0.35;
    var best = -1;
    for (var i = 0; i < seen.length; i++) {
      var el = seen[i];
      if (!el || !el.isConnected) continue;
      if (el.getBoundingClientRect().top + window.scrollY <= line) best = i;
    }
    if (best < 0) return;
    if (best !== active) activate(best);
    rememberReadingAnchor();
  }

  function readingDeck() {
    return deck && document.documentElement.dataset.reportViewport === "deck" && deck.getClientRects().length;
  }

  function rememberReadingAnchor() {
    if (!resizeFrame && readingDeck() && seen[active]) {
      var page = seen[active];
      readingAnchor = {page: page, offset: Math.max(0, -page.getBoundingClientRect().top)};
    }
  }

  function onResize() {
    if (readingDeck() && manifest.motion?.driver === "theme") applyDriver();
    var width = document.documentElement.clientWidth;
    if (!readingDeck() || width === readingWidth || window.visualViewport?.scale > 1) {
      onScroll();
      return;
    }
    readingWidth = width;
    var anchor = readingAnchor || (seen[active] ? {page: seen[active], offset: 0} : null);
    if (resizeFrame || !anchor || !deck.contains(anchor.page)) return;
    resizeFrame = window.requestAnimationFrame(function () {
      resizeFrame = 0;
      if (!readingDeck() || !deck.contains(anchor.page)) return;
      var rect = anchor.page.getBoundingClientRect();
      var offset = Math.min(anchor.offset, Math.max(0, rect.height - window.innerHeight));
      window.scrollTo({top: window.scrollY + rect.top + offset, behavior: "instant"});
      track();
    });
  }

  function onScroll() {
    if (ticking || resizeFrame) return;
    ticking = true;
    window.requestAnimationFrame(track);
  }

  // ---------------------------------------------------------------- 主题驱动

  function wantsReduced() {
    try {
      return !!(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches);
    } catch (err) {
      return false;
    }
  }

  function resolveDriver() {
    var spec = manifest && manifest.motion;
    var want = U.s(spec && spec.driver) || "scroll";
    if (want !== "theme") want = "scroll";
    if (reduced) want = "scroll";                                     // 减弱动效：一律回落到滚动
    if (U.s(layout && layout.viewport) === "flat") want = "scroll";    // 编辑器预览：不接管推进
    if (want === "theme" && readingDeck() && seen[0]?.offsetHeight > window.innerHeight + 2) want = "scroll";
    return want;
  }

  function applyDriver() {
    reduced = wantsReduced();
    driver = resolveDriver();
    stage.driver = driver;
    stage.reducedMotion = reduced;
    if (driver === "theme") attachGestures();
    else {
      detachGestures();
      finish();          // 回落到滚动时别把输入锁留着
    }
  }

  function swallow(event) {
    if (event.cancelable && typeof event.preventDefault === "function") event.preventDefault();
    if (typeof event.stopImmediatePropagation === "function") event.stopImmediatePropagation();
    else if (typeof event.stopPropagation === "function") event.stopPropagation();
  }

  function attachGestures() {
    if (gestures) return;
    gestures = true;
    window.addEventListener("wheel", onWheel, { passive: false, capture: true });
    window.addEventListener("touchstart", onTouchStart, { passive: true, capture: true });
    window.addEventListener("touchmove", onTouchMove, { passive: false, capture: true });
    window.addEventListener("keydown", onKey, true);
  }

  function detachGestures() {
    if (!gestures) return;
    gestures = false;
    window.removeEventListener("wheel", onWheel, { capture: true });
    window.removeEventListener("touchstart", onTouchStart, { capture: true });
    window.removeEventListener("touchmove", onTouchMove, { capture: true });
    window.removeEventListener("keydown", onKey, true);
  }

  function onWheel(event) {
    if (driver !== "theme") return;
    swallow(event);                     // 主题驱动下原生滚动一律由舞台接管
    if (locked) return;                 // 转场中：吞掉，别打断主题
    if (Date.now() < coolUntil) { wheelSum = 0; return; }
    wheelSum += Number(event.deltaY) || 0;
    if (Math.abs(wheelSum) < WHEEL_STEP) return;
    var dir = wheelSum > 0 ? 1 : -1;
    wheelSum = 0;
    goTo(active + dir);
  }

  function onTouchStart(event) {
    if (driver !== "theme") return;
    touchY = event.touches && event.touches[0] ? event.touches[0].clientY : 0;
  }

  function onTouchMove(event) {
    if (driver !== "theme") return;
    swallow(event);
    if (locked || Date.now() < coolUntil) return;
    var y = event.touches && event.touches[0] ? event.touches[0].clientY : touchY;
    var dy = touchY - y;
    if (Math.abs(dy) < TOUCH_STEP) return;
    touchY = y;
    goTo(active + (dy > 0 ? 1 : -1));
  }

  function onKey(event) {
    if (driver !== "theme") return;
    if (event.ctrlKey || event.metaKey || event.altKey) return;
    var key = event.key;
    if (!NAV_KEYS[key]) return;
    swallow(event);
    if (locked || Date.now() < coolUntil) return;
    if (key === "Home") goTo(0);
    else if (key === "End") goTo(seen.length - 1);
    else if (key === "ArrowUp" || key === "PageUp") goTo(active - 1);
    else goTo(active + 1);
  }

  // 契约 §2.2 的兜底：主题不调 done 也得解锁，否则输入永久卡死。
  function durationOf(index) {
    var scene = sceneAt(index) || {};
    var params = (scene.motion && scene.motion.params) || {};
    var value = Number(params.duration);
    if (isFinite(value) && value > 0) return value;
    var root = (layout && layout.motion && layout.motion.params) || {};
    value = Number(root.duration);
    return isFinite(value) && value > 0 ? value : 0;
  }

  function lock() {
    locked = true;
  }

  function finish() {
    if (lockTimer) { window.clearTimeout(lockTimer); lockTimer = 0; }
    if (locked) {
      locked = false;
      coolUntil = Date.now() + COOL_DOWN;
    }
    if (pending >= 0) {
      var next = pending;
      pending = -1;
      window.requestAnimationFrame(function () { goTo(next); });
    }
  }

  function beginTheme(target) {
    if (locked) { pending = target; return; }
    lock();
    lockTimer = window.setTimeout(finish, durationOf(target) + UNLOCK_GRACE);
    activate(target);
  }

  // ---------------------------------------------------------------- 翻页

  function current() {
    return active;
  }

  function goTo(index, options) {
    options = options || {};
    var total = seen.length;
    if (!total) return active;
    var target = Number(index);
    if (!isFinite(target)) return active;
    target = Math.max(0, Math.min(total - 1, Math.round(target)));
    var el = seen[target];
    if (!el) return active;

    var instant = options.instant === undefined ? driver === "theme" || reduced : !!options.instant;
    var top = el.getBoundingClientRect().top + window.scrollY;
    if (target !== active || Math.abs(window.scrollY - top) > 1) beforeListeners.forEach(function(fn) {
      try { fn({from: active, to: target, fromEl: seen[active] || null, toEl: el}); } catch (err) { /* Theme failure must not block navigation. */ }
    });
    if (instant) window.scrollTo(0, top);
    else window.scrollTo({ top: top, behavior: "smooth" });

    if (driver === "theme") {
      if (target !== active) beginTheme(target);
    } else {
      track();          // 滚动事件是异步的，先把状态对齐（track 自己会去重）
    }
    return target;
  }

  // ---------------------------------------------------------------- 跨屏连续性

  function rectOf(el) {
    var r = el.getBoundingClientRect();
    return {
      top: r.top, left: r.left, right: r.right, bottom: r.bottom,
      width: r.width, height: r.height, x: r.left, y: r.top
    };
  }

  /**
   * 建 data-share 索引。同一屏里同一个 key 只允许出现一次 —— 量的是「这一屏的
   * 那个锚点」，两个就无从配对（`shareIn` 只会拿到后一个）。
   *
   * 校验器只能静态扫字面量：`data-share="' + key + '"` 这种拼出来的 key 它不敢判，
   * 所以真正的判重放在这里，跑一次就报。这不是「防注入」级别的检查，是让作者
   * 在自己主题上立刻听见这件事，而不是等到接力珠子飞错位置才回头找。
   */
  function indexShares() {
    shares = Object.create(null);
    for (var i = 0; i < seen.length; i++) {
      var el = seen[i];
      if (!el || typeof el.querySelectorAll !== "function") continue;
      var local = Object.create(null);
      var list = el.querySelectorAll("[data-share]");
      for (var j = 0; j < list.length; j++) {
        var key = U.s(list[j].getAttribute("data-share"));
        if (!key) continue;
        if (local[key]) {
          warn("dup-share:" + i + ":" + key,
            "第 " + (i + 1) + " 屏有多个 data-share=\"" + key + "\"：同一屏里一个 key 只能出现一次，否则无法配对");
          continue;
        }
        local[key] = 1;
        (shares[key] || (shares[key] = [])).push({ el: list[j], index: i });
      }
    }
  }

  function indexSegments() {
    segments = [];
    var seg = -1;
    for (var i = 0; i < seen.length; i++) {
      var boundary = boundaryOf(i);
      var group = groupOf(i);
      var same = i > 0 && boundary !== "start" && boundary !== "cut" && group === groupOf(i - 1);
      if (i === 0 || !same) seg += 1;
      segments[i] = seg;
    }
  }

  function shareIn(key, index) {
    var list = shares[key];
    if (!list) return null;
    for (var i = list.length - 1; i >= 0; i--) {
      if (list[i].index === index) return list[i].el;
    }
    return null;
  }

  /**
   * 同一分段内量同一把 data-share 键的两屏位置。
   * 跨分段（章与章之间）或找不到元素一律返回 null 并 console.warn ——
   * 舞台只给读数，怎么用是主题的事。
   */
  function measureShared(key, options) {
    options = options || {};
    var name = U.s(key);
    if (!name) {
      warn("empty-key", "measureShared 收到空 key");
      return null;
    }
    var to = options.to === undefined ? active : Number(options.to);
    var from = options.from === undefined ? to - 1 : Number(options.from);
    if (!isFinite(from) || !isFinite(to) || from < 0 || to < 0) return null;
    if (from === to) return null;
    if (segments[from] === undefined || segments[to] === undefined) return null;
    if (segments[from] !== segments[to]) {
      warn("cross:" + name,
        "measureShared(" + name + ") 的屏 " + from + " 与屏 " + to + " 不在同一分段，不配对");
      return null;
    }
    var a = shareIn(name, from);
    var b = shareIn(name, to);
    if (!a || !b) {
      warn("miss:" + name,
        "measureShared(" + name + ") 在屏 " + (a ? to : from) + " 上找不到 data-share 元素");
      return null;
    }
    return { fromRect: rectOf(a), toRect: rectOf(b), fromEl: a, toEl: b };
  }

  function mountOverlay() {
    if (overlay && overlay.isConnected) return overlay;
    var host = document.body || document.documentElement;
    if (!host) return null;
    overlay = U.el("div", OVERLAY_CLASS);
    host.appendChild(overlay);
    stage.overlay = overlay;
    return overlay;
  }

  // ---------------------------------------------------------------- 生命周期

  // 主题画完之后调一次：屏按 DOM 里的 data-scene 现取，舞台不记账。
  function settle() {
    seen = deck ? Array.prototype.slice.call(deck.querySelectorAll("[data-scene]")) : [];
    readingWidth = document.documentElement.clientWidth;
    readingAnchor = null;
    active = -1;
    indexShares();
    indexSegments();
    paintStates(-1);
    if (readingDeck() && manifest.motion?.driver === "theme") applyDriver();
    if (driver === "theme") {
      if (seen.length) activate(0);
    } else {
      track();
    }
    return seen.length;
  }

  function fail(message) {
    if (!deck) return;
    U.clear(deck);
    var box = U.el("div", "stage-fail");
    U.add(box, U.el("p", "stage-fail-text", U.s(message) || "这份报告没能画出来"));
    deck.appendChild(box);
  }

  function start() {
    deck = document.getElementById("deck");
    data = window.__REPORT_DATA__ || {};
    manifest = window.__REPORT_TEMPLATE__ || {};
    layout = window.__REPORT_LAYOUT__ || layout;
    plan = window.__REPORT_PLAN__ || null;
    reportId = U.s(data.analysisId);
    stage.deck = deck;
    stage.data = data;
    stage.manifest = manifest;
    stage.layout = layout;
    stage.plan = plan;

    var root = document.documentElement;
    if (root.hasAttribute("data-report-reader")) {
      var page = manifest.page || {};
      root.dataset.reportViewport = layout.viewport === "flat" ? "flat" : "deck";
      if (page.width > 0 && page.height > 0) {
        root.style.setProperty("--report-design-width", page.width + "px");
        root.style.setProperty("--report-design-ratio", String(page.height / page.width));
      }
    }

    applyDriver();
    mountOverlay();

    if (!wired) {
      wired = true;
      window.addEventListener("scroll", onScroll, { passive: true });
      window.addEventListener("resize", onResize, { passive: true });
      try {
        if (window.matchMedia) {
          var mq = window.matchMedia("(prefers-reduced-motion: reduce)");
          if (mq.addEventListener) mq.addEventListener("change", applyDriver);
          else if (mq.addListener) mq.addListener(applyDriver);
        }
      } catch (err) { /* 没有媒体查询事件就算了，方向键那一套仍然可用 */ }
    }

    if (!window.QQ_THEME || typeof window.QQ_THEME.render !== "function") {
      fail("这个主题没有实现 window.QQ_THEME.render");
      return 0;
    }
    try {
      window.QQ_THEME.render(data, manifest, layout);
    } catch (err) {
      fail((err && err.message) || String(err));
      throw err;
    }
    return settle();
  }

  var stage = {
    deck: deck, data: data, manifest: manifest, layout: layout, plan: plan,
    overlay: null, driver: driver, reducedMotion: reduced,
    start: start, scenes: scenes, avatarUrl: avatarUrl,
    onSceneEnter: onSceneEnter, onPageChange: onPageChange, onBeforePageChange: onBeforePageChange,
    settle: settle, fail: fail,
    goTo: goTo, current: current, measureShared: measureShared,
    personalScenes: function(pid){
      var all=(data.personalLayout||{}).scenes||[],ids=(data.personalSceneIds||{})[pid];
      return all.filter(function(sc){return !ids||ids.indexOf(sc.id)!==-1;}).map(function(sc,i){return Object.assign({},sc,{index:i,no:String(i+1).padStart(2,'0')});});
    }
  };

  window.QQ_STAGE = stage;
})();
