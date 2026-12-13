/* 共享工具：DOM 构造 + 数字/单位格式化 + 头像文件名解析。
 * 铁律：整个模板体系里不许出现 innerHTML。所有文本一律走 createTextNode，
 *       因为用户的原话（群名、昵称、梗文本、文件名）会原样进 DOM。
 */
(function () {
  "use strict";

  function s(v) {
    if (v === null || v === undefined) return "";
    if (typeof v === "string") return v;
    if (typeof v === "number" || typeof v === "boolean") return String(v);
    if (Array.isArray(v)) return v.map(s).join(" · ");
    // 对象兜底：优先 text / name，绝不输出 [object Object]
    if (typeof v === "object") return s(v.text || v.name || v.label || "");
    return "";
  }

  function num(v) {
    var n = Number(v);
    if (!isFinite(n)) return "0";
    return n.toLocaleString("zh-CN");
  }

  function mb(v) {
    var n = Number(v);
    if (!isFinite(n) || n <= 0) return "0 MB";
    if (n < 1024) return n.toFixed(1) + " KB";
    if (n < 1024 * 1024) return (n / 1024).toFixed(1) + " KB";
    if (n < 1024 * 1024 * 1024) return (n / 1048576).toFixed(1) + " MB";
    return (n / 1073741824).toFixed(2) + " GB";
  }

  function dur(sec) {
    var n = Number(sec);
    if (!isFinite(n) || n <= 0) return "—";
    if (n < 60) return Math.round(n) + " 秒";
    if (n < 3600) return (n / 60).toFixed(1) + " 分钟";
    return (n / 3600).toFixed(1) + " 小时";
  }

  function max(arr) {
    var m = -Infinity;
    for (var i = 0; i < (arr || []).length; i++) {
      var v = Number(arr[i]);
      if (isFinite(v) && v > m) m = v;
    }
    return m === -Infinity ? 0 : m;
  }

  function argmax(arr) {
    var m = -Infinity, at = 0;
    for (var i = 0; i < (arr || []).length; i++) {
      var v = Number(arr[i]);
      if (isFinite(v) && v > m) { m = v; at = i; }
    }
    return at;
  }

  function sum(arr) {
    var t = 0;
    for (var i = 0; i < (arr || []).length; i++) {
      var v = Number(arr[i]);
      if (isFinite(v)) t += v;
    }
    return t;
  }

  function el(tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (typeof DocumentFragment === "function" && text instanceof DocumentFragment) n.appendChild(text);
    else if (text !== undefined && text !== null) n.appendChild(document.createTextNode(s(text)));
    return n;
  }

  function add(parent, /* ...nodes */) {
    for (var i = 1; i < arguments.length; i++) {
      var c = arguments[i];
      if (!c) continue;
      if (Array.isArray(c)) { add.apply(null, [parent].concat(c)); continue; }
      if (typeof c === "string" || typeof c === "number") {
        parent.appendChild(document.createTextNode(s(c)));
      } else if (c.nodeType) {
        parent.appendChild(c);
      }
    }
    return parent;
  }

  function clear(n) {
    while (n && n.firstChild) n.removeChild(n.firstChild);
    return n;
  }

  function clamp(v, lo, hi) {
    var n = Number(v);
    if (!isFinite(n)) return lo;
    return n < lo ? lo : (n > hi ? hi : n);
  }

  // 颜色：把 #rrggbb 与 alpha 组合成 rgba，供色块/渐变使用
  function alpha(hex, a) {
    var h = s(hex).replace("#", "");
    if (h.length === 3) h = h[0] + h[0] + h[1] + h[1] + h[2] + h[2];
    if (h.length !== 6) return "rgba(255,255,255," + a + ")";
    var r = parseInt(h.slice(0, 2), 16), g = parseInt(h.slice(2, 4), 16), b = parseInt(h.slice(4, 6), 16);
    return "rgba(" + r + "," + g + "," + b + "," + a + ")";
  }

  var iconPaths = {
    left: "M20 12H4m7-7-7 7 7 7",
    right: "M4 12h16m-7-7 7 7-7 7",
    up: "M12 20V4m-7 7 7-7 7 7",
    down: "M12 4v16m-7-7 7 7 7-7",
    "up-right": "M5 19 19 5M5 5h14v14",
    "left-right": "M4 12h16m-12-4-4 4 4 4m8-8 4 4-4 4",
    reply: "M10 5 4 11l6 6m-6-6h10a6 6 0 0 1 6 6v2",
    close: "m5 5 14 14M19 5 5 19"
  };

  function icon(name) {
    if (!Object.prototype.hasOwnProperty.call(iconPaths, name)) throw new Error("未知报告图标：" + name);
    var namespace = "http://www.w3.org/2000/svg";
    var svg = document.createElementNS(namespace, "svg");
    svg.setAttribute("class", "report-icon");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("width", "16");
    svg.setAttribute("height", "16");
    svg.setAttribute("fill", "none");
    svg.setAttribute("stroke", "currentColor");
    svg.setAttribute("stroke-width", "1.8");
    svg.setAttribute("stroke-linecap", "round");
    svg.setAttribute("stroke-linejoin", "round");
    svg.setAttribute("aria-hidden", "true");
    svg.setAttribute("focusable", "false");
    var path = document.createElementNS(namespace, "path");
    path.setAttribute("d", iconPaths[name]);
    svg.appendChild(path);
    return svg;
  }

  function iconText(label, name, leading) {
    var fragment = document.createDocumentFragment();
    if (leading) return add(fragment, icon(name), label ? " " + label : "");
    return add(fragment, label ? label + " " : "", icon(name));
  }

  function reportCredit(attribution) {
    if (!attribution) return null;
    function link(label, url) {
      if (!url) return el("span", "", label);
      var anchor = el("a", "", label);
      anchor.href = url;
      anchor.target = "_blank";
      anchor.rel = "noopener noreferrer";
      return anchor;
    }
    var credit = el("small", "report-credit");
    credit.dataset.reportCredit = "";
    var projectLabel = "由 " + attribution.project.name + " 生成";
    var sharedReader = document.documentElement.hasAttribute("data-report-reader");
    var project = link(sharedReader ? projectLabel : projectLabel + " ↗", attribution.project.url);
    project.dataset.reportCreditProject = "";
    if (sharedReader && attribution.project.url) add(project, " ", icon("up-right"));
    add(credit, project);
    if (attribution.author) {
      var label = attribution.template + " / " + attribution.author.name;
      var author = link(label, attribution.author.url);
      author.className = "report-credit-author";
      author.dataset.reportCreditAuthor = "";
      author.title = label;
      add(credit, " · ", author);
    }
    return credit;
  }

  function groupReportUrl(href) {
    var url = new URL(href || location.href);
    var host = url.hostname;
    if (!['http:', 'https:'].includes(url.protocol) || host === 'localhost' ||
        host.endsWith('.localhost') || host === '[::1]' || host === '0.0.0.0' || /^127\./.test(host)) return '';
    url.hash = '';
    return url.href;
  }

  // A zero limit deliberately means all published, eligible rows.
  function limitItems(items, maximum) {
    return maximum > 0 ? items.slice(0, Math.floor(maximum)) : items;
  }

  function qualifiedItems(items, minimum) {
    return minimum > 0 ? items.filter(function(row){ return Number.isFinite(row.value) && row.value >= minimum; }) : items;
  }

  // Presentation only. Keep all rows available in the reader and never add their counts.
  function phraseHighlights(rows) {
    var groups = new Map(), highlights = [], variants = [];
    var entries = rows.map(function(row) {
      var phrase = String(row.text || row.word || row.label || '').replace(/[\s\p{P}]/gu, '');
      var key = row.value + '/' + row.senders;
      if (!groups.has(key)) groups.set(key, []);
      var peers = groups.get(key);
      var entry = {row: row, phrase: phrase, peers: peers};
      if (phrase && Number.isFinite(row.value)) peers.push(entry);
      return entry;
    });
    entries.forEach(function(entry) {
      var variant = entry.phrase.length >= 2 && entry.peers.some(function(other) {
        return other.phrase.length > entry.phrase.length && other.phrase.includes(entry.phrase);
      });
      (variant ? variants : highlights).push(entry.row);
    });
    return {highlights: highlights, variants: variants};
  }

  function fitPhrases(phrases, width, measure) {
    var selected = [];
    for (var i = 0; i < phrases.length && selected.length < 4; i++) {
      var next = selected.concat(phrases[i]);
      if (selected.length && measure(next.join(' · ')) > width) break;
      selected = next;
    }
    return selected.join(' · ');
  }

  window.QQ_UTIL = {
    s: s, num: num, mb: mb, dur: dur, max: max, argmax: argmax, sum: sum,
    el: el, add: add, clear: clear, clamp: clamp, alpha: alpha,
    icon: icon, iconText: iconText, reportCredit: reportCredit, groupReportUrl: groupReportUrl, limitItems: limitItems, qualifiedItems: qualifiedItems, fitPhrases: fitPhrases, phraseHighlights: phraseHighlights
  };
})();
