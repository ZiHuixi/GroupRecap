(function () {
  'use strict';

  const { el, add, clear, reportCredit, iconText } = window.QQ_UTIL;
  const stories = window.EMOJI_STORIES;
  const stage = window.QQ_STAGE;
  const number = new Intl.NumberFormat('zh-CN');
  const privacy = data => !(data.privacy?.hide || []).includes('personal_entry');
  let data;
  let manifest;
  let groupLayout;
  let selectedMember = '';
  let resultBands = [];
  const readerRequests = new Map();

  const groupMetrics = {
    volume: ['msg.count::main', '发言数'],
    ranking: ['msg.count::main', '发言数'],
    hours: ['time.hour::personal', '最活跃一小时', '峰值条数'],
    stickers: ['pack.top::personal', '最常用表情包'],
    cloud: ['word.habit::main', '常用特色词'],
    'long-memes': ['meme.hot::personal', '常用表达'],
    repeat: ['meme.repeat::personal', '复读', '起头段数排名'],
    names: ['person.rename::main', '留过的名字数'],
    habits: ['word.habit::main', '常用特色词'],
    pairs: ['rel.closest::personal', '互动次数最多的对象'],
    inventory: ['pack.people::main', '表情包种类'],
    actions: ['rel.interact::personal', '平台动作搭档'],
    calendar: ['life.curve::personal', '最活跃的一天', '峰值条数'],
    memes: ['meme.hot::personal', '常用表达', '命中次数'],
    newcomers: ['life.newcomers::people', '入群后发言'],
    map: ['play.mbti::main', '聊天行为标签'],
    surge: ['topic.surge::personal', '单日突增词', '峰值次数'],
    numeric: ['meme.numeric::personal', '常用数字表达', '出现次数'],
    replies: ['social.replySent::main', '发出引用'],
    lengths: ['msg.avgChars::main', '平均消息字数'],
    voice: ['media.voiceLength::main', '语音总时长'],
    shared: ['pack.spread::personal', '先用后被跟用的图'],
    links: ['social.linkCount::main', '带链接的消息'],
    shares: ['share.miniApp::personal', '常发小程序'],
    videofeed: ['share.videoFeed::personal', '常发视频号'],
    faces: ['face.top::personal', '常用自带表情', '使用次数'],
    longreads: ['rec.longest::personal', '单条最长消息'],
    oldreplies: ['hist.necro::personal', '最久引用间隔', '相隔时长'],
    forward: ['social.forward::main', '合并转发次数'],
    wallet: ['play.wallet::main', '红包与转账'],
    gatherings: ['play.solitaire::main', '群接龙']
  };
  const coreStories = new Set(['volume', 'hours', 'ranking', 'pairs']);
  const resultStates = {
    insufficient: '样本还不够', not_applicable: '这一项暂不适用',
    not_computed: '这一项尚未计算', no_result: '这次没有留下记录',
    missing: '这次没有留下记录', failed: '这一项未能算出结果',
    disabled: '这一项未启用', suppressed: '本报告未公开这项结果'
  };

  const emoji = stories.icon;

  function button(text, action, className = 'story-action') {
    const control = el('button', className, text);
    control.type = 'button';
    control.onclick = action;
    return control;
  }

  function heading(title, label) {
    const header = el('header', 'story-heading');
    const copy = el('div', 'heading-copy');
    add(copy, el('p', 'section-label', label), el('h2', '', title));
    add(header, copy);
    return header;
  }

  function contextName(pid) {
    return data.roster?.find(person => String(person.pid) === String(pid))?.name || '群友';
  }

  function sourcePerson(source, pid) {
    if (!source) return null;
    return data.reader?.outputs?.[source]?.rows?.[pid] || null;
  }

  function rankText(row) {
    return !row?.state && Number.isFinite(row?.rank) && Number.isFinite(row?.of)
      ? `全群第 ${row.rank} 名 / ${row.of} 人` : '';
  }

  function expressionReading(phrases, personal, pid) {
    const ownTop = new Map((personal?.top || []).map(entry => [entry.text, entry.count]));
    if (!personal?.state && personal?.text && Number.isFinite(personal.value)) {
      ownTop.set(personal.text, personal.value);
    }
    let best = null;
    for (const phrase of phrases) {
      const sample = phrase.senderSamples?.find(sender => String(sender.pid) === String(pid));
      const count = sample?.count ?? ownTop.get(phrase.text);
      if (Number.isFinite(count) && count > (best?.count || 0)) best = { text: phrase.text, count };
    }
    if (!best) {
      if (personal?.state) return personal;
      return { display: '本页未收录使用记录' };
    }
    return { display: best.text, caption: `用过 ${number.format(best.count)} 次` };
  }

  function resultBand(metric, readRow) {
    if (!privacy(data) || !data.roster?.length || !metric) return null;
    const node = el('aside', 'item-personal-result');
    let [source, label, rankLabel] = metric;
    function paint() {
      clear(node);
      const projection = data.reader?.outputs?.[source];
      node.hidden = !projection;
      if (!projection) return;
      const who = data.roster.find(person => person.pid === selectedMember);
      const topicLabel = who ? '我的' + label : '我的这一项 · ' + label;
      const topic = el('span', 'item-result-topic', topicLabel);
      topic.title = topicLabel;
      if (!who) {
        add(node, topic, button(iconText('找到我', 'up-right'), event => pickMember(true, event.currentTarget), 'item-result-action'));
        return;
      }
      const personal = projection.rows?.[who.pid];
      const row = readRow ? readRow(personal, who.pid) : personal;
      const state = row?.state || (row ? '' : projection.status === 'ok' ? 'no_result' : projection.status);
      const result = el('div', 'item-result-reading');
      const rank = rankText(row);
      const value = state ? resultStates[state] || row?.display || '暂无结果' : stories.display(row);
      const repeatReading = !state && source === 'meme.repeat::personal';
      const valueLabel = el('strong', repeatReading ? 'item-result-repeat' : '',
        repeatReading ? String(value).replace(/；\s*/g, '\n') : value);
      valueLabel.title = value;
      const rankLabelText = rank ? (rankLabel ? rankLabel + ' · ' : '') + rank : '';
      const subtitle = row?.caption || rank;
      const subtitleNode = subtitle ? el('small', '', subtitle) : null;
      if (subtitleNode) subtitleNode.title = rankLabelText || subtitle;
      add(result, valueLabel, subtitleNode);
      const identity = el('div', 'item-result-identity');
      const member = stories.named(who.pid, who.name);
      member.title = who.name;
      add(identity, topic, member);
      add(node, identity, result, button('换个人', event => pickMember(true, event.currentTarget), 'item-result-action'));
    }
    resultBands.push(paint);
    paint();
    return { node, select(metric) {
      [source, label, rankLabel] = metric || [];
      paint();
    } };
  }

  function moduleNode(instance, layout) {
    const spec = manifest.modules[instance.module];
    const kind = spec.renderer;
    const box = el('article', 'story');
    box.dataset.mod = instance.module;

    if (spec.scope === 'person') {
      box.classList.add('pop-spread', 'electric-poster');
      const content = el('div', 'personal-content');
      renderPerson(content, instance, kind.slice(3), layout.member);
      add(box, content);
      return { box };
    }
    const metric = kind === 'surge' && instance.source === 'topic.cooccur::main'
      ? ['topic.cooccur::personal', '词语共现', '同条次数'] : groupMetrics[kind];
    const phrases = kind === 'long-memes' ? stories.reportExpressions(instance.payload, data, instance.ops) : null;
    const readRow = phrases && ((personal, pid) => expressionReading(phrases, personal, pid));
    const personalResult = resultBand(metric, readRow);
    switch (kind) {
      case 'cover':
        cover(box, instance, data.group || {});
        break;
      case 'volume':
        volume(box, instance);
        break;
      case 'hours':
        hours(box, instance);
        break;
      case 'ranking':
        ranking(box, instance);
        break;
      case 'pairs':
        pairs(box, instance);
        break;
      case 'ending':
        stories.draw(box, instance, kind, data, {
          openPerson: privacy(data) ? openSelf : null, personalResult
        });
        break;
      default:
        stories.draw(box, instance, kind, data, { personalResult, phrases });
    }
    if (coreStories.has(kind)) {
      box.classList.add('electric-poster', 'poster-core');
      const copy = stories.editorial(instance, kind);
      const head = box.querySelector('header');
      if (head && copy) head.after(copy);
    }
    return { box, result: personalResult?.node };
  }

  const personMeta = {
    identity: '个人名片', gallery: '常用表情包', expressions: '你的高频词', rhythm: '作息曲线',
    connections: '最常互动', lengths: '每条消息字数', repetition: '复读现场', records: '原文记录',
    extras: '群聊小账本', closing: '个人纪念卡'
  };

  function buildMountainChart(values, labels, { peakIndex, showBands = false, onSelect }) {
    const NS = 'http://www.w3.org/2000/svg';
    const svgEl = (tag, attrs = {}) => {
      const n = document.createElementNS(NS, tag);
      for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, String(v));
      return n;
    };
    const n = values.length;
    const maxVal = Math.max(1, ...values);
    const W = 320;
    const H = 250;
    const padL = 12;
    const padR = 12;
    const padT = 36;
    const padB = 26;
    const pw = W - padL - padR;
    const ph = H - padT - padB;
    const baseY = padT + ph;
    const pts = values.map((v, i) => [
      n > 1 ? padL + (i / (n - 1)) * pw : padL + pw / 2,
      padT + ph - (Math.max(0, v) / maxVal) * ph
    ]);

    let lineD = `M ${pts[0][0].toFixed(1)} ${pts[0][1].toFixed(1)}`;
    for (let i = 0; i < pts.length - 1; i++) {
      const p0 = i > 0 ? pts[i - 1] : pts[i];
      const p1 = pts[i];
      const p2 = pts[i + 1];
      const p3 = i + 2 < pts.length ? pts[i + 2] : pts[i + 1];
      const minY = Math.min(p1[1], p2[1]);
      const maxY = Math.max(p1[1], p2[1]);
      const cp1x = p1[0] + (p2[0] - p0[0]) / 6;
      const cp1y = Math.min(maxY, Math.max(minY, p1[1] + (p2[1] - p0[1]) / 6));
      const cp2x = p2[0] - (p3[0] - p1[0]) / 6;
      const cp2y = Math.min(maxY, Math.max(minY, p2[1] - (p3[1] - p1[1]) / 6));
      lineD += ` C ${cp1x.toFixed(1)} ${cp1y.toFixed(1)}, ${cp2x.toFixed(1)} ${cp2y.toFixed(1)}, ${p2[0].toFixed(1)} ${p2[1].toFixed(1)}`;
    }
    const areaD = n > 1
      ? `${lineD} L ${pts[n - 1][0].toFixed(1)} ${baseY.toFixed(1)} L ${pts[0][0].toFixed(1)} ${baseY.toFixed(1)} Z`
      : `M ${padL} ${baseY} L ${W - padR} ${baseY} Z`;

    const patId = 'popDots-' + Math.random().toString(36).slice(2, 8);
    const svg = svgEl('svg', {
      viewBox: `0 0 ${W} ${H}`, preserveAspectRatio: 'none', class: 'mountain-svg', 'aria-hidden': 'true'
    });
    const defs = svgEl('defs');
    const pat = svgEl('pattern', { id: patId, width: 8, height: 8, patternUnits: 'userSpaceOnUse' });
    pat.appendChild(svgEl('circle', { cx: 2, cy: 2, r: 1.15, fill: 'rgba(20,20,20,0.14)' }));
    defs.appendChild(pat);
    svg.appendChild(defs);

    if (showBands) {
      const bw = pw / 4;
      ['#edf6ff', '#fffdf6', '#fff7e0', '#ffebd8'].forEach((fill, idx) => {
        svg.appendChild(svgEl('rect', { x: (padL + bw * idx).toFixed(1), y: padT, width: bw.toFixed(1), height: ph, fill }));
      });
    } else {
      svg.appendChild(svgEl('rect', { x: padL, y: padT, width: pw, height: ph, fill: '#fffcf2' }));
    }

    [0.25, 0.5, 0.75].forEach(f => {
      const gy = (padT + ph * f).toFixed(1);
      svg.appendChild(svgEl('line', {
        x1: padL, y1: gy, x2: W - padR, y2: gy,
        stroke: 'rgba(20,20,20,0.12)', 'stroke-width': 1, 'stroke-dasharray': '3 3'
      }));
    });

    svg.appendChild(svgEl('path', { d: areaD, fill: '#ffd43b' }));
    svg.appendChild(svgEl('path', { d: areaD, fill: `url(#${patId})` }));
    svg.appendChild(svgEl('path', {
      d: lineD, fill: 'none', stroke: '#141414',
      'stroke-width': 3.2, 'stroke-linecap': 'round', 'stroke-linejoin': 'round'
    }));
    svg.appendChild(svgEl('line', {
      x1: padL, y1: baseY, x2: W - padR, y2: baseY,
      stroke: '#141414', 'stroke-width': 2.5
    }));

    const guide = svgEl('line', {
      x1: 0, y1: padT, x2: 0, y2: baseY,
      stroke: '#e0203a', 'stroke-width': 2, 'stroke-dasharray': '3 3'
    });
    svg.appendChild(guide);

    const stageWrap = el('div', 'mountain-stage');
    const labelsLayer = el('div', 'mountain-labels');
    labelsLayer.setAttribute('aria-hidden', 'true');
    const dot = el('span', 'mountain-dot');
    const tag = el('span', 'mountain-tag');
    add(labelsLayer, dot, tag);

    const tickIndices = n === 24
      ? [0, 6, 12, 18, 23]
      : n <= 7
        ? Array.from({ length: n }, (_, i) => i)
        : [0, Math.floor((n - 1) / 3), Math.floor((n - 1) * 2 / 3), n - 1];
    tickIndices.forEach(idx => {
      const tx = pts[idx][0];
      const raw = String(labels[idx] ?? idx);
      const m = /^([0-9]{1,2})\s*点$/.exec(raw);
      const short = m ? m[1].padStart(2, '0') + 'h' : /^\d{4}-\d{2}$/.test(raw) ? raw.slice(2).replace('-', '/') : raw.slice(0, 6);
      const edge = n === 1 ? '' : idx === 0 ? ' is-first' : idx === n - 1 ? ' is-last' : '';
      const tick = el('span', 'mountain-tick' + edge, short);
      tick.style.left = tx / W * 100 + '%';
      add(labelsLayer, tick);
    });

    const hitGrid = el('div', 'mountain-hits');
    hitGrid.setAttribute('role', 'group');
    hitGrid.setAttribute('aria-label', '选择时段');
    hitGrid.style.inset = [padT / H, padR / W, padB / H, padL / W]
      .map(fraction => fraction * 100 + '%').join(' ');
    hitGrid.style.gridTemplateColumns = values.map((_, i) =>
      n > 1 && (i === 0 || i === n - 1) ? '.5fr' : '1fr'
    ).join(' ');
    const controls = values.map((val, i) => {
      const raw = String(labels[i] ?? i + 1);
      const ctrl = button('', () => update(i, true), 'mountain-hit');
      ctrl.setAttribute('aria-label', raw + '，' + number.format(val) + ' 条');
      ctrl.title = ctrl.getAttribute('aria-label');
      ctrl.onkeydown = event => {
        if (event.key !== 'ArrowLeft' && event.key !== 'ArrowRight') return;
        event.preventDefault();
        const selected = update(i + (event.key === 'ArrowLeft' ? -1 : 1), true);
        controls[selected].focus({ preventScroll: true });
      };
      add(hitGrid, ctrl);
      return ctrl;
    });

    function update(idx, animate) {
      const safe = Math.max(0, Math.min(n - 1, idx));
      const [px, py] = pts[safe];
      guide.setAttribute('x1', px.toFixed(1));
      guide.setAttribute('x2', px.toFixed(1));
      guide.setAttribute('y1', py.toFixed(1));
      dot.style.left = px / W * 100 + '%';
      dot.style.top = py / H * 100 + '%';
      const raw = String(labels[safe] ?? safe);
      const m = /^([0-9]{1,2})\s*点$/.exec(raw);
      const caption = (m ? m[1].padStart(2, '0') + 'h' : raw.slice(0, 7)) + ' · ' + number.format(values[safe]);
      if (showBands) stories.reading(tag, caption);
      else tag.textContent = caption;
      tag.style.left = Math.min(82, Math.max(18, px / W * 100)) + '%';
      controls.forEach((control, j) => {
        control.setAttribute('aria-pressed', String(j === safe));
        control.tabIndex = j === safe ? 0 : -1;
      });
      if (onSelect) onSelect(safe, animate);
      return safe;
    }

    add(stageWrap, svg, hitGrid, labelsLayer);
    update(peakIndex >= 0 ? peakIndex : 0, false);
    return stageWrap;
  }

  function renderPerson(box, instance, kind, pid) {
    const output = key => instance.inputs?.[key]?.personalSource;
    const row = key => sourcePerson(output(key), pid);
    const read = key => stories.display(row(key));
    const personalImages = new Set((data.media?.personal?.[pid] || []).map(item => item.md5));
    const name = contextName(pid);
    const title = instance.options.title || instance.name;
    const content = el('section', 'personal-sheet');
    const head = el('header', 'electric-heading poster-header');
    add(head, stories.headerRail(personMeta[kind] || '个人回顾', kind !== 'identity' ? stories.named(pid, name) : null),
      el('h2', '', title));
    add(box, head, stories.editorial(instance, 'my-' + kind, pid), content);

    const spaced = text => typeof text === 'string' ? text.replace(/(\d)(人|天|条|次|段|字)/g, '$1 $2') : text;
    function noPersonalData(message, art) {
      const card = el('section', 'personal-data-empty');
      add(card, el('p', '', message), emoji(art, 'personal-data-empty-art'));
      add(content, card);
    }

    function activeDaysReading(record, fallback, showRate = false) {
      const hasDays = !record?.state && Number.isFinite(record?.days);
      const main = el('strong', 'personal-active-days', hasDays ? stories.fmt(record.days) + ' 天' : spaced(fallback));
      if (hasDays && Number.isFinite(record.span) && record.span > 0) {
        let context = ' / ' + stories.fmt(record.span) + ' 天';
        if (showRate) context += ' / ' + (record.days / record.span * 100).toFixed(1) + '%';
        add(main, el('span', 'personal-active-days-context', context));
      }
      return main;
    }

    function personalFacts(target, titleText, entries, className = '') {
      const shown = entries.filter(([, value]) => value != null && value !== '' && value !== '—');
      if (!shown.length) return;
      const panel = el('section', 'personal-fact-panel ' + className);
      const values = el('dl');
      for (const [label, value, hint] of shown) {
        const cell = el('div');
        const reading = el('dd', '', spaced(value));
        reading.title = reading.textContent;
        add(cell, el('dt', '', label), reading, hint ? el('small', '', hint) : null);
        add(values, cell);
      }
      add(panel, titleText ? el('h3', '', titleText) : null, values);
      add(target, panel);
      return panel;
    }

    function tags(target, values) {
      const strip = el('div', 'story-tags');
      values.filter(Boolean).slice(0, 6).forEach(value => {
        const chip = el('span', '', value);
        chip.title = value;
        add(strip, chip);
      });
      if (strip.children.length) add(target, strip);
    }

    function galleryStage(art) {
      const stage = el('div', 'personal-gallery-hero');
      const mount = el('div', 'personal-photo-mount');
      const caption = el('div', 'personal-gallery-caption');
      const copy = el('div', 'personal-gallery-caption-copy');
      const label = el('span', 'personal-photo-index');
      const reading = el('output', 'personal-photo-readout');
      reading.setAttribute('aria-live', 'polite');
      const meta = el('span', 'personal-photo-side-label');
      add(copy, label, reading, meta);
      add(caption, copy, emoji(art, 'gallery-edge-reaction'));
      add(stage, mount, caption);
      return { stage, mount, label, reading, meta };
    }

    async function loadPicture(item, rank, urls) {
      const image = el('img');
      image.referrerPolicy = 'no-referrer';
      for (const url of urls) {
        image.src = url;
        try {
          await image.decode();
          return { item, rank, image };
        } catch {
          // Try the next source before dropping this print from the gallery.
        }
      }
      return null;
    }

    function pictures(target, record, prints) {
      const { stage, mount, label, reading, meta } = galleryStage('popcorn');
      const pictureFrame = (image, caption) => {
        const print = image.cloneNode(false);
        print.alt = caption;
        return add(el('div', 'story-image'), print);
      };
      const wall = el('div', 'personal-photo-wall');
      const tiles = [];
      function show(index) {
        const { item, rank, image } = prints[index];
        clear(mount);
        add(mount, pictureFrame(image, '常用表情包 ' + rank));
        label.textContent = '表情包 #' + String(rank).padStart(2, '0');
        reading.textContent = stories.fmt(item.count) + ' 次';
        tiles.forEach((tile, i) => tile.setAttribute('aria-pressed', String(index === i)));
        window.QQ_POP_MOTION.refresh(mount);
        window.QQ_POP_MOTION.refresh(reading);
      }
      meta.textContent = Number.isFinite(record.total) ? '本期共发 ' + stories.fmt(record.total) + ' 次' : '';
      prints.forEach(({ item, rank, image }, i) => {
        const count = stories.fmt(item.count) + ' 次';
        const tile = button('', () => show(i), 'gallery-chip');
        tile.setAttribute('aria-label', '查看第 ' + rank + ' 款表情包，' + count);
        add(tile, pictureFrame(image, ''), el('small', '', count));
        tiles.push(tile);
        add(wall, tile);
      });
      add(target, stage, prints.length > 1 ? wall : null);
      show(0);
    }

    function expressionFeature(target, choices, type, total, collection = '') {
      const builtin = Boolean(collection);
      const assetCollection = collection || '';
      const { stage, mount, label, reading, meta } = galleryStage(builtin ? 'shush' : 'laugh');
      const track = el('span', 'personal-glyph-usage-track');
      const fill = el('i');
      track.setAttribute('aria-hidden', 'true');
      add(track, fill);
      const share = el('div', 'personal-glyph-usage');
      const percent = el('strong');
      add(share, el('span', '', '这款占该类使用次数'), percent, track);
      const wall = el('div', 'personal-photo-wall');
      const tiles = [];
      const glyphView = item => {
        const art = el('div', 'story-image personal-glyph-mat');
        const key = String(item.label).replace(/^\//, '');
        const url = assetCollection && window.REPORT_SHARED_ASSETS.image(assetCollection, item.faceId || key);
        if (url) {
          const symbol = el('img', 'personal-expression-symbol');
          symbol.src = url;
          symbol.alt = key;
          add(art, symbol);
        } else {
          add(art, el('span', 'personal-expression-symbol' + (builtin ? ' personal-glyph-label' : ''), key));
        }
        return art;
      };
      function show(index) {
        const item = choices[index];
        clear(mount);
        add(mount, glyphView(item));
        label.textContent = choices.length > 1 ? type + ' #' + String(index + 1).padStart(2, '0') : '常用 ' + type;
        reading.textContent = stories.fmt(item.count) + ' 次';
        meta.textContent = builtin ? String(item.label).replace(/^\//, '') : Number.isFinite(total) ? '本期共用 ' + stories.fmt(total) + ' 次' : '';
        tiles.forEach((tile, i) => tile.setAttribute('aria-pressed', String(index === i)));
        if (total > 0 && item.count <= total) {
          const fraction = (item.count / total * 100).toFixed(1) + '%';
          percent.textContent = fraction;
          fill.style.width = fraction;
          share.hidden = false;
        } else share.hidden = true;
        window.QQ_POP_MOTION.refresh(mount);
        window.QQ_POP_MOTION.refresh(reading);
        window.QQ_POP_MOTION.refresh(share);
      }
      choices.forEach((item, i) => {
        const count = stories.fmt(item.count) + ' 次';
        const tile = button('', () => show(i), 'gallery-chip');
        tile.setAttribute('aria-label', '查看 ' + item.label + '，' + count);
        add(tile, glyphView(item), el('small', '', count));
        tiles.push(tile);
        add(wall, tile);
      });
      // The old snapshots expose one result; never substitute the group ranking.
      add(target, stage, choices.length > 1 ? wall : share);
      show(0);
    }

    function galleryUsage(target, categories) {
      if (categories.some(([, count]) => count === null)) return;
      const total = categories.reduce((sum, [, count]) => sum + count, 0);
      if (!total) return;
      const panel = el('section', 'personal-gallery-usage');
      const track = el('div', 'personal-gallery-usage-bar');
      track.setAttribute('aria-hidden', 'true');
      const legend = el('div', 'personal-gallery-usage-readings');
      categories.forEach(([label, count]) => {
        const percent = (count / total * 100).toFixed(1) + '%';
        const fill = el('span');
        fill.style.width = percent;
        const piece = el('span');
        piece.title = stories.fmt(count) + ' 次';
        add(piece, el('i'), el('span', '', label), el('strong', '', percent));
        add(track, fill);
        add(legend, piece);
      });
      add(panel, el('h3', '', '三类表情使用占比'), track, legend);
      add(target, panel);
    }

    function bars(target, record, labels, mode) {
      if (!record?.bins?.length) return stories.empty(target);
      const wrap = el('div', 'personal-vu-wrap');
      const headBubble = el('div', 'pop-bubble personal-vu-head');
      const readout = el('output', 'personal-clock-readout');
      readout.setAttribute('aria-live', 'polite');
      add(headBubble, readout, emoji('owl', 'personal-vu-owl'));

      const values = record.bins.map(v => Number(v) || 0);
      const maxVal = Math.max(0, ...values);
      const peakIndex = values.indexOf(maxVal);
      const chartBox = el('div', 'mountain-card personal-mountain-card');
      const chartHead = el('div', 'mountain-card-head');
      add(chartHead, el('span', '', '你的发言分布'), el('small', '', '点曲线查看读数'));

      const chart = buildMountainChart(values, labels, {
        peakIndex,
        showBands: values.length === 24,
        onSelect: (i, animated) => {
          const term = labels[i] ?? String(i + 1);
          clear(readout);
          add(readout,
            el('span', 'vu-tag', i === peakIndex ? mode.peak : '当前选择'),
            el('strong', '', term),
            el('em', '', stories.fmt(values[i]) + ' 条消息'),
            i === peakIndex && rankText(record) ? el('small', 'personal-period-rank', rankText(record)) : null);
          if (animated) window.QQ_POP_MOTION.refresh(readout);
        }
      });

      const total = values.reduce((sum, count) => sum + count, 0);
      const insight = el('div', 'personal-rhythm-insight');
      if (total > 0) {
        add(insight, el('span', '', '峰值占本期发言'),
          el('strong', '', (maxVal / total * 100).toFixed(1) + '%'));
      }
      add(chartBox, chartHead, chart, total > 0 ? insight : null);
      add(wrap, headBubble, chartBox);
      add(target, wrap);
    }

    function expressionHead(index, label, meta = '') {
      const head = el('header', 'personal-expression-head');
      const title = el('div', 'personal-expression-headline');
      add(title, el('span', 'personal-expression-index', index), el('h3', '', label));
      add(head, title, meta ? el('strong', 'personal-expression-meta', meta) : null);
      return head;
    }

    const showClip = (target, label, text, meta) => {
      if (!text) return stories.empty(target);
      const phraseCard = kind === 'expressions';
      const card = el('article', 'record-sheet');
      if (!phraseCard && text.length <= 20 && !text.includes('\n')) card.classList.add('is-brief');
      const byline = phraseCard ? expressionHead('02', label, meta) : el('div', 'personal-record-byline');
      if (!phraseCard) add(byline, stories.named(pid, name), meta ? el('strong', '', meta) : null);
      const quote = stories.textBlock(text);
      let excerpt = quote;
      if (phraseCard) {
        quote.title = text;
        if (text.length > 34 || text.includes('\n')) {
          const openQuote = button(text, () => stories.detail(label, stories.textBlock(text)), 'personal-phrase-expand');
          openQuote.setAttribute('aria-label', '展开' + label);
          quote.replaceChildren(openQuote);
        }
        excerpt = el('div', 'personal-phrase-voice');
        add(excerpt, stories.portrait(pid, name), quote);
      }
      if (phraseCard) {
        add(card, byline, excerpt);
      } else {
        const preview = el('div', 'personal-record-preview');
        const footer = el('div', 'personal-record-footer');
        add(preview, quote);
        add(footer, button('展开原话', () => stories.detail(label, stories.textBlock(text))),
          emoji('clapper', 'personal-record-sticker'));
        add(card, byline, preview, footer);
      }
      add(target, card);
    };

    switch (kind) {
      case 'identity': {
        const cardStack = el('div', 'pop-person-stack');
        const heroBubble = el('div', 'pop-bubble pop-person-hero');
        const idTop = el('div', 'pop-person-top');
        const who = el('div', 'pop-person-title');
        const nameplate = el('strong', '', name);
        nameplate.title = name;
        add(who, el('span', 'pop-person-kicker', '我的群聊档案'), nameplate);
        add(idTop, stories.portrait(pid, name, 'pop-person-avatar'), who, emoji('cool', 'pop-person-mood'));
        const countLine = el('div', 'pop-person-count');
        const count = row('count');
        if (!count?.state && Number.isFinite(count?.value)) {
          const countValue = el('strong', '', number.format(count.value));
          countValue.style.setProperty('--identity-count-width', String(Math.max(6, countValue.textContent.length)));
          add(countLine, countValue, el('span', '', '条消息'));
        } else add(countLine, el('span', 'identity-count-empty', '本期暂无发言读数'));
        const rank = rankText(count);
        const profile = row('profile')?.type;
        const marks = el('div', 'personal-identity-marks');
        if (rank) add(marks, el('span', '', rank));
        if (profile) {
          const threshold = data.reader?.outputs?.[output('profile')]?.context?.longMessageChars;
          const help = button('聊天行为 · ' + profile, event => {
            stories.detail(profile + ' · 群聊行为字母说明', stories.behaviorLegend(threshold, data), { opener: event.currentTarget });
          }, 'personal-behavior-help');
          const mark = el('span', 'personal-behavior-help-mark', '?');
          mark.setAttribute('aria-hidden', 'true');
          help.setAttribute('aria-label', '查看聊天行为 ' + profile + ' 的字母说明');
          help.setAttribute('aria-haspopup', 'dialog');
          add(marks, add(help, mark));
        }
        add(heroBubble, idTop, countLine, marks.children.length ? marks : null);

        const bubbles = el('div', 'pop-person-bubbles');
        const active = row('days');
        const metrics = [
          ['活跃日', Number.isFinite(active?.days) ? number.format(active.days) + ' 天' : read('days'), 'pop-bubble-blue', 'party',
            Number.isFinite(active?.span) ? '报告覆盖 ' + number.format(active.span) + ' 天' : null,
            active?.streakDays > 0 ? '连续活跃 ' + number.format(active.streakDays) + ' 天' : null],
          ['写下的文字', spaced(read('chars')), 'pop-bubble-orange', 'speech',
            read('average') !== '—' ? '平均每条 ' + spaced(read('average')) : null]
        ].filter(([, val]) => val && val !== '—');
        metrics.forEach(([labelText, valueText, tone, art, foot, extra]) => {
          const item = el('div', 'pop-bubble pop-bubble-stat ' + tone);
          const copy = el('div', 'pop-stat-copy');
          add(copy, el('span', 'pop-stat-label', labelText), el('strong', 'pop-stat-value', valueText),
            foot ? el('small', '', foot) : null, extra ? el('small', '', extra) : null);
          add(item, emoji(art, 'pop-stat-emoji'), copy);
          add(bubbles, item);
        });

        add(cardStack, heroBubble, bubbles.children.length ? bubbles : null);
        personalFacts(cardStack, '', [['发出表情包', read('stickerUses')], ['发出引用', read('quotesSent')]],
          'personal-identity-footprint');
        const aliases = row('names')?.names || [];
        if (aliases.length) {
          const tagBox = el('div', 'pop-person-tags' + (aliases.length === 1 ? ' identity-alias-single' : ''));
          const labels = el('div', 'identity-tags-head');
          add(labels, el('span', 'pop-person-tags-label', '用过的昵称'),
            aliases.length > 5 ? button('查看全部 ' + aliases.length + ' 个', () => {
              const list = el('ul', 'identity-alias-list');
              aliases.forEach(text => add(list, el('li', '', text)));
              stories.detail('用过的昵称', list);
            }, 'identity-alias-link') : null);
          add(tagBox, labels);
          tags(tagBox, aliases.slice(0, 5));
          add(cardStack, tagBox);
        }
        const range = data.group?.selectedRange || data.group?.range || [];
        if (range.length) {
          const dated = el('div', 'identity-dated');
          add(dated, el('span', '', '回顾时段'), el('strong', '', range.join(' — ')));
          add(cardStack, dated);
        }
        add(content, cardStack);
        break;
      }
      case 'closing': {
        const portrait = el('div', 'personal-id');
        const nameplate = el('div', 'personal-id-name');
        const displayName = el('strong', '', name);
        displayName.title = name;
        const messageCount = spaced(read('count'));
        add(nameplate, displayName, messageCount !== '—' ? el('span', 'personal-hero-count', messageCount) : null);
        add(portrait, stories.portrait(pid, name, 'personal-avatar'), nameplate, emoji('trophy', 'closing-portrait-art'));
        add(content, portrait);
        const days = read('days');
        const active = days !== '—' ? activeDaysReading(row('days'), days, true) : null;
        const rank = rankText(row('count'));
        stories.facts(content, [['活跃日', active], ['发言数排名', rank]]);
        const highlights = el('div', 'personal-keepsake-details');
        const words = row('words')?.words || [];
        if (words.length) {
          const cell = el('section');
          add(cell, el('h3', '', '常用词'));
          tags(cell, words);
          add(highlights, cell);
        }
        const partners = row('pairs')?.partners || [];
        if (partners.length) {
          const cell = el('section');
          const cast = el('div', 'gallery-cast personal-closing-cast');
          partners.slice(0, 4).forEach(item => {
            const avatar = stories.portrait(item.pid, item.name || contextName(item.pid));
            avatar.title = item.name || contextName(item.pid);
            add(cast, avatar);
          });
          add(cell, el('h3', '', '互动次数靠前的群友'), cast);
          add(highlights, cell);
        }
        if (highlights.children.length) add(content, highlights);
        const clock = row('clock');
        const hour = clock?.hour;
        const hasPeak = Number.isInteger(hour) && (clock.bins?.[hour] ?? clock.value) > 0;
        const longest = row('longest');
        const voiceLength = row('voiceLength');
        const walletRow = row('wallet');
        const miniAppRow = row('miniApp');
        const voiceBadge = !voiceLength?.state && Number.isFinite(voiceLength?.value) && voiceLength.value > 0
          ? stories.formatSeconds(voiceLength.value) : null;
        const walletBadge = !walletRow?.state && Number.isFinite(walletRow?.value) && walletRow.value > 0
          ? stories.fmt(walletRow.value) + ' 次' : null;
        const miniAppBadge = !miniAppRow?.state && miniAppRow?.top ? miniAppRow.top : null;
        const imgs = (row('pictures')?.top || []).filter(item => personalImages.has(item.md5) && data.media?.images?.[item.md5]).slice(0, 3);
        const highlightsData = [
          ['开口最多的时段', hasPeak ? String(hour).padStart(2, '0') + ':00' : null],
          ['最长一条消息', !longest?.state && Number.isFinite(longest?.value) ? stories.fmt(longest.value) + ' 字' : null],
          ['累计写下的文字', spaced(read('chars'))],
          ['发出的表情包', spaced(read('stickerUses'))]
        ].filter(([, value]) => value != null && value !== '' && value !== '—');
        const extraHighlights = [
          ['语音总时长', voiceBadge],
          ['红包与转账', walletBadge],
          ['常发小程序', miniAppBadge]
        ].filter(([, value]) => value);
        const maxHighlights = imgs.length ? 4 : 6;
        for (const item of extraHighlights) {
          if (highlightsData.length < maxHighlights) highlightsData.push(item);
        }
        personalFacts(content, '', highlightsData, 'personal-keepsake-readings');
        const range = data.group?.selectedRange || data.group?.range || [];
        if (range.length) add(content, el('p', 'personal-keepsake-date', range.join(' — ')));
        if (imgs.length) {
          const frame = el('div', 'ending-photos');
          imgs.forEach(item => add(frame, stories.media(item, data, '个人常用表情包')));
          add(content, frame);
        }
        let posterStickers = imgs.map(item => ({ url: data.media.images[item.md5], count: item.count }));
        if (!posterStickers.length) {
          const faceRecord = row('face');
          const faceCollection = data.faceCollection || 'qq-faces';
          if (faceRecord && !faceRecord.state) {
            const choices = (faceRecord.top || []).filter(item => item.label && Number.isFinite(item.count) && item.count > 0).slice(0, 2);
            if (!choices.length && (faceRecord.faceId || faceRecord.label) && Number.isFinite(faceRecord.value) && faceRecord.value > 0) {
              choices.push({ faceId: faceRecord.faceId, label: faceRecord.label, count: faceRecord.value });
            }
            posterStickers = choices.map(item => ({
              url: window.REPORT_SHARED_ASSETS?.image(faceCollection, item.faceId || String(item.label || '').replace(/^\//, '')),
              count: item.count
            })).filter(item => item.url);
          }
        }
        add(box, stories.keepsakeButton('预览个人纪念卡', {
          name, groupName: data.group?.name, messageCount, range: range.join(' — '), words,
          avatar: () => stories.posterAvatar(data, pid),
          rank: !row('count')?.state ? row('count')?.rank : null,
          activeDays: !row('days')?.state ? row('days')?.days : null,
          stickerUses: !row('stickerUses')?.state ? row('stickerUses')?.value : null,
          hours: !clock?.state ? clock?.bins : null,
          longest: !longest?.state ? longest?.value : null,
          badges: [
            ['字数', !row('chars')?.state ? spaced(read('chars')) : null],
            ['表情包', !row('stickerUses')?.state ? spaced(read('stickerUses')) : null],
            ['引用', !row('quotesSent')?.state ? spaced(read('quotesSent')) : null],
            ['语音', voiceBadge],
            ['红包转账', walletBadge],
            ['小程序', miniAppBadge]
          ],
          stickers: posterStickers
        }, 'story-action personal-closing-save'));
        break;
      }
      case 'gallery': {
        const counts = el('dl', 'personal-expression-counts');
        const usable = record => record && (!record.state || record.state === 'ok');
        const faceLabel = data.faceLabel || '自带表情';
        const faceCollection = data.faceCollection || 'qq-faces';
        const families = [
          ['pictures', 'count', '表情包', 'camera-with-flash'],
          ['emoji', 'emojiCount', 'Emoji', 'laugh'],
          ['face', 'faceCount', faceLabel, 'shush']
        ].map(([key, countKey, label, art]) => {
          const record = row(key);
          const usage = row(countKey);
          const total = usable(usage) && Number.isFinite(usage.value) && usage.value >= 0 ? usage.value : null;
          const isPicture = key === 'pictures';
          const hasItem = item => (isPicture ? item.md5 || item.imageUrl : item.label)
            && Number.isFinite(item.count) && item.count > 0;
          const choices = usable(record) ? (record.top || []).filter(hasItem).slice(0, 4) : [];
          if (usable(record) && !choices.length) {
            const lead = { ...record, label: record.glyph || record.label, count: record.value };
            if (hasItem(lead)) choices.push(lead);
          }
          const insufficient = [record?.state, usage?.state, data.reader?.outputs?.[output(key)]?.status,
            data.reader?.outputs?.[output(countKey)]?.status].includes('insufficient');
          return { key, label, art, record, total, choices, insufficient };
        });

        const types = families.filter(family => family.choices.length);
        for (const { key, label, art, record, total, choices, insufficient } of families) {
          const ranked = choices.length > 0;
          if (!ranked && total === null) continue;
          const cell = el('div');
          cell.dataset.family = key;
          const metric = ranked ? '单款最高' : '本期使用';
          let note = '';
          if (ranked && Number.isFinite(record.distinct)) note = '用过 ' + stories.fmt(record.distinct) + ' 种';
          if (!ranked && total > 0 && types.length) note = insufficient ? '样本不足' : '暂无单款记录';
          const value = ranked ? (Number.isFinite(record.value) && record.value > 0 ? record.value : choices[0].count) : total;
          add(cell, emoji(art), el('dt', '', label), el('span', 'personal-gallery-metric-label', metric),
            el('dd', '', stories.fmt(value) + ' 次'), note ? el('small', '', note) : null);
          add(counts, cell);
        }

        if (!types.length) {
          let message = '这段时间暂无可展示的表情使用数据。';
          if (families.every(family => family.total === 0)) message = '这段时间没有使用表情包、Emoji 或' + faceLabel + '。';
          else if (families.some(family => family.insufficient)) message = '样本不足，暂时无法展示常用表情。';
          else if (families.some(family => family.total > 0)) message = '已统计使用次数，暂无可展示的单款表情。';
          noPersonalData(message, 'popcorn');
        }
        if (counts.children.length) add(content, counts);
        if (!types.length) break;
        galleryUsage(content, families.map(({ label, total }) => [label, total]));

        const [stickers] = families;
        const candidates = stickers.choices.map((item, index) => ({ item, rank: index + 1, urls: stories.mediaSources(item, data) }))
          .filter(candidate => personalImages.has(candidate.item.md5) && candidate.urls.length);
        function renderGallery(prints) {
          const views = types.filter(({ key }) => key !== 'pictures' || prints.length);
          if (!views.length) {
            content.classList.add('personal-gallery-summary');
          } else {
            const gallery = document.createDocumentFragment();
            stories.tabs(gallery, views.map(({ key, label, record, total, choices }) => [
              key === 'pictures' ? '常用表情包' : label,
              target => {
                counts.dataset.activeFamily = key;
                if (key === 'pictures') pictures(target, record, prints);
                else expressionFeature(target, choices, label, total, key === 'face' ? faceCollection : '');
              }
            ]));
            content.prepend(gallery);
          }
          content.dispatchEvent(new Event('storycontentchange', { bubbles: true }));
        }
        if (candidates.length) {
          Promise.all(candidates.map(({ item, rank, urls }) => loadPicture(item, rank, urls))).then(prints => {
            if (content.isConnected) renderGallery(prints.filter(Boolean));
          });
        } else renderGallery([]);
        break;
      }
      case 'expressions': {
        const register = el('div', 'personal-expression-register');
        const words = row('words');
        if (words?.words?.length) {
          const stage = el('div', 'personal-word-stage');
          const [word, ...others] = words.words;
          const hero = el('div', 'personal-word-lead');
          const print = el('strong', '', word);
          print.title = word;
          if (Array.from(word).length > 5) print.classList.add('is-long');
          const count = words.wordDetails?.find(item => item.word === word);
          add(hero, print);
          add(stage, expressionHead('01', '高频词', count ? '出现 ' + stories.fmt(count.count) + ' 次' : ''),
            hero, emoji('eyes', 'personal-word-reaction'));
          tags(stage, others);
          add(register, stage);
        }
        const quote = row('quotes');
        const meme = row('meme');
        if (quote?.text) {
          const mine = Number.isFinite(quote.value) ? '你发了 ' + stories.fmt(quote.value) + ' 次' : '';
          const group = Number.isFinite(quote.groupCount) ? ' · 全群共 ' + stories.fmt(quote.groupCount) + ' 次' : '';
          showClip(register, quote.value === 1 ? '群里你也说过' : '你重复发过的话',
            quote.text + (quote.truncated ? '…' : ''), mine + group);
        }
        const expressions = (meme?.top || (meme?.text ? [{text: meme.text, count: meme.value}] : []))
          .filter(item => item.text);
        if (expressions.length) {
          const roll = el('section', 'personal-word-roll');
          add(roll, expressionHead('03', '常用表达'));
          stories.batch(roll, expressions, 6, (item, index) => {
            const snippet = button('', () => {
              const view = el('div');
              add(view, stories.textBlock(item.text));
              if (Number.isFinite(item.count)) stories.facts(view, [['含这个短语的消息', stories.fmt(item.count) + ' 条']]);
              stories.detail('常用表达', view);
            }, 'personal-word-extra');
            const text = el('strong', '', item.text);
            text.title = item.text;
            add(snippet, el('span', '', String(index + 1).padStart(2, '0')), text,
              Number.isFinite(item.count) ? el('small', '', '命中 ' + stories.fmt(item.count) + ' 次') : null);
            return snippet;
          });
          add(register, roll);
        }
        if (register.children.length) add(content, register);
        else noPersonalData('这段时间暂无可展示的原句或常用表达。', 'eyes');
        break;
      }
      case 'rhythm': {
        const hasSeries = record => !record?.state && record?.bins?.some(value => value > 0);
        const views = [
          ['小时', hasSeries(row('clock')) && (target => bars(target, row('clock'), Array.from({ length: 24 }, (_, i) => i + ' 点'), { peak: '最常开口的时段' }))],
          ['星期', hasSeries(row('week')) && (target => bars(target, row('week'),
            row('week').labels || ['周一','周二','周三','周四','周五','周六','周日'], { peak: '一周里最常开口' }))],
          ['月份', hasSeries(row('months')) && (target => bars(target, row('months'),
            row('months').labels || [], { peak: '发言最多的月份' }))]
        ];
        if (views.some(([, draw]) => draw)) stories.tabs(content, views);
        else noPersonalData('这段时间暂无可画出的发言时段。', 'owl');
        break;
      }
      case 'connections': {
        if (row('pairs')?.partners?.length) {
          const network = el('div', 'personal-network');
          const hubBar = el('div', 'personal-hub-bar');
          const [first, ...others] = row('pairs').partners;
          const top = el('div', 'personal-partner-lead');
          add(top, el('span', '', others[0]?.value === first.value ? '互动次数并列最多' : '互动次数最多（含单向）'), stories.named(first.pid, first.name || contextName(first.pid)),
            el('strong', '', Number.isFinite(first.sent) && Number.isFinite(first.received)
              ? '发 ' + stories.fmt(first.sent) + ' · 收 ' + stories.fmt(first.received)
              : spaced(stories.display(first, ' 次'))));
          add(hubBar, top, emoji('heart', 'personal-network-handshake'));
          const partners = el('div', 'personal-partners');
          others.slice(0, 5).forEach((item, i) => {
            const partner = el('div', 'personal-partner');
            const order = el('span', 'personal-network-order', String(i + 2).padStart(2, '0'));
            add(partner, order, stories.named(item.pid, item.name || contextName(item.pid)),
              el('strong', '', Number.isFinite(item.sent) && Number.isFinite(item.received)
                ? '发 ' + stories.fmt(item.sent) + ' · 收 ' + stories.fmt(item.received)
                : spaced(stories.display(item, '次'))));
            add(partners, partner);
          });
          add(network, hubBar, partners);
          add(content, network);
        }
        else if (row('pairs')) stories.note(content, read('pairs'));
        const interactionKeys = ['sent', 'received', 'atSent', 'atReceived'];
        const action = read('actions');
        if (action !== '—' || interactionKeys.some(key => row(key))) {
          const ledger = el('section', 'personal-interaction-ledger');
          const titleRow = el('header', 'personal-interaction-head');
          add(titleRow, el('h3', '', '发出与收到'));
          const table = el('table', 'personal-interaction-table');
          table.setAttribute('aria-label', '发出和收到的互动');
          const axis = el('tr');
          for (const label of ['项目', '你发出 →', '← 你收到']) {
            const cell = el('th', '', label);
            cell.scope = 'col';
            add(axis, cell);
          }
          const head = el('thead'), body = el('tbody');
          add(head, axis);
          function meter(label, values) {
            const line = el('tr');
            const caption = el('th', '', label);
            caption.scope = 'row';
            add(line, caption);
            values.forEach(value => add(line, el('td', '', spaced(value))));
            add(body, line);
          }
          if (row('sent') || row('received')) meter('引用', [read('sent'), read('received')]);
          const peers = ['sent', 'received'].map(key => row(key)?.partners?.[0]);
          if (peers.some(Boolean)) {
            const line = el('tr', 'personal-interaction-peer-row');
            const caption = el('th', '', '引用对象');
            caption.scope = 'row';
            add(line, caption);
            peers.forEach(peer => {
              const cell = el('td');
              if (peer) {
                const direction = el('div', 'personal-interaction-peer');
                add(direction, stories.named(peer.pid, peer.name || contextName(peer.pid)),
                  el('strong', '', spaced(stories.display(peer, ' 次'))));
                add(cell, direction);
              } else cell.textContent = '—';
              add(line, cell);
            });
            add(body, line);
          }
          if (row('atSent') || row('atReceived')) meter('@ 提及', [read('atSent'), read('atReceived')]);
          if (body.children.length) add(table, head, body);
          if (action !== '—') {
            const foot = el('tfoot');
            const other = el('tr', 'personal-interaction-action');
            const label = el('th', '', '平台动作');
            label.scope = 'row';
            const cell = el('td');
            cell.colSpan = 2;
            const activity = row('actions');
            const summary = el('div', 'personal-interaction-action-summary');
            if (activity?.partner && Number.isFinite(activity.total)) {
              add(summary, stories.named(activity.partner, activity.partnerName || contextName(activity.partner)),
                el('strong', '', '互动 ' + stories.fmt(activity.total) + ' 次'));
            } else {
              add(summary, el('strong', '', spaced(action)));
            }
            add(cell, summary);
            add(other, label, cell);
            add(foot, other);
            add(table, foot);
          }
          add(ledger, titleRow, table);
          add(content, ledger);
        }
        if (!content.children.length) noPersonalData('这段时间暂无可展示的群友互动。', 'heart');
        break;
      }
      case 'lengths': {
        const bins = row('average')?.lengthBins || [];
        const top = el('div', 'personal-length-head');
        const rank = rankText(row('average'));
        const value = el('div', 'personal-length-value');
        const length = read('average');
        if (length !== '—') {
          const split = /^(.+?)\s*字\s*\/\s*条$/.exec(length);
          add(value, el('strong', '', split ? split[1] : length), split ? el('span', '', '字/条') : null);
          add(top, el('span', '', '平均每条字数'), value,
            rank ? el('small', '', rank) : null, emoji('speech', 'personal-length-mood'));
          add(content, top);
        }
        if (bins.length) {
          const distribution = el('section', 'personal-length-distribution');
          const ruler = el('ul', 'personal-length-ruler');
          const peak = Math.max(1, ...bins.map(bin => bin.count));
          const total = bins.reduce((sum, item) => sum + (item.count || 0), 0);
          const titleFor = bin => bin.max == null ? bin.min + ' 字以上' : bin.min === bin.max ? bin.min + ' 字' : bin.min + '–' + bin.max + ' 字';
          const pct = (count, base) => (count / base * 100).toFixed(1) + '%';
          const heading = el('header', 'personal-length-chart-head');
          add(heading, el('h3', '', '字数分布'), total ? el('span', '', '纳入 ' + stories.fmt(total) + ' 条') : null);
          add(distribution, heading);
          const zero = bins.find(bin => bin.min === 0 && bin.max === 0);
          const nonzero = zero && total ? total - zero.count : 0;
          if (zero && total) {
            const overview = el('div', 'personal-length-overview');
            const bar = el('div', 'personal-length-split');
            bar.setAttribute('aria-hidden', 'true');
            const blank = el('span');
            blank.style.width = pct(zero.count, total);
            add(bar, blank);
            add(overview, el('span', '', '0 字 ' + pct(zero.count, total)),
              el('span', '', '有字 ' + pct(nonzero, total)), bar);
            add(distribution, overview);
          }
          const legend = el('div', 'personal-length-legend');
          legend.setAttribute('aria-hidden', 'true');
          add(legend, el('span', '', '字数档'), el('span', '', '条数'), el('span', '', '占比'));
          add(distribution, legend);
          bins.forEach(bin => {
            const line = el('li', 'length-row');
            if (bin.count === peak) line.classList.add('length-peak');
            const track = el('div', 'length-track');
            const fill = el('div', 'length-fill');
            fill.style.setProperty('--length', Math.max(0, bin.count || 0) / peak * 100 + '%');
            add(track, fill);
            add(line, el('span', '', titleFor(bin)), track, el('strong', '', stories.fmt(bin.count) + ' 条'),
              total ? el('small', 'personal-length-percent', pct(bin.count, total)) : null);
            add(ruler, line);
          });
          add(distribution, ruler);
          if (nonzero > 0) {
            const best = bins.filter(bin => bin.min > 0).reduce((a, b) => !a || b.count > a.count ? b : a, null);
            if (best?.count > 0) {
              const foot = el('p', 'personal-length-chart-insight');
              add(foot, el('span', '', '有字消息里最常见'), el('strong', '', titleFor(best)),
                el('span', '', '占 ' + pct(best.count, nonzero)));
              add(distribution, foot);
            }
          }
          add(content, distribution);
        }
        const comparison = personalFacts(content, '', [['短消息占比', read('short')], ['长消息条数', read('long')]], 'length-side-by-side');
        if (comparison) add(comparison, emoji('melt', 'personal-length-edge'));
        if (!content.children.length) noPersonalData('这段时间暂无可展示的消息字数。', 'speech');
        break;
      }
      case 'repetition': {
        const events = row('repeat');
        const clips = [...(events?.examples || []), ...(events?.startedExamples || []), ...(events?.followedExamples || [])];
        const unique = new Map();
        for (const clip of clips) {
          if (!clip.text) continue;
          const key = JSON.stringify([clip.text, clip.ts ?? null, clip.initiator ?? '']);
          if (!unique.has(key)) unique.set(key, clip);
        }
        const records = [...unique.values()];
        const tally = el('div', 'personal-echo-tally');
        const started = events?.segments ?? events?.value;
        const followed = events?.followed;
        const numbers = [
          ['自己起头', Number.isFinite(started) ? stories.fmt(started) + ' 段' : read('start')],
          ['接着复读（含自己）', Number.isFinite(followed) ? stories.fmt(followed) + ' 次' : read('follow')]
        ];
        numbers.forEach(([label, value]) => {
          if (value === '—') return;
          const part = el('div');
          add(part, el('strong', '', value), el('span', '', label));
          add(tally, part);
        });
        if (tally.children.length) add(content, tally);
        if (!records.length) {
          const empty = el('section', 'personal-echo-empty');
          const copy = el('div', 'personal-echo-empty-copy');
          add(copy, el('h3', '', '暂无可展示的复读片段'), el('p', '', '这段回顾没有随报告提供接话原句。'));
          const days = row('scopeDays')?.days;
          personalFacts(copy, '', [['本期发言', read('scopeCount')],
            ['本期活跃', Number.isFinite(days) ? stories.fmt(days) + ' 天' : null]], 'echo-context');
          add(empty, copy, emoji('megaphone', 'personal-echo-megaphone'));
          add(content, empty);
          break;
        }
        if (tally.lastElementChild) add(tally.lastElementChild, emoji('megaphone', 'personal-echo-tally-art'));
        const longest = Math.max(0, ...records.map(clip => clip.durationSeconds || 0));
        const largestCast = Math.max(0, ...records.map(clip => clip.members?.length || 0));
        const durationLabel = seconds => seconds >= 60
          ? stories.fmt(Math.round(seconds / 60)) + ' 分钟' : stories.fmt(seconds) + ' 秒';
        personalFacts(content, '', [
          ['最长复读片段', longest > 0 ? durationLabel(longest) : null],
          ['单段可见群友最多', largestCast > 0 ? stories.fmt(largestCast) + ' 人' : null]
        ], 'personal-echo-highlights');
        const batchSize = 4;
        const tail = records.length % batchSize;
        // Fill the last batch from the start without repeating a clip within a batch.
        const rotation = records.length > batchSize && tail
          ? records.concat(records.slice(0, batchSize - tail)) : records;
        const transcript = el('ol', 'personal-echo-transcript');
        stories.batch(content, rotation, batchSize, item => {
          const entry = el('li', 'personal-echo-entry');
          const isLead = !transcript.children.length;
          const credits = el('div', 'personal-echo-credits');
          if (item.initiator) {
            const mine = String(item.initiator) === String(pid);
            const role = el('span', 'personal-echo-role' + (mine ? ' is-own' : ''), mine ? '我起头' : '我接话');
            add(credits, role, mine ? null : stories.named(item.initiator, contextName(item.initiator)));
          }
          if (Number.isFinite(item.ts) && item.ts > 0) add(credits, el('time', '', stories.date(item.ts)));
          if (!isLead) add(credits, el('span', 'personal-echo-count', '整段 ' + stories.fmt(item.count) + ' 次'));
          const quote = stories.textBlock(item.text);
          const excerpt = el('div', 'personal-echo-quote');
          add(excerpt, quote);
          if (isLead) {
            const stamp = el('div', 'personal-echo-stamp');
            add(stamp, el('strong', '', stories.fmt(item.count) + ' 次'), el('span', '', '整段复读'));
            add(excerpt, stamp);
          }
          add(entry, credits, excerpt);
          if (item.members?.length || item.durationSeconds > 0) {
            const context = el('div', 'personal-echo-context');
            if (item.members?.length) {
              const cast = el('div', 'personal-echo-cast');
              item.members.slice(0, 4).forEach(id => {
                const label = contextName(id);
                const icon = stories.portrait(id, label);
                icon.title = label;
                add(cast, icon);
              });
              add(context, cast, el('span', '', '可见 ' + stories.fmt(item.members.length) + ' 人'));
            }
            if (item.durationSeconds > 0) {
              add(context, el('span', '', '持续约 ' + durationLabel(item.durationSeconds)));
            }
            add(entry, context);
          }
          if (item.text.length > 48 || item.text.includes('\n')) {
            const expand = button('展开', () => stories.detail('复读原话', stories.textBlock(item.text)), 'story-action personal-echo-expand');
            expand.setAttribute('aria-label', '展开原话');
            add(credits, expand);
          }
          return entry;
        }, { wall: transcript, minSize: 1 });
        break;
      }
      case 'records': {
        const views = [
          ['最长一条', row('longest')?.text && (target => showClip(target, '最长一条', row('longest').text, read('longest')))],
          ['最长连发', row('flood')?.text && (target => showClip(target, '最长连发', row('flood').text, read('flood')))],
          ['那天高频词', row('surge')?.word && (target => personalFacts(target, '高频词出现的那天',
            [['词语', row('surge').word], ['日期', row('surge').day]], 'record-focus'))]
        ];
        if (views.some(([, draw]) => draw)) stories.tabs(content, views);
        const flood = row('flood'), surge = row('surge');
        personalFacts(content, '', [
          ['平均每条长度', read('average')],
          ['最长一段连发', flood?.longest > 0 ? stories.fmt(flood.longest) + ' 条' : null],
          ['那天高频词', surge?.word, surge?.day]
        ], 'record-summary');
        if (!content.children.length) noPersonalData('这段时间暂无可展开的长消息或连发记录。', 'clapper');
        break;
      }
      case 'extras': {
        const banner = el('div', 'electric-ledger-hero');
        const headline = el('dl', 'electric-ledger-headline');
        const ledger = el('dl', 'personal-ledger');
        const activeOnlyKeys = new Set(['语音条数', '语音时长', '音视频通话', '常发小程序', '常发视频号', '常发公众号', '群接龙', '红包与转账']);
        const order = ['发言', '字数', ...Object.keys(instance.inputs || {}).filter(key => !['发言', '字数', '作息', '常用词'].includes(key))];
        const visible = order.filter(key => {
          if (read(key) === '—') return false;
          if (activeOnlyKeys.has(key)) {
            const record = row(key);
            return Number.isFinite(record?.value) && record.value > 0;
          }
          return true;
        });
        visible.filter(key => key === '发言' || key === '字数').forEach(key => {
          const metric = el('div', 'electric-ledger-metric');
          const reading = el('dd');
          const rank = rankText(row(key));
          const mark = key === '发言' ? 'microphone' : key === '字数' ? 'speech' : '';
          const result = el('strong', '', read(key));
          result.style.setProperty('--ledger-count-width', String(Math.max(6, result.textContent.length)));
          add(reading, result, rank ? el('small', '', rank) : null);
          add(metric, el('dt', '', key), reading, mark ? emoji(mark, 'electric-ledger-glyph ledger-' + mark) : null);
          add(headline, metric);
        });
        if (headline.children.length) {
          add(banner, headline);
          add(content, banner);
        }
        const hour = row('作息');
        const words = row('常用词')?.words || [];
        const signals = el('dl', 'electric-ledger-signals');
        const peak = Number.isInteger(hour?.hour) && hour.bins?.[hour.hour] > 0
          ? String(hour.hour).padStart(2, '0') + ':00' : null;
        [['发言最多时段', peak], ['常用词', words.slice(0, 2).join(' · ')]].forEach(([label, value]) => {
          if (!value) return;
          const cell = el('div');
          const reading = el('dd', '', value);
          reading.title = value;
          add(cell, el('dt', '', label), reading);
          add(signals, cell);
        });
        if (signals.children.length) add(content, signals);
        const ledgerKeys = visible.filter(key => key !== '发言' && key !== '字数');
        const makeLedgerLine = key => {
          const line = el('div', 'personal-ledger-line');
          const reading = el('dd');
          const record = row(key);
          const rank = rankText(record);
          const aside = el('small', '', rank);
          aside.title = rank;
          const value = key === '活跃日' ? activeDaysReading(record, read(key)) : el('strong', '', spaced(read(key)));
          add(reading, value, aside);
          add(line, el('dt', '', key), reading);
          return line;
        };
        if (ledgerKeys.length > 7) {
          stories.batch(content, ledgerKeys, 7, makeLedgerLine, { wall: ledger, minSize: 4 });
        } else if (ledgerKeys.length) {
          ledgerKeys.forEach(key => add(ledger, makeLedgerLine(key)));
          add(content, ledger);
        }
        if (!content.children.length) noPersonalData('这段时间暂无可展示的个人账目。', 'microphone');
        break;
      }
    }
  }



  function cover(box, instance, group) {
    box.classList.add('electric-poster');
    const range = group.selectedRange || group.range || [];
    const masthead = el('header', 'poster-header pop-masthead cover-masthead');
    const waveform = el('span', 'cover-wave');
    waveform.setAttribute('aria-hidden', 'true');
    for (const level of [32, 60, 88, 100, 66, 42, 26]) {
      const tick = el('i');
      tick.style.setProperty('--level', level + '%');
      add(waveform, tick);
    }
    const topbar = stories.headerRail('群聊回顾', waveform);
    const titleRow = el('div', 'pop-masthead-title cover-title-row');
    add(titleRow, el('h1', '', instance.options.title));
    add(masthead, topbar, titleRow);

    const hero = el('div', 'cover-hero');
    const stageCard = el('div', 'cover-stage-card');
    const stageCopy = el('div', 'cover-stage-copy');
    const memberCount = (data.roster || []).length;
    if (memberCount) add(stageCopy, stories.reading(el('strong'), number.format(memberCount)), el('span', '', '位群友'));
    add(stageCard, stageCopy, emoji('rofl', 'cover-face'), emoji('bolt', 'electric-cover-bolt'));

    const exchange = el('div', 'cover-exchange');
    const qBubble = el('div', 'pop-bubble cover-question');
    add(qBubble, emoji('party', 'cover-chat-emoji'), el('span', '', '在吗？'));
    const aBubble = el('div', 'pop-bubble cover-answer');
    const answer = el('span', 'cover-answer-text', '在，吵着呢。');
    add(aBubble, emoji('eyes', 'cover-chat-emoji'), answer);
    add(exchange, qBubble, aBubble);
    add(hero, stageCard, exchange);

    const info = el('div', 'cover-info');
    const details = el('div', 'cover-details');
    if (group.avatarUrl) {
      const badge = el('span', 'cover-group-avatar');
      const img = el('img');
      img.src = group.avatarUrl;
      img.alt = group.name ? group.name + '群头像' : '群头像';
      img.referrerPolicy = 'no-referrer';
      img.onerror = () => badge.remove();
      add(badge, img);
      add(details, badge);
    }
    const faces = el('div', 'cover-member-row electric-cover-members');
    (data.roster || []).slice(0, 4).forEach(person => add(faces, stories.named(person.pid, person.name)));
    const actions = el('div', 'cover-actions');
    if (privacy(data) && data.personalLayout && data.roster?.length) {
      const opener = button(iconText('看个人数据', 'up-right'), openSelf, 'cover-personal-btn');
      opener.dataset.memberPicker = 'open';
      add(actions, opener);
    }
    add(details, range.length ? el('p', 'cover-date', range.join(' — ')) : null, faces);
    add(info, details, stories.commentary(instance, 'intro', '群聊没喊杀青，先给这段聊天剪支预告片。'),
      actions.children.length ? actions : null);
    add(box, masthead, hero, info);
  }

  function volume(box, instance) {
    const { volume, span } = instance.inputs || {};
    const total = volume?.checks?.find(row => row.label === '消息条数');
    const masthead = el('header', 'poster-header pop-masthead');
    const topbar = stories.headerRail('群聊账单');
    const titleRow = el('div', 'pop-masthead-title');
    add(titleRow, el('h2', '', instance.options.title));
    add(masthead, topbar, titleRow);

    const stack = el('div', 'pop-chat-stack');
    const rays = el('span', 'pop-rays');
    rays.setAttribute('aria-hidden', 'true');

    const mainBubble = el('div', 'pop-bubble pop-bubble-main');
    const mainBody = el('div', 'pop-bubble-main-body');
    const countRow = el('div', 'pop-main-count');
    add(countRow, stories.reading(el('strong'), stories.fmt(total?.value)),
      el('span', '', '条消息'));
    add(mainBody, countRow);
    add(mainBubble, mainBody);

    const statSpecs = [
      [volume, '参与人数', 'pop-bubble-blue', 'party'],
      [span, '活跃日', 'pop-bubble-orange', 'calendar'],
      [volume, '文本字数', 'pop-bubble-green', 'exploding-head']
    ];
    const statBubbles = statSpecs.map(([payload, text, tone, art]) => {
      const value = payload?.checks?.find(row => row.label === text);
      const card = el('div', 'pop-bubble pop-bubble-stat ' + tone);
      const copy = el('div', 'pop-stat-copy');
      add(copy, el('span', 'pop-stat-label', text), stories.reading(el('strong', 'pop-stat-value'), value?.display || '—'));
      add(card, emoji(art, 'pop-stat-emoji'), copy);
      return card;
    });

    add(stack,
      rays,
      emoji('shock', 'pop-edge-left'),
      mainBubble,
      ...statBubbles,
      emoji('cool', 'pop-edge-right')
    );

    add(box, masthead, stack);
  }

  function hours(box, instance) {
    const inputs = instance.inputs || {};
    const payload = inputs.hours;
    const bins = stories.rows(payload);
    const peak = Math.max(0, ...bins.map(bin => Number(bin.value) || 0));
    if (!bins.length) {
      stories.heading(box, instance.options.title, 'hours');
      return stories.empty(box);
    }
    const masthead = el('header', 'poster-header pop-masthead hours-masthead');
    const topbar = stories.headerRail('24 小时消息分布');
    const titleRow = el('div', 'pop-masthead-title');
    add(titleRow, el('h2', '', instance.options.title));
    add(masthead, topbar, titleRow);

    const panel = el('div', 'hour-panel');

    const topGrid = el('div', 'hours-top-grid');
    const point = el('output', 'pop-bubble clock-point');
    const pointHead = el('div', 'clock-point-head');
    add(pointHead, stories.asterisk(), el('span', 'clock-point-tag', '当前时段'));
    const readoutLine = el('div', 'clock-readout-line');
    const time = el('span', 'clock-time');
    const count = el('strong', 'clock-count');
    const reaction = el('span', 'clock-reaction');
    add(readoutLine, time, count);
    add(point, pointHead, readoutLine, reaction);

    const moodBox = el('div', 'pop-bubble hours-mood-box');
    const moodTag = el('span', 'hours-mood-tag', '黄金档');
    add(moodBox, emoji('bolt', 'hours-mood-emoji'), moodTag);
    add(topGrid, point, moodBox);

    const periodGrid = el('div', 'hours-periods');
    const segments = [
      ['深夜', 0, 5, 'period-night', 'moon'],
      ['上午', 6, 11, 'period-morning', 'sparkles'],
      ['下午', 12, 17, 'period-afternoon', 'speech'],
      ['晚间', 18, 23, 'period-evening', 'owl']
    ];
    const values = bins.map(b => Number(b.value) || 0);
    const labels = bins.map((b, i) => b.x || i + ' 点');
    const periodSums = segments.map(([name, s, e, cls, glyph]) => {
      let sum = 0;
      for (let h = s; h <= e; h++) sum += values[h] || 0;
      return { name, sum, cls, glyph };
    });
    const maxPeriod = Math.max(1, ...periodSums.map(p => p.sum));
    periodSums.forEach(item => {
      const cell = el('div', 'hours-period-cell ' + item.cls + (item.sum === maxPeriod ? ' is-top' : ''));
      add(cell, emoji(item.glyph, 'period-glyph'), el('span', 'period-name', item.name),
        stories.reading(el('strong', 'period-val'), number.format(item.sum)));
      add(periodGrid, cell);
    });

    const plot = el('div', 'mountain-card clock-chart');
    const chartHead = el('div', 'mountain-card-head');
    add(chartHead, add(el('span', 'asterisk-label'), stories.asterisk(), '24H 群聊活跃山峰'), el('small', '', '点曲线任意处切换'));

    const peakIndex = Math.max(0, values.indexOf(peak));
    const chart = buildMountainChart(values, labels, {
      peakIndex,
      showBands: true,
      onSelect: (i, animate) => {
        const row = bins[i];
        const match = /^([0-9]{1,2})/.exec(row.x || '');
        const h = match ? Number(match[1]) : i;
        time.textContent = match ? match[1].padStart(2, '0') + ':00' : row.x || '—';
        stories.reading(count, stories.display(row, payload?.unit));
        reaction.textContent = row.value === peak ? '未读红点：这活儿我接不了。'
          : row.value === 0 ? '聊天框终于歇了口气。' : '该小时发言总量';
        moodTag.textContent = h >= 0 && h <= 5 ? '深夜修仙' : h >= 6 && h <= 11 ? '早八开工' : h >= 12 && h <= 17 ? '午后摸鱼' : '黄金刷屏';
        if (animate) window.QQ_POP_MOTION.refresh(readoutLine);
      }
    });
    add(plot, chartHead, chart);

    const footRow = el('div', 'hours-foot-row');
    storyAppendStats(footRow, inputs, ['weekday', 'early', 'night'], instance.options);
    add(footRow, el('span', 'hours-foot-tip', '全天峰值 ' + number.format(peak) + ' 条'));

    add(panel, topGrid, periodGrid, plot, footRow);
    add(box, masthead, panel);
  }

  function storyAppendStats(parent, inputs, keys, options) {
    const labels = { weekday: '星期分布', early: '清晨活跃', night: '深夜活跃' };
    const choices = keys.filter(key => stories.rows(inputs[key]).length);
    if (!choices.length) return;
    add(parent, button('看星期与早晚发言', () => {
      const view = el('div');
      stories.tabs(view, choices.map(key => [labels[key], target => stories.list(target, stories.rows(key === 'weekday' ? inputs[key] : stories.limitList(inputs[key], options)), inputs[key], 7, true)]));
      stories.detail('群聊作息', view);
    }, 'story-footnote'));
  }

  function ranking(box, instance) {
    const input = instance.payload;
    const pool = stories.rows(stories.limitList(input, instance.options));

    const masthead = el('header', 'poster-header pop-masthead ranking-masthead');
    const topbar = stories.headerRail('发言排行');
    const titleRow = el('div', 'pop-masthead-title');
    add(titleRow, el('h2', '', instance.options.title));
    add(masthead, topbar, titleRow);
    if (!pool.length) {
      add(box, masthead);
      return stories.empty(box);
    }

    const podium = el('ol', 'podium');
    podium.setAttribute('aria-label', '发言排行前三条');
    const leaders = pool.slice(0, 3);
    if (leaders.map(row => row.rank).join(',') === '1,2,3') podium.classList.add('podium-classic');
    leaders.forEach(row => {
      const card = el('li', 'podium-card');
      card.dataset.rank = row.rank;
      const member = el('div', 'podium-member');
      add(member, stories.named(row.key, row.name || '群友'), el('strong', '', stories.display(row, input.unit)));
      add(card, member, el('span', 'podium-rank', row.rank == null ? '—' : String(row.rank).padStart(2, '0')));
      add(podium, card);
    });
    const stageArt = el('div', 'pop-bubble podium-stage');
    const leader = leaders[0];
    const stageTop = el('div', 'podium-stage-head');
    const cue = el('div', 'podium-lead');
    const shownCount = Number.isFinite(leader.value) ? number.format(leader.value) : null;
    const reading = el('strong', 'podium-lead-value', shownCount || stories.display(leader, input.unit));
    if (shownCount) {
      reading.style.setProperty('--lead-number-width', String(Math.max(6, shownCount.length)));
      add(reading, el('small', '', '条'));
    }
    add(cue, el('span', '', '本期最高发言量'), reading);
    add(stageTop, emoji('trophy', 'podium-trophy'), cue);
    add(stageArt, stageTop, podium);

    function rankingRow(row) {
      return add(el('li', 'ranking-row'), el('span', 'ranking-number', String(row.rank).padStart(2, '0')),
        stories.named(row.key, row.name || '群友'), el('strong', '', stories.display(row, input.unit)));
    }

    const list = el('ol', 'ranking-list');
    list.setAttribute('aria-label', '领奖台后的发言排行');
    const body = el('div', 'ranking-body');
    const footer = el('div', 'rank-ending rank-ending-paged');
    const readingLine = el('p', 'rank-total-line');
    const controls = el('div', 'story-batch');
    const status = el('span', 'story-batch-number');
    status.setAttribute('aria-live', 'polite');
    const isFlat = window.QQ_STAGE.layout?.viewport === 'flat';
    let firstCount = isFlat ? pool.length : leaders.length;
    let laterCount = 1;
    let index = 0;
    let pages;
    add(controls, status, button('换一批', () => {
      index = (index + 1) % pages;
      paint();
      fitRows();
    }));
    add(footer, readingLine, controls);

    const probe = el('ol', 'ranking-list ranking-probe');
    probe.setAttribute('aria-hidden', 'true');
    probe.inert = true;
    add(probe, rankingRow(pool[3] || pool[0]));
    add(body, stageArt, list, probe);
    add(box, masthead, body, footer);
    paint();
    if (isFlat) return;

    function paint() {
      pages = 1 + Math.ceil((pool.length - firstCount) / laterCount);
      const start = index ? firstCount + (index - 1) * laterCount : 0;
      const end = Math.min(start + (index ? laterCount : firstCount), pool.length);
      const shown = pool.slice(start, end);
      stageArt.hidden = index > 0;
      const entries = index ? shown : shown.slice(leaders.length);
      clear(list);
      entries.forEach(row => add(list, rankingRow(row)));
      list.hidden = !entries.length;
      controls.hidden = pages <= 1;
      status.textContent = `${index + 1} / ${pages}`;
      if (index) readingLine.textContent = `第 ${start + 1}–${end} 位 · 按发言量排序`;
      else if (shown.every(row => Number.isFinite(row.value))) {
        const combined = shown.reduce((sum, row) => sum + row.value, 0);
        readingLine.textContent = `前 ${shown.length} 位合计发言 ${number.format(combined)} 条`;
      } else readingLine.textContent = '按报告期发言量排序';
    }

    function fitRows() {
      if (!body.clientHeight) return;
      const rowHeight = probe.firstElementChild.getBoundingClientRect().height;
      if (!rowHeight) return;
      const insets = probe.offsetHeight - probe.firstElementChild.offsetHeight;
      const gap = parseFloat(getComputedStyle(body).rowGap) || 0;
      const capacity = Math.max(1, Math.floor((body.clientHeight - insets) / (rowHeight + 1)));
      const first = stageArt.hidden ? firstCount : Math.min(pool.length, leaders.length +
        Math.max(0, Math.floor((body.clientHeight - stageArt.offsetHeight - gap - insets) / (rowHeight + 1))));
      if (capacity === laterCount && first === firstCount) return;
      const anchor = index ? firstCount + (index - 1) * laterCount : 0;
      firstCount = first;
      laterCount = capacity;
      if (index) index = 1 + Math.floor((anchor - firstCount) / laterCount);
      paint();
    }

    const observer = new ResizeObserver(() => {
      if (!body.isConnected) observer.disconnect();
      else fitRows();
    });
    observer.observe(body);
    observer.observe(probe);
  }

  function quip(text) {
    return el('p', 'quip', text);
  }

  function pairs(box, instance) {
    const rows = stories.rows(stories.limitList(instance.payload, instance.options));
    const masthead = el('header', 'poster-header pop-masthead pairs-masthead');
    const topbar = stories.headerRail('@ 与回复 · 含单向互动');
    const titleRow = el('div', 'pop-masthead-title');
    add(titleRow, el('h2', '', instance.options.title));
    add(masthead, topbar, titleRow);
    if (!rows.length) {
      add(box, masthead);
      return stories.empty(box);
    }

    const panel = el('div', 'pair-row pair-headline');
    const count = el('strong', 'pair-count');
    const leftFace = el('div', 'pair-person pair-person-left');
    const rightFace = el('div', 'pair-person pair-person-right');
    add(panel,
      emoji('cool', 'pair-shush'),
      emoji('laugh', 'pair-laugh'),
      emoji('speech', 'pair-speech'),
      leftFace,
      rightFace,
      count
    );
    const more = el('ul', 'pair-list');
    let selectedPair;
    function pairChoice(row) {
      const control = button('', () => showPair(row, control), 'pair-choice');
      add(control, stories.named(row.a, row.a_name, 'pair-choice-left'),
        el('strong', 'pair-choice-count', stories.display(row, instance.payload?.unit)),
        stories.named(row.b, row.b_name, 'pair-choice-right'));
      const item = el('li');
      add(item, control);
      control.setAttribute('aria-pressed', 'false');
      return item;
    }
    function showPair(row, control) {
      selectedPair = row;
      more.querySelectorAll('.pair-choice').forEach(choice => choice.setAttribute('aria-pressed', 'false'));
      control.setAttribute('aria-pressed', 'true');
      clear(leftFace);
      clear(rightFace);
      for (const [face, pid, name] of [[leftFace, row.a, row.a_name], [rightFace, row.b, row.b_name]]) {
        const plate = el('span', 'pair-nameplate', name || '群友');
        plate.title = plate.textContent;
        add(face, stories.portrait(pid, name), plate);
      }
      count.textContent = stories.display(row, instance.payload?.unit);
      window.QQ_POP_MOTION.refresh(count);
    }
    const body = el('div', 'comic-board');
    const choices = el('div', 'pair-candidates');
    stories.batch(choices, rows, 6, pairChoice, {
      wall: more, minSize: 4, minLastSize: 4,
      onPage: visible => {
        const index = Math.max(0, visible.indexOf(selectedPair));
        showPair(visible[index], more.children[index].firstElementChild);
      }
    });
    add(body, panel, add(el('p', 'pair-help asterisk-label'), stories.asterisk(), '点一对群友，换他们上场'), choices);
    add(box, masthead, body);
  }

  function navigation(index, scenes, scope) {
    const nav = el('nav', 'page-nav');
    nav.setAttribute('aria-label', '报告翻页');
    const previous = button(iconText('', 'left'), () => stage.goTo(index - 1), 'nav-arrow');
    const next = button(iconText('', 'right'), () => stage.goTo(index + 1), 'nav-arrow');
    previous.setAttribute('aria-label', '上一页');
    next.setAttribute('aria-label', '下一页');
    previous.disabled = index === 0;
    next.disabled = index === scenes.length - 1;
    const position = button(String(index + 1).padStart(2, '0') + ' / ' + String(scenes.length).padStart(2, '0'), () => {
      const contents = el('div', 'person-picker-list');
      scenes.forEach((scene, i) => {
        const title = scene.modules.find(inst => inst.module)?.options?.title || '报告';
        add(contents, button(String(i + 1).padStart(2, '0') + ' · ' + title, () => {
          contents.closest('dialog').close();
          stage.goTo(i, { instant: true });
        }));
      });
      stories.detail('报告目录', contents);
    }, 'page-position page-index');
    position.setAttribute('aria-label', '打开报告目录');
    add(nav, previous, position, next);
    if (scope === 'person' && groupLayout && privacy(data)) {
      const back = button('返回群聊', closePerson, 'personal-return');
      const change = button('换位群友', event => pickMember(false, event.currentTarget), 'personal-return');
      back.dataset.memberPicker = 'return';
      change.dataset.memberPicker = 'open';
      add(nav, back, change);
    }
    return nav;
  }

  let storyObserver;
  let storyFitFrame = 0;
  const changedStories = new Set();

  document.addEventListener('storycontentchange', event => {
    const slot = event.target.closest('.story-slot');
    if (slot) fitStory(slot);
  });

  function fitStory(slot, reset = false) {
    const scene = slot.parentElement;
    const story = slot.firstElementChild;
    const fits = () => story.offsetTop + story.offsetHeight <= slot.clientHeight + 1;
    scene.toggleAttribute('data-short-reading', scene.clientHeight <= 730);
    // Spacing is measured in container widths, so a wider phone needs more height.
    scene.toggleAttribute('data-low-reading', scene.clientHeight < scene.clientWidth * 1.6);
    if (reset) delete scene.dataset.storyDensity;
    if (!fits()) scene.dataset.storyDensity = 'compact';
    stories.fitBatches(slot, fits, reset);
    // Use the height left after the byline, footer and statistics to show whole lines.
    const preview = slot.querySelector('.personal-record-preview');
    if (preview?.clientHeight) {
      const quote = preview.firstElementChild;
      const lineHeight = parseFloat(getComputedStyle(quote).lineHeight);
      quote.style.setProperty('--record-lines', Math.max(1, Math.floor(preview.clientHeight / lineHeight)));
    }
  }

  window.addEventListener('reportreadingresize', () => {
    document.querySelectorAll('#deck > .sc > .story-slot').forEach(slot => fitStory(slot, true));
  });

  function watchStory(story, slot) {
    if (!window.ResizeObserver) return;
    storyObserver ||= new ResizeObserver(entries => {
      for (const { target } of entries) {
        const slot = target.closest('.story-slot');
        if (slot) changedStories.add(slot);
      }
      if (storyFitFrame) return;
      storyFitFrame = requestAnimationFrame(() => {
        storyFitFrame = 0;
        for (const slot of changedStories) if (slot.isConnected) fitStory(slot);
        changedStories.clear();
      });
    });
    storyObserver.observe(story);
    storyObserver.observe(slot);
  }

  function render(snapshot, theme, layout) {
    if (data !== snapshot) {
      selectedMember = '';
      groupLayout = null;
      readerRequests.clear();
    }
    data = snapshot;
    manifest = theme;
    resultBands = [];
    if (layout.scope !== 'person') groupLayout = layout;
    const deck = document.getElementById('deck');
    storyObserver?.disconnect();
    clear(deck);
    deck.dataset.viewport = layout.viewport || '';
    if (layout.scope === 'person' && layout.member && privacy(data)) deck.dataset.readerMember = layout.member;
    else delete deck.dataset.readerMember;
    layout.scenes.forEach((scene, index, scenes) => {
      const page = el('section', 'sc');
      page.dataset.scene = scene.id;
      page.dataset.tier = scene.tier;
      page.dataset.m = scene.motion.css;
      page.dataset.gb = scene.groupBoundary;
      page.dataset.group = scene.group;
      const instance = scene.modules.find(item => item.module);
      const footer = el('footer', 'page-footer');
      let story;
      if (instance) {
        const spec = manifest.modules[instance.module];
        page.dataset.renderer = spec.renderer;
        page.classList.add('scene-' + spec.renderer);
        if (spec.scope === 'person') page.classList.add('personal-sc');
        const { box, result } = moduleNode(instance, layout);
        story = box;
        if (layout.viewport === 'flat') add(page, story);
        else {
          const slot = el('div', 'story-slot');
          story.dataset.verifyWidth = 'story';
          add(slot, story);
          add(page, slot);
          watchStory(story, slot);
        }
        if (result) {
          page.classList.add('has-item-result');
          add(footer, result);
        }
      }
      if (layout.viewport !== 'flat') add(footer, navigation(index, scenes, layout.scope));
      if (index === scenes.length - 1) {
        const credits = el('div', 'credits');
        add(credits, reportCredit(data.attribution));
        add(footer, credits);
      }
      add(page, footer);
      add(deck, page);
    });
  }

  let returnPage = 0;
  let routeVersion = 0;

  function openMember(pid) {
    if (stage.layout.scope !== 'person') returnPage = Math.max(0, stage.current());
    location.hash = 'personal/' + encodeURIComponent(pid);
  }

  function openSelf(event) {
    if (!privacy(data) || !data.personalLayout || !data.roster?.length) return;
    if (selectedMember) openMember(selectedMember);
    else pickMember(false, event.currentTarget);
  }

  function loadReader(pid) {
    if (!data.readerUrl || Object.values(data.reader?.outputs || {}).some(output => output.rows?.[pid])) return Promise.resolve();
    if (!readerRequests.has(pid)) {
      const snapshot = data;
      const request = fetch(snapshot.readerUrl + encodeURIComponent(pid)).then(async response => {
        if (!response.ok) throw new Error('无法读取此成员的预览');
        const reader = await response.json();
        snapshot.reader ||= { outputs: {} };
        for (const [source, output] of Object.entries(reader.outputs || {})) {
          const current = snapshot.reader.outputs[source];
          if (current) Object.assign(current.rows, output.rows);
          else snapshot.reader.outputs[source] = output;
        }
      }).catch(error => {
        if (readerRequests.get(pid) === request) readerRequests.delete(pid);
        throw error;
      });
      readerRequests.set(pid, request);
    }
    return readerRequests.get(pid);
  }

  function pickMember(asSelf, opener) {
    if (!privacy(data) || !data.roster?.length || (!asSelf && !data.personalLayout)) return;
    const list = el('div', 'person-picker');
    const search = el('input', 'person-picker-search');
    search.type = 'search';
    search.dataset.memberPicker = 'search';
    search.placeholder = data.addressing === 'uin' && (!data.provider || data.provider === 'napcat') && !(data.privacy?.hide || []).includes('uin') ? '搜索群友昵称或 QQ 号' : '搜索群友昵称';
    search.setAttribute('aria-label', '搜索群友');
    const results = el('div', 'person-picker-list');
    const status = el('p', 'person-picker-status');
    status.setAttribute('role', 'status');
    status.dataset.memberPicker = 'status';
    let limit = 12;
    let busy = false;
    const more = button('显示更多', () => { limit += 12; draw(); });
    const dialog = stories.detail(asSelf ? '找到自己' : '选一位群友', list, { opener });
    dialog.dataset.memberPicker = 'dialog';
    const viewport = window.visualViewport;
    const syncViewport = () => {
      dialog.style.setProperty('--picker-height', (viewport?.height || window.innerHeight) + 'px');
      dialog.style.setProperty('--picker-offset', (viewport?.offsetTop || 0) + 'px');
    };
    syncViewport();
    viewport?.addEventListener('resize', syncViewport);
    viewport?.addEventListener('scroll', syncViewport);
    dialog.addEventListener('close', () => {
      viewport?.removeEventListener('resize', syncViewport);
      viewport?.removeEventListener('scroll', syncViewport);
    }, {once: true});
    const snapshot = data;
    async function choose(person) {
      if (busy) return;
      if (!asSelf) {
        dialog.close();
        openMember(person.pid);
        return;
      }
      busy = true;
      status.textContent = '正在读取个人结果…';
      try {
        await loadReader(person.pid);
        if (!dialog.open || snapshot !== data) return;
        selectedMember = person.pid;
        dialog.close();
        resultBands.forEach(paint => paint());
        const page = stage.deck?.children[stage.current()];
        page?.querySelector('.item-result-action')?.focus({ preventScroll: true });
      } catch {
        status.textContent = '暂时无法读取这位群友的结果，请重试。';
      } finally {
        busy = false;
      }
    }
    let matches = [];
    function draw() {
      clear(results);
      const query = search.value.trim().toLowerCase();
      const matchNumber = data.addressing === 'uin' && (!data.provider || data.provider === 'napcat') && !(data.privacy?.hide || []).includes('uin');
      const numberOf = person => String(person.address || person.pid || '');
      const numericQuery = matchNumber && /^\d+$/.test(query);
      matches = data.roster.filter(person => String(person.name || '').toLowerCase().includes(query)
        || (numericQuery && numberOf(person).includes(query)));
      if (numericQuery) matches.sort((a, b) => Number(numberOf(b) === query) - Number(numberOf(a) === query));
      for (const person of matches.slice(0, limit)) {
        const choice = button('', () => choose(person), 'person-picker-choice');
        choice.dataset.memberPicker = 'option';
        choice.dataset.pid = person.pid;
        const marked = person.pid === selectedMember;
        const current = stage.layout.scope === 'person' && person.pid === stage.layout.member;
        const states = [marked ? '已标记为我' : '', current ? '当前查看' : ''].filter(Boolean);
        const action = states.join(' · ') || (asSelf ? '这是我' : '查看');
        choice.setAttribute('aria-label', (person.name || '群友') + '，' + action);
        add(choice, stories.named(person.pid, person.name), el('span', 'person-picker-action',
          !states.length && !asSelf ? iconText(action, 'up-right') : action));
        if (numericQuery && numberOf(person).includes(query)) {
          const number = el('small', 'person-picker-number', numberOf(person));
          const identity = choice.querySelector('.member-label');
          if (identity) add(identity, number);
        }
        add(results, choice);
      }
      more.hidden = matches.length <= limit;
      status.textContent = matches.length ? '' : '没有找到符合条件的群友。';
    }
    search.oninput = () => { limit = 12; draw(); };
    search.onkeydown = event => {
      if (event.key === 'Enter' && !event.isComposing && matches.length === 1) {
        event.preventDefault();
        choose(matches[0]);
      }
    };
    add(list, search, status, add(el('div', 'person-picker-scroll'), results, more));
    draw();
  }

  function closePerson() {
    history.replaceState(null, '', location.pathname + location.search);
    onRoute();
  }

  async function onRoute() {
    const request = ++routeVersion;
    if (!data || !groupLayout || groupLayout.viewport === 'flat') return;
    const route = /^#personal[\/]([^/]+)$/.exec(location.hash);
    if (!route) {
      if (stage.layout.scope !== 'person') return;
      window.__REPORT_LAYOUT__ = groupLayout;
      stage.start();
      stage.goTo(returnPage, { instant: true });
      return;
    }
    if (!privacy(data) || !data.personalLayout) return;
    let pid;
    try {
      pid = decodeURIComponent(route[1]);
    } catch {
      return;
    }
    const person = data.roster?.find(row => String(row.pid) === pid);
    if (!person) return;
    const snapshot = data;
    try {
      await loadReader(pid);
      if (request !== routeVersion || snapshot !== data) return;
      const scenes = stage.personalScenes(person.pid);
      if (!scenes.length) return;
      window.__REPORT_LAYOUT__ = { ...data.personalLayout, scope: 'person', member: person.pid, scenes };
      stage.start();
      stage.goTo(0, { instant: true });
    } catch {
      stories.detail('个人回顾', el('p', '', '暂时无法载入此成员的回顾。'));
    }
  }

  window.addEventListener('hashchange', onRoute);

  window.QQ_THEME = {
    render,
    destroy() {
      storyObserver?.disconnect();
      window.QQ_POP_MOTION.clear();
      clear(document.getElementById('deck'));
      document.querySelectorAll('.story-dialog').forEach(node => node.remove());
    }
  };
  if (window.__REPORT_BOOT_MANUAL__) {
    stage.start();
    if (location.hash) onRoute();
  }
})();
