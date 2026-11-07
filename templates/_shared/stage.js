/* 舞台：把后端算好的版式树、数据、头像地址交给主题，别的什么都不做。
 * 契约见 docs/THEME-CONTRACT.md §4。这里不许出现任何「长什么样」的决定 ——
 * 没有版头、没有标题、没有屏号、没有排序、没有空屏过滤、没有原语调用。
 * 主题的 index.html 加载顺序：util.js -> primitives.js -> stage.js ->
 * data.js -> layout.js -> 启动块 -> app.js（启动块设好 __REPORT_TEMPLATE__）。
 */
(function () {
  "use strict";

  var U = window.QQ_UTIL;
  var DATA_URL = /^data:/;

  var deck = null;
  var data = {};
  var manifest = {};
  var layout = { scenes: [], transition: "", mode: "default", theme: "", issues: [] };
  var plan = null;
  var reportId = "";
  var listeners = [];
  var seen = [];
  var ticking = false;
  var active = -1;

  // 头像三种值：data URI（单文件版已内联）/ 裸 uin（接口档现取）/ 文件名（走候选包）
  function avatarUrl(who) {
    var key = U.s(who);
    if (!key) return "";
    var value = U.s((data.avatars || {})[key]) || key;
    if (DATA_URL.test(value)) return value;
    if (!reportId) return "";
    return "/api/avatar/" + reportId + "/" + encodeURIComponent(value);
  }

  function scenes() {
    return Array.isArray(layout.scenes) ? layout.scenes : [];
  }

  function fire(element, index) {
    for (var i = 0; i < listeners.length; i++) {
      try { listeners[i](element, index); } catch (err) { /* 主题自己的错别拖垮舞台 */ }
    }
  }

  // 按视口 35% 处反查当前屏：已经滚过这条线的最后一屏就是它。
  function track() {
    ticking = false;
    if (!deck) return;
    var line = window.scrollY + window.innerHeight * 0.35;
    var best = -1;
    for (var i = 0; i < seen.length; i++) {
      var el = seen[i];
      if (!el || !el.isConnected) continue;
      if (el.getBoundingClientRect().top + window.scrollY <= line) best = i;
    }
    if (best === active || best < 0) return;
    active = best;
    fire(seen[best], best);
  }

  function onScroll() {
    if (ticking) return;
    ticking = true;
    window.requestAnimationFrame(track);
  }

  function onSceneEnter(fn) {
    if (typeof fn === "function" && listeners.indexOf(fn) < 0) listeners.push(fn);
  }

  // 主题画完之后调一次：屏按 DOM 里的 data-scene 现取，舞台不记账。
  function settle() {
    seen = deck ? Array.prototype.slice.call(deck.querySelectorAll("[data-scene]")) : [];
    active = -1;
    track();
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
    reportId = U.s(data.report_id);
    stage.deck = deck;
    stage.data = data;
    stage.manifest = manifest;
    stage.layout = layout;
    stage.plan = plan;
    window.addEventListener("scroll", onScroll, { passive: true });
    window.addEventListener("resize", onScroll, { passive: true });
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
    start: start, scenes: scenes, avatarUrl: avatarUrl,
    onSceneEnter: onSceneEnter, settle: settle, fail: fail
  };

  window.QQ_STAGE = stage;
})();
