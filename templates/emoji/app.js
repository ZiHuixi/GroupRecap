/* 表情年报 · 模板启动器
 * 引擎（_shared/engine.js）负责渲染；这里只做三件事：
 *   1. 把 manifest.json 拿回来（网页版 fetch；单文件版已经内联）
 *   2. 启动引擎
 *   3. 提供「切换主题预设」的按钮（同一份数据，两套推荐取舍）
 */
(function () {
  "use strict";
  var U = window.QQ_UTIL;

  var PRESETS = [
    { id: "emoji", name: "表情优先", note: "表情类块在前、更大" },
    { id: "data", name: "数据优先", note: "说话量、作息、文件在前" }
  ];

  function loadManifest(cb) {
    if (window.__REPORT_TEMPLATE__) return cb(window.__REPORT_TEMPLATE__);
    var xhr = new XMLHttpRequest();
    xhr.open("GET", "./manifest.json", true);
    xhr.onload = function () {
      if (xhr.status >= 200 && xhr.status < 300) {
        try { cb(JSON.parse(xhr.responseText)); }
        catch (e) { fail("manifest.json 不是合法 JSON：" + e.message); }
      } else {
        fail("拿不到 manifest.json（HTTP " + xhr.status + "）");
      }
    };
    xhr.onerror = function () { fail("拿不到 manifest.json（网络错误）"); };
    xhr.send();
  }

  function fail(msg) {
    var box = U.el("div", "boot-error");
    U.add(box, U.el("div", "be-t", "模板启动失败"), U.el("div", "be-row", msg));
    document.body.appendChild(box);
  }

  /* 预设：同一份 manifest，两套屏权重。
   * 数据优先 = 把表情屏压下去、把说话量/作息/文件抬上来。
   * 这只是「推荐方案」的一个变体，用户自己的取舍（plan）永远优先。 */
  function applyPreset(man, preset) {
    if (preset !== "data") return man;
    var copy = JSON.parse(JSON.stringify(man));
    var shift = {
      "overview": 46, "champion": 40, "cats": 54, "heat": 48, "calendar": 40,
      "solo": 34, "bare": 30, "multi": 38, "contagion": 28, "ribbon": 36,
      "talk": 100, "social": 96, "night": 92, "files": 88, "words": 84, "meme": 58, "chain": 80
    };
    copy.layout.forEach(function (sc) {
      if (shift[sc.id] !== undefined) sc.weight = shift[sc.id];
    });
    copy.theme.name = "数据";
    copy.theme.accent = "#4fd1ff";
    copy.theme.accent2 = "#a78bfa";
    copy.theme.paper = "#eef1f6";
    copy.theme.ink = "#05060a";
    copy.theme.motion = 0.5;
    copy.theme.motif = 0.82;
    return copy;
  }

  function addSwitch(man) {
    var bar = U.el("div", "preset-bar");
    PRESETS.forEach(function (p) {
      var b = U.el("button", "preset-btn", p.name);
      b.type = "button";
      b.title = p.note;
      b.setAttribute("aria-pressed", p.id === "emoji" ? "true" : "false");
      if (p.id === "emoji") b.classList.add("on");
      b.addEventListener("click", function () {
        var target = applyPreset(man, p.id);
        window.__REPORT_TEMPLATE__ = target;
        bar.querySelectorAll(".preset-btn").forEach(function (x) {
          x.classList.remove("on");
          x.setAttribute("aria-pressed", "false");
        });
        b.classList.add("on");
        b.setAttribute("aria-pressed", "true");
        window.QQ_ENGINE.reboot(target);
      });
      bar.appendChild(b);
    });
    document.body.appendChild(bar);
  }

  function start(man) {
    window.__REPORT_TEMPLATE__ = man;
    window.QQ_ENGINE.boot();
    addSwitch(man);
  }

  loadManifest(start);
})();
