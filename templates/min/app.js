/* 极简主题的画法：把每一屏画成一列，每块调一次原语，别的什么都不做。 */
(function () {
  "use strict";

  var U = window.QQ_UTIL;
  var P = window.QQ_PRIM;
  var deck = null;
  var theme = {};

  function ctx() {
    var stage = window.QQ_STAGE || {};
    return { avatarUrl: stage.avatarUrl, avatars: {}, accent: theme.accent };
  }

  function primOf(instance) {
    var payload = instance && instance.payload;
    return U.s(payload && payload.prim);
  }

  function drawModule(instance, box) {
    var prim = primOf(instance);
    var make = prim && P ? P[prim] : null;
    var node = typeof make === "function" ? make(instance.payload, ctx()) : null;
    if (!node) return false;
    var holder = U.el("div", "mod");
    holder.setAttribute("data-mod", U.s(instance.module));
    U.add(holder, node);
    box.appendChild(holder);
    return true;
  }

  function drawScene(scene) {
    var box = U.el("section", "scene");
    box.setAttribute("data-scene", U.s(scene.id) || "scene");
    if (scene.tier !== "full") box.classList.add("bg-" + U.s(scene.background && scene.background.module));
    var slots = U.el("div", "slot");
    var modules = Array.isArray(scene.modules) ? scene.modules : [];
    for (var i = 0; i < modules.length; i++) drawModule(modules[i], slots);
    U.add(box, slots);
    return box;
  }

  function render(data, manifest, layout) {
    deck = document.getElementById("deck");
    if (!deck) return;
    theme = (manifest && manifest.theme) || {};
    U.clear(deck);
    var scenes = Array.isArray(layout && layout.scenes) ? layout.scenes : [];
    for (var i = 0; i < scenes.length; i++) U.add(deck, drawScene(scenes[i]));
    var stage = window.QQ_STAGE;
    if (stage && typeof stage.settle === "function") stage.settle();
  }

  function destroy() {
    if (deck) U.clear(deck);
  }

  window.QQ_THEME = { render: render, destroy: destroy };

  if (window.__REPORT_BOOT_MANUAL__ && window.QQ_STAGE) window.QQ_STAGE.start();
})();
