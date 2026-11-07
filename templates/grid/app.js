/* 方格（grid）· 图纸式报告主题
 *
 * 叙事：把一份群报告画成一张张工程图页 —— 每屏是满幅的一格画布，屏头是图签
 * （FIG.编号 + 分组），屏脚是档位注记，内容全是带 1px 描边的方格。
 *
 * 与 ring 刻意不共用一行代码：ring 是暖金圆环、居中窄栏、纵向叙事；这里是冷色
 * 深蓝灰底、青色高亮、满屏切格、等宽数字。两边只共用共享层的三个全局契约：
 * QQ_UTIL（文本与数值）、QQ_PRIM（十二种原语画法）、QQ_STAGE（舞台）。
 *
 * 编辑器依赖的 DOM 约定：
 *   section.sc[data-scene=<场景 id>][data-tier=<full|half|third>][data-m=<动效名>]
 *   .blk[data-mod=<模块 id>]      —— 没有它，编辑器里点不出该模块的齿轮
 *   .sc-bg[data-bg=<背景模块 id>] —— 背景屏的底格
 */

(function mount() {
  'use strict';

  var util = window.QQ_UTIL;
  var prims = window.QQ_PRIM || {};

  // 背景模块开几个槽 —— 与 app/render/layout.py 的 SLOTS 同源（契约 3.3）。
  var TIER_SLOTS = { half: 2, third: 3 };

  // 这一次渲染的全部状态。render 时整个换掉，destroy 时清空。
  var state = null;

  // ================================================================ 读值

  function str(value) {
    if (util && typeof util.s === 'function') return util.s(value);
    return value === null || value === undefined ? '' : String(value);
  }

  function twoDigit(n) {
    return n < 10 ? '0' + n : String(n);
  }

  function make(name, className, content) {
    var node = document.createElement(name);
    if (className) node.className = className;
    if (content !== null && content !== undefined && content !== '') {
      node.appendChild(document.createTextNode(str(content)));
    }
    return node;
  }

  function isPlainObject(value) {
    return !!value && typeof value === 'object' && !Array.isArray(value);
  }

  function blankURL() {
    return '';
  }

  // 模块 id 去掉档位前缀（half-x / third-x → x），好与 full 档同名模块对上。
  function bareName(moduleId) {
    return str(moduleId).replace(/^(?:half|third)-/, '');
  }

  // ================================================================ 读清单

  function specOf(moduleId) {
    var table = (state && state.manifest && state.manifest.modules) || {};
    var entry = table[str(moduleId)];
    return isPlainObject(entry) ? entry : {};
  }

  // 实例 options 覆盖清单 default —— 与 layout.py 的 default_options 同规则。
  function optionsFor(instance) {
    var schema = specOf(instance && instance.module).options;
    schema = isPlainObject(schema) ? schema : {};
    var given = isPlainObject(instance && instance.options) ? instance.options : {};
    var picked = {};
    var keys = Object.keys(schema);
    for (var i = 0; i < keys.length; i += 1) {
      var field = schema[keys[i]];
      field = isPlainObject(field) ? field : {};
      picked[keys[i]] = Object.prototype.hasOwnProperty.call(given, keys[i])
        ? given[keys[i]] : field['default'];
    }
    return picked;
  }

  function payloadOf(instance) {
    var payload = instance && instance.payload;
    return payload && typeof payload === 'object' ? payload : null;
  }

  function sourceItem(instance) {
    var key = str(instance && instance.source);
    if (!key) return null;
    var blocks = (state && state.report && state.report.blocks) || {};
    var items = isPlainObject(blocks.items) ? blocks.items : {};
    var found = items[key];
    return isPlainObject(found) ? found : null;
  }

  function headingFor(instance, picked) {
    var custom = str(picked && (picked.headline || picked.title));
    if (custom) return custom;
    var item = sourceItem(instance);
    return item ? str(item.name) : '';
  }

  // 原语名：优先读数据项上的 prim，退回 payload.prim。
  function kindOf(instance) {
    var item = sourceItem(instance);
    if (item && str(item.prim)) return str(item.prim);
    var payload = payloadOf(instance);
    return payload ? str(payload.prim) : '';
  }

  function drawContext() {
    var report = (state && state.report) || {};
    return {
      avatarUrl: state ? state.avatarUrl : null,
      avatars: isPlainObject(report.avatars) ? report.avatars : {},
      accent: state ? state.accent : ''
    };
  }

  // 把原语画出来的节点包进一个方格。标题来自模块 options 或数据项名字。
  function cell(className, moduleId, title, content) {
    var shell = make('div', 'blk' + (className ? ' ' + className : ''));
    if (moduleId) shell.setAttribute('data-mod', moduleId);
    if (title) shell.appendChild(make('h2', 'blk-h', title));
    if (content) shell.appendChild(content);
    return shell;
  }

  // 通用路子：找原语、调 QQ_PRIM、包方格。画不出就返回 null 交给调用方。
  function primCell(instance, className) {
    var kind = kindOf(instance);
    var painter = prims[kind];
    if (!kind || typeof painter !== 'function') return null;
    var payload = payloadOf(instance);
    if (!payload) return null;
    var drawn = null;
    try {
      drawn = painter(payload, drawContext());
    } catch (err) {
      drawn = null;
    }
    if (!drawn) return null;
    var picked = optionsFor(instance);
    return cell(className || 'blk-' + kind, str(instance.module), headingFor(instance, picked), drawn);
  }

  // ================================================================ 图签：屏头与屏脚

  // 屏头写「FIG.07 / 分组名」，屏脚写场景 id —— 像图纸右下角的图签栏。
  function paintRail(scene, index, total) {
    var rail = make('div', 'sc-rail');
    var no = str(scene && scene.no) || twoDigit(index + 1);
    rail.appendChild(make('span', 'sc-no', 'FIG.' + no));
    var groupName = str(scene && scene.group);
    rail.appendChild(make('span', 'sc-group', groupName ? groupName + ' / ' + total : String(total)));
    return rail;
  }

  function paintFoot(scene) {
    var tier = str(scene && scene.tier) || 'full';
    var label = tier === 'half' ? '双格' : tier === 'third' ? '三格' : '单格';
    var id = str(scene && scene.id);
    return make('div', 'sc-foot', (id ? id + ' · ' : '') + label);
  }

  // ================================================================ 特有画法

  // 开场：把这一页的图号当主视觉，下面铺一行检查项摘要。
  function drawOpening(instance) {
    var picked = optionsFor(instance);
    var shell = cell('blk-open', str(instance.module), '', null);
    shell.appendChild(make('div', 'blk-h', str(picked.gridLabel) || 'FIG.00'));
    var kicker = str(picked.kicker);
    if (kicker) shell.appendChild(make('p', 'blk-kicker', kicker));

    var payload = payloadOf(instance);
    var checks = payload && Array.isArray(payload.checks) ? payload.checks : [];
    if (checks.length) {
      var rows = make('div', 'pr-checks');
      var head = checks.slice(0, 6);
      for (var i = 0; i < head.length; i += 1) {
        var row = head[i] || {};
        var line = make('div', 'pr-check');
        line.appendChild(make('span', 'pr-check-ic', row.ok === false ? '×' : '·'));
        line.appendChild(make('span', 'pr-check-k', str(row.label)));
        line.appendChild(make('span', 'pr-val', str(row.display || row.value)));
        rows.appendChild(line);
      }
      shell.appendChild(rows);
    }
    var note = payload ? str(payload.note) : '';
    if (note) shell.appendChild(make('p', 'pr-note', note));
    return shell;
  }

  // 收尾：一行分割线 + 一句落款。
  function drawClosing(instance) {
    var picked = optionsFor(instance);
    var shell = cell('blk-close', str(instance.module), str(picked.gridLabel) || 'FIG.99', null);
    var kicker = str(picked.kicker);
    if (kicker) shell.appendChild(make('p', 'blk-kicker', kicker));
    var line = str(picked.line);
    if (line) shell.appendChild(make('p', 'blk-line', line));
    shell.appendChild(make('div', 'blk-rule'));
    shell.appendChild(make('p', 'pr-note', '报告到此为止'));
    return shell;
  }

  // 长榜：rank 原语自己就带序号列，这里只按 options.top 截断。
  function drawLadder(instance) {
    var payload = payloadOf(instance);
    if (!payload) return null;
    var rows = payload.rows || payload.items || payload.list;
    if (!Array.isArray(rows) || rows.length === 0) return null;
    var picked = optionsFor(instance);
    var top = Number(picked.top);
    if (!isFinite(top) || top < 1) top = 10;
    var sliced = Object.assign({}, payload, { rows: rows.slice(0, Math.floor(top)) });
    var painter = prims.rank;
    if (typeof painter !== 'function') return null;
    var drawn = painter(sliced, drawContext());
    if (!drawn) return null;
    return cell('blk-rank', str(instance.module), headingFor(instance, picked), drawn);
  }

  var RECIPES = {
    opening: drawOpening,
    closing: drawClosing,
    ladder: drawLadder
  };

  // ================================================================ 模块 -> 方格

  function paintModule(instance) {
    if (!isPlainObject(instance)) return null;
    var moduleId = str(instance.module);
    if (!moduleId) return null;
    var special = RECIPES[bareName(moduleId)];
    if (typeof special === 'function') {
      var made = null;
      try {
        made = special(instance);
      } catch (err) {
        made = null;
      }
      if (made) return made;
    }
    return primCell(instance, '');
  }

  // 空槽：画不出数据时留一个虚线方格，而不是让整屏塌掉。
  function drawEmptySlot(instance) {
    var moduleId = instance && instance.module ? str(instance.module) : '';
    var shell = make('div', 'blk blk-empty');
    if (moduleId) shell.setAttribute('data-mod', moduleId);
    shell.appendChild(document.createTextNode('无数据'));
    return shell;
  }

  // 屏内一块横跨几列（可选契约，缺省 1 列）。只在真给了合法值时才写属性 ——
  // 老报告没有 spans，导出的 HTML 一个字节都不变。
  function spanOf(scene, blockId) {
    var spans = scene && scene.spans;
    if (!spans || typeof spans !== 'object') return 0;
    var value = spans[blockId];
    if (typeof value !== 'number' || value !== Math.floor(value) || value < 2) return 0;
    var cols = Number(scene.columns);
    if (!isFinite(cols) || cols < 2) return 0;
    return value <= cols ? value : 0;
  }

  function bodyOf(scene) {
    var body = make('div', 'sc-body');
    var cols = Number(scene && scene.columns);
    if (isFinite(cols) && cols >= 2 && cols <= 4) {
      body.setAttribute('data-cols', String(Math.floor(cols)));
    }
    return body;
  }

  function placeBlock(body, scene, node) {
    if (node) {
      var moduleId = node.getAttribute('data-mod') || '';
      var span = moduleId ? spanOf(scene, moduleId) : 0;
      if (span > 1) node.setAttribute('data-span', String(span));
      body.appendChild(node);
    }
  }

  // ================================================================ 一屏

  function motionOf(scene) {
    var table = (state && state.manifest && state.manifest.transitions) || {};
    var key = str(scene && scene.transition);
    var name = key ? str(table[key]) : '';
    return name || 'none';
  }

  function buildScene(scene, index, total) {
    if (!isPlainObject(scene)) return null;
    var tier = str(scene.tier);
    if (tier !== 'half' && tier !== 'third') tier = 'full';
    var modules = Array.isArray(scene.modules) ? scene.modules : [];

    var section = make('section', 'sc');
    section.setAttribute('data-scene', str(scene.id) || 'scene-' + twoDigit(index + 1));
    section.setAttribute('data-tier', tier);
    section.setAttribute('data-m', motionOf(scene));
    section.appendChild(paintRail(scene, index, total));

    var body = bodyOf(scene);

    if (tier === 'full') {
      // 单格屏：整屏只有一个模块，它就是主体，画不出就整屏不要。
      var only = modules.length ? paintModule(modules[0]) : null;
      if (!only) return null;
      placeBlock(body, scene, only);
    } else {
      // 背景屏：先画底（data-bg），再在槽里铺内容模块。
      var background = isPlainObject(scene.background) ? scene.background : {};
      var frame = make('div', 'sc-bg');
      frame.setAttribute('data-bg', str(background.module) || 'bg');
      var bgPicked = optionsFor({ module: background.module, options: background.options });
      var head = str(bgPicked.headline);
      if (head) frame.appendChild(make('p', 'bg-head', head));

      var slots = make('div', 'bg-slots');
      var count = TIER_SLOTS[tier] || 1;
      for (var i = 0; i < count; i += 1) {
        var instance = modules[i];
        var node = instance ? paintModule(instance) : null;
        placeBlock(slots, scene, node || drawEmptySlot(instance));
      }
      frame.appendChild(slots);
      body.appendChild(frame);
    }

    section.appendChild(body);
    section.appendChild(paintFoot(scene));
    return section;
  }

  // ================================================================ 右侧刻度尺

  var meterBar = null;

  // 一根 3px 的竖尺，滚到第几屏就填到几分之几。
  function paintMeter(index, total) {
    if (!meterBar) return;
    var share = total > 0 ? (index + 1) / total : 0;
    share = share < 0 ? 0 : share > 1 ? 1 : share;
    meterBar.style.height = Math.round(share * 1000) / 10 + '%';
  }

  function buildMeter() {
    var meter = document.getElementById('meter');
    if (!meter) return;
    while (meter.firstChild) meter.removeChild(meter.firstChild);
    meterBar = make('span', 'meter-bar');
    meter.appendChild(meterBar);
  }

  // ================================================================ 视口观察

  // 只管「进没进过视口」，具体动画全在 CSS 里。
  var watcher = null;

  function dismountObserver() {
    if (watcher && typeof watcher.disconnect === 'function') watcher.disconnect();
    watcher = null;
  }

  function arm(sections) {
    dismountObserver();
    if (!sections.length) return;
    if (typeof IntersectionObserver !== 'function') {
      // 没有 observer 的浏览器：直接全部点亮，绝不让内容停在 opacity:0。
      for (var j = 0; j < sections.length; j += 1) sections[j].classList.add('is-in');
      return;
    }
    watcher = new IntersectionObserver(function (batch) {
      for (var k = 0; k < batch.length; k += 1) {
        if (batch[k].isIntersecting) batch[k].target.classList.add('is-in');
      }
    }, { threshold: 0.22, rootMargin: '0px 0px -8% 0px' });
    for (var i = 0; i < sections.length; i += 1) watcher.observe(sections[i]);
  }

  // ================================================================ 主题色

  // manifest.theme 的四个色写进 CSS 变量 —— 主题自身的布局色都在 style.css 里，
  // 只有这四个是「跟着主题清单走」的。
  function applyPalette() {
    var theme = (state && state.manifest && state.manifest.theme) || {};
    var scope = document.documentElement;
    if (!scope || !scope.style || typeof scope.style.setProperty !== 'function') return;
    var palette = [
      ['--accent', theme.accent],
      ['--accent2', theme.accent2],
      ['--paper', theme.paper],
      ['--ink', theme.ink]
    ];
    for (var i = 0; i < palette.length; i += 1) {
      var value = str(palette[i][1]);
      if (value) scope.style.setProperty(palette[i][0], value);
    }
  }

  // ================================================================ 入口

  function render(reportArg, manifestArg, layoutArg) {
    var bridge = window.QQ_STAGE || {};

    state = {};
    state.report = isPlainObject(reportArg) ? reportArg : {};
    state.manifest = isPlainObject(manifestArg) ? manifestArg : {};
    state.layout = isPlainObject(layoutArg) ? layoutArg : {};
    state.accent = str((state.manifest.theme || {}).accent) || '#2fe0c8';
    state.avatarUrl = typeof bridge.avatarUrl === 'function' ? bridge.avatarUrl : blankURL;
    state.total = 0;

    applyPalette();

    var deck = document.getElementById('deck');
    if (!deck) return 0;
    while (deck.firstChild) deck.removeChild(deck.firstChild);
    dismountObserver();

    var scenes = Array.isArray(state.layout.scenes) ? state.layout.scenes : [];
    var panels = [];
    for (var i = 0; i < scenes.length; i += 1) {
      var section = buildScene(scenes[i], i, scenes.length);
      if (!section) continue;
      deck.appendChild(section);
      panels.push(section);
    }

    buildMeter();

    if (panels.length === 0) {
      // 一屏都画不出：给一句人话，别留一张白页。
      var empty = make('section', 'sc sc-empty');
      empty.appendChild(make('p', 'empty-text', '这份报告没有可呈现的数据'));
      deck.appendChild(empty);
      paintMeter(0, 1);
      return 0;
    }

    state.total = panels.length;
    arm(panels);

    // 刻度尺跟着共享层的「当前屏」走，主题不自己再算一遍滚动位置。
    if (typeof bridge.onSceneEnter === 'function') {
      bridge.onSceneEnter(function (el, index) {
        paintMeter(index, panels.length);
      });
    }
    paintMeter(0, panels.length);
    return panels.length;
  }

  function teardown() {
    dismountObserver();
    meterBar = null;
    state = null;
  }

  window.QQ_THEME = { render: render, destroy: teardown };

  // 后端把启动块换成真正的启动块之后，这一段自己把主题挂上去。
  if (window.__REPORT_BOOT_MANUAL__ === true) {
    if (window.QQ_STAGE && typeof window.QQ_STAGE.start === 'function') {
      window.QQ_STAGE.start();
    }
  }
})();
