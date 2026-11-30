(function () {
  'use strict';

  const { el, add, clear } = window.QQ_UTIL;
  const number = new Intl.NumberFormat('zh-CN');
  const day = new Intl.DateTimeFormat('sv-SE', { timeZone: 'Asia/Shanghai' });
  const surfaces = {
    stickers: '表情包使用记录', cloud: '群聊词频', 'long-memes': '群聊表达', repeat: '聊天现场', names: '出现过的名字',
    habits: '群友代表词', inventory: '表情包用量', actions: '拍、戳与其他动作', calendar: '每天的消息和发言人数',
    memes: '反复出现的表达', newcomers: '有记录的入群事件', map: '按群聊行为分组',
    surge: '单日高频词', numeric: '反复出现的数字表达', replies: '引用回复与 @ 提及', lengths: '每条消息的字数',
    shared: '先后用过同一张图', links: '链接、卡片与内容来源', faces: '聊天记录里的小表情',
    longreads: '聊天原文选集', oldreplies: '被再次引用的旧消息', forward: '顶层合并聊天记录',
    'details-language': '语言数据总览', 'details-social': '互动数据总览', 'details-media': '媒体数据总览',
    ending: '群聊纪念卡', hours: '24 小时消息分布'
  };

  const unavailable = new Set(['insufficient', 'not_applicable', 'not_computed', 'missing', 'suppressed']);
  const unicodeArt = {
    '😂': 'laugh', '🤣': 'rofl', '😎': 'cool', '🤯': 'exploding-head',
    '🥳': 'party', '🎉': 'confetti', '✨': 'sparkles', '👀': 'eyes',
    '🤫': 'shush', '🫠': 'melt', '🍿': 'popcorn', '🎬': 'clapper',
    '🤝': 'handshake', '⚡': 'bolt', '🦉': 'owl', '🏆': 'trophy'
  };
  const valid = row => row && !unavailable.has(row.state) && row.ok !== false;
  const editorialNotes = {
    volume: '消息条数、开口天数和文字量，记的是这段时间的不同侧面。',
    ranking: '按发言数排开。同一名次可以站不止一个人。',
    hours: '点一下曲线，就能看见这一小时有多少条消息。',
    stickers: '翻翻常出场的表情包，也看看每张图有多少人用过。',
    cloud: '点一个词，查看它的次数和已有的原话。',
    'long-memes': '点一句，展开原话和出现记录。',
    repeat: '看一句话怎么起头，又有多少群友接了下去。',
    names: '这里收集的是报告期间实际出现过的群内名字。',
    habits: '点开一张口头禅，看看是谁常用这个词。',
    pairs: '把私下的默契留给本人。这页只记群里的回复和提及。',
    inventory: '用过的种类、发送数量和使用密度，各有各的榜首。',
    actions: '拍一拍、戳一戳，跟普通文字发言分开看。',
    calendar: '从最热闹的一天翻起，再看看当月几位发言最多的群友。',
    memes: '有些句子经常出场，往回翻还能看见原话。',
    newcomers: '从有记录的入群事件开始，看看后来有没有开口。',
    map: '切换两组坐标，点头像查看群友的聊天数据。',
    surge: '比较某个词那天的次数和自己的平时水平。',
    numeric: '这些数字来自原消息。点开记录看看它们有多常出现。',
    replies: '发出引用和收到引用分开排，也能顺着头像看回复去向。',
    lengths: '每条消息有多长，和一共发了多少条，是两种读法。',
    shared: '这里记下同一张图在两位群友手里先后出现的间隔。',
    links: '从实际分享过的链接、卡片和来源里翻一翻。',
    faces: 'QQ 自带表情和 Unicode Emoji 分开统计。',
    longreads: '挑一位作者，把被聊天窗口折起来的话展开。',
    oldreplies: '沿着原消息和引用的两个日期，看一句话隔多久又被带回来。',
    forward: '看看转发在全群消息里占多少，以及这些转发都由谁发出。',
    'details-language': '点开一张卡，看看群友怎么用标点、颜文字和语气词。',
    'details-social': '按项目分开看回复、提及和复读，不把不同口径相加。',
    'details-media': '这里分别记素材种类、发送记录与大小。点开可以看各自口径。',
    ending: '这段时间留下的消息、词语和表情，收在这一页。',
    'my-identity': '从你发了多少话、开口多少天开始翻。',
    'my-gallery': '翻翻你发过的图和表情，每一类都有自己的计数。',
    'my-expressions': '这些词和句子来自你在这段时间的发言。',
    'my-rhythm': '先看最常开口的时段，也能切到星期和月份。',
    'my-connections': '这几位常和你出现在同一条回复或提及记录里。',
    'my-lengths': '沿着字数分布看看，你通常是一句说完，还是慢慢展开。',
    'my-repetition': '从自己起头和接别人话的片段里各翻几条。',
    'my-records': '挑一条长消息、一次连发，或者某天明显变多的词来读。',
    'my-extras': '从常出现的时段，到发言、提及和分享留下的记录。',
    'my-closing': '把这段时间你的几项记录留在这张纪念卡上。'
  };
  const rows = payload => (payload?.rows || payload?.pairs || payload?.words || payload?.records ||
    payload?.bins || payload?.points || payload?.checks || payload?.edges || payload?.cells || []).filter(valid);
  const label = row => row?.name || row?.label || row?.word || row?.text || row?.x || '—';
  const display = (row, unit = '') => {
    if (!valid(row)) return '—';
    return row.display ?? (typeof row.value === 'number' ? number.format(row.value) + unit : row.value ?? '—');
  };
  const fmt = value => Number.isFinite(value) ? number.format(value) : '—';
  const date = ts => Number.isFinite(ts) && ts > 0 ? day.format(ts) : '—';
  const contextName = (data, pid) => data.roster?.find(person => String(person.pid) === String(pid))?.name || '群友';

  function portrait(pid, name, className = '') {
    const first = Array.from(String(name || '群友'))[0];
    const frame = el('span', ('member-portrait ' + className).trim());
    frame.setAttribute('aria-hidden', 'true');
    const source = pid == null ? '' : window.QQ_STAGE.avatarUrl(pid);
    if (!source) {
      frame.textContent = first;
      return frame;
    }
    const image = el('img');
    image.src = source;
    image.alt = '';
    image.referrerPolicy = 'no-referrer';
    image.onerror = () => { frame.textContent = first; };
    add(frame, image);
    return frame;
  }

  function named(pid, name, className = '') {
    const person = el('span', ('member-label ' + className).trim());
    const label = el('span', 'member-label-text', name || '群友');
    label.title = label.textContent;
    add(person, portrait(pid, name), label);
    return person;
  }

  function icon(name, className = '') {
    const img = el('img', 'emoji ' + className);
    img.src = window.__REPORT_ASSETS__?.['assets/emoji/' + name + '.png'] || './assets/emoji/' + name + '.png';
    img.alt = '';
    img.draggable = false;
    return img;
  }

  function button(text, action, className = 'story-action') {
    const b = el('button', className, text);
    b.type = 'button';
    b.onclick = action;
    return b;
  }

  function detail(title, content) {
    const dialog = el('dialog', 'story-dialog');
    dialog.setAttribute('aria-label', title);
    const close = button('关闭', () => dialog.close());
    const head = el('header', 'story-dialog-head');
    add(head, el('h3', '', title), close);
    add(dialog, head, content);
    dialog.addEventListener('close', () => dialog.remove(), { once: true });
    dialog.addEventListener('cancel', event => {
      event.preventDefault();
      dialog.close();
    });
    dialog.addEventListener('keydown', event => {
      if (event.key !== 'Escape') return;
      event.preventDefault();
      event.stopPropagation();
      dialog.close();
    });
    document.body.append(dialog);
    dialog.showModal();
    return dialog;
  }

  function note(box, text) {
    if (text) add(box, el('p', 'note', text));
  }

  function commentary(instance, slot, fallback, owner = '') {
    const text = instance.copy?.texts?.[owner]?.[slot] || fallback;
    const strip = el('aside', 'editorial-note');
    add(strip, el('p', '', text));
    return strip;
  }

  function editorial(instance, kind, owner = '') {
    const fallback = editorialNotes[kind];
    return fallback ? commentary(instance, 'commentary', fallback, owner) : null;
  }

  function empty(box) {
    note(box, '当前范围没有可展示的记录。');
  }

  function textBlock(text) {
    return el('blockquote', 'story-quote', text || '原文未提供');
  }

  function headerRail(label, trailing) {
    const rail = el('div', 'poster-header-rail');
    add(rail, el('p', 'section-label', label), trailing);
    return rail;
  }

  function heading(box, title, kind) {
    const labelText = surfaces[kind] || '群聊回顾';
    const head = el('header', 'electric-heading poster-header');
    const heading = el('h2', '', title);
    if (kind === 'ending' && title === '散会。等会儿群里见。') {
      clear(heading);
      add(heading, el('span', '', '散会。'), el('span', '', '等会儿'), el('span', '', '群里见。'));
    }
    add(head, headerRail(labelText), heading);
    add(box, head);
  }

  function tabs(box, options, personalResult) {
    const views = options.filter(option => option[1]);
    if (!views.length) return empty(box);
    function draw([, render, metric], target) {
      render(target);
      if (metric) personalResult?.select(metric);
    }
    if (views.length === 1) {
      draw(views[0], box);
      return;
    }
    const controls = el('div', 'story-tabs');
    const pane = el('div', 'story-pane');
    const select = index => {
      [...controls.children].forEach((b, j) => b.setAttribute('aria-pressed', String(index === j)));
      clear(pane);
      draw(views[index], pane);
      window.QQ_POP_MOTION.refresh(pane);
    };
    views.forEach(([name], i) => add(controls, button(name, () => select(i), 'story-tab')));
    add(box, controls, pane);
    select(0);
  }

  function batch(box, items, size, paint, { balanceLast = false, wall = el('div', 'story-wall'), onPage } = {}) {
    if (!items.length) return empty(box);
    const starts = Array.from({ length: Math.ceil(items.length / size) }, (_, index) => index * size);
    if (balanceLast && starts.length > 1 && items.length - starts.at(-1) === 1) starts[starts.length - 1]--;
    let page = 0;
    const count = el('span', 'story-batch-number');
    function draw() {
      clear(wall);
      const start = starts[page];
      const visible = items.slice(start, starts[page + 1]);
      visible.forEach((row, i) => add(wall, paint(row, start + i, i)));
      count.textContent = (page + 1) + ' / ' + starts.length;
      onPage?.(visible);
    }
    add(box, wall);
    if (items.length > size) {
      const control = el('div', 'story-batch');
      add(control, count, button('换一批', () => {
        page = (page + 1) % starts.length;
        draw();
        wall.scrollTop = 0;
        window.QQ_POP_MOTION.refresh(wall);
      }));
      add(box, control);
    }
    draw();
  }

  function list(box, items, payload, limit = 6) {
    if (!items.length) return empty(box);
    const group = el('ul', 'story-list');
    items.slice(0, limit).forEach(row => {
      const line = el('li', 'story-list-row');
      const text = row.a_name ? row.a_name + ' ＋ ' + (row.b_name || '群友') : label(row);
      const pid = row.pid ?? row.key;
      const person = row.name && window.QQ_STAGE.data?.roster?.some(member => String(member.pid) === String(pid));
      add(line, person ? named(pid, text) : el('span', '', text), el('strong', '', display(row, payload?.unit)));
      add(group, line);
    });
    add(box, group);
    if (items.length > limit) add(box, button('查看完整记录', () => {
      const content = el('div');
      list(content, items, payload, items.length);
      detail('完整记录', content);
    }));
  }

  function facts(box, entries) {
    const list = el('dl', 'story-facts');
    for (const [name, value] of entries) {
      if (value == null || value === '') continue;
      const pair = el('div', 'story-fact');
      const reading = el('dd');
      add(reading, value instanceof Node ? value : document.createTextNode(String(value)));
      add(pair, el('dt', '', String(name)), reading);
      add(list, pair);
    }
    if (list.children.length) add(box, list);
  }

  function media(row, data, caption, alternatives = []) {
    const urls = [...new Set([data.media?.images?.[row?.md5 || row?.key], row?.imageUrl, ...alternatives])]
      .filter(url => typeof url === 'string' && url);
    const frame = el('div', 'story-image');
    const missing = () => {
      clear(frame);
      add(frame, el('div', 'photo-placeholder'), el('span', '', '原图未随报告提供'));
    };
    if (urls.length) {
      const img = el('img');
      img.src = urls.shift();
      img.alt = caption;
      img.referrerPolicy = 'no-referrer';
      img.onerror = () => {
        if (urls.length) img.src = urls.shift();
        else missing();
      };
      add(frame, img);
    } else missing();
    return frame;
  }

  function stickers(box, p, input, data, kind, source, context) {
    const items = rows(p).slice(0, context?.visibleCount ?? 50);
    if (!items.length) return empty(box);
    const wall = el('div', 'sticker-wall');
    const top = items[0];
    add(wall, posterCounter('heart', '使用最多的一张', fmt(top.value) + ' 次',
      Number.isFinite(top.users) ? fmt(top.users) + ' 人用过' : ''));
    batch(wall, items, 9, (row, index) => {
      const tile = button('', () => {
        const body = el('div', 'story-image-detail');
        add(body, media(row, data, '群聊表情包'));
        facts(body, [['使用次数', fmt(row.value) + ' 次'], ['使用人数', row.users],
          ['首次观测', date(row.first_ts)], ['最后观测', date(row.last_ts)]]);
        if (row.members?.length) {
          const cast = el('div', 'gallery-cast');
          row.members.slice(0, 6).forEach(pid => add(cast, portrait(pid, contextName(data, pid))));
          add(body, cast);
        }
        detail('表情包使用记录', body);
      }, 'sticker-print');
      tile.setAttribute('aria-label', '第 ' + (index + 1) + ' 张表情包，使用 ' + fmt(row.value) + ' 次');
      const stats = el('div', 'sticker-print-stats');
      add(stats, el('span', '', String(index + 1).padStart(2, '0')),
        el('strong', '', fmt(row.value) + ' 次'));
      const image = data.media?.images?.[row.md5 || row.key] || row.imageUrl;
      add(tile, image ? media(row, data, '群聊表情包') : el('span', 'sticker-print-unavailable', '原图未收录'), stats);
      return tile;
    }, {balanceLast: true});
    add(box, wall);
  }

  function posterCounter(glyph, caption, value, foot) {
    const ribbon = el('div', 'poster-counter');
    const copy = el('div', 'poster-counter-copy');
    add(copy, el('span', '', caption), el('strong', '', value), foot ? el('small', '', foot) : null);
    add(ribbon, icon(glyph), copy);
    return ribbon;
  }

  function cloud(box, p, input, data) {
    function words(target, payload) {
      const values = rows(payload).slice(0, 24);
      if (!values.length) return empty(target);
      const cloud = el('div', 'word-blackboard');
      const tokens = el('div', 'word-tokens');
      const evidence = el('div', 'word-evidence');
      const title = el('strong');
      const count = el('span', 'word-frequency');
      const quotes = el('div', 'word-quotes');
      const cast = el('div', 'gallery-cast');
      const copy = el('div', 'word-evidence-copy');
      const head = el('header', 'word-evidence-head');
      add(head, title, count);
      add(copy, head, quotes, cast);
      add(evidence, copy);
      function paint(r) {
        title.textContent = r.word || label(r);
        count.textContent = Number.isFinite(r.value) ? fmt(r.value) + ' 次' : display(r);
        const samples = [...new Set([...(r.samples || []), r.sample].filter(text => typeof text === 'string' && text.trim()))];
        clear(quotes);
        for (const text of samples.slice(0, 3)) {
          const bubble = button(text, () => detail('聊天原话', textBlock(text)), 'word-sample');
          bubble.title = text;
          add(quotes, bubble);
        }
        if (!samples.length) add(quotes, el('p', 'word-no-sample', '这条没有随报告提供聊天示例'));
        clear(cast);
        (r.senders || []).slice(0, 4).forEach(item => {
          const pid = item.pid ?? item;
          add(cast, portrait(pid, contextName(data, pid)));
        });
      }
      const buttons = values.map((r, index) => {
        const word = button(r.word || label(r), () => {
          buttons.forEach(b => b.setAttribute('aria-pressed', String(b === word)));
          paint(r);
          window.QQ_POP_MOTION.refresh(evidence);
        }, 'word-token');
        word.dataset.tier = index === 0 ? 'lead' : index < 4 ? 'high' : index < 9 ? 'middle' : 'tail';
        word.setAttribute('aria-label', (r.word || label(r)) + '，' + display(r));
        word.title = r.word || label(r);
        add(tokens, word);
        return word;
      });
      add(cloud, icon('megaphone', 'word-board-art'), tokens);
      const sheet = el('div', 'word-sheet');
      add(sheet, cloud, evidence);
      add(target, sheet);
      buttons[0].click();
    }
    tabs(box, [['原始词频', target => words(target, p)],
      ['连续复读计一次', rows(input.dedup).length && (target => words(target, input.dedup))]]);
  }

  function repeat(box, p, input, data, kind, source, context) {
    const values = rows(p);
    if (!values.length) return empty(box);
    const longest = Math.max(0, ...values.map(row => row.durationSeconds || 0));
    const snippet = (row, index, position) => {
      const entry = el('article', 'electric-repeat-entry');
      const excerpt = label(row);
      const summary = String(display(row));
      if (position === 0) add(entry, icon('shock', 'electric-repeat-face'));
      const more = button('展开', () => {
        const content = el('div');
        add(content, textBlock(excerpt));
        note(content, summary);
        if (row.members?.length) {
          add(content, el('p', 'section-label', '参与这段复读'));
          const members = el('div', 'member-cast dialog-cast');
          row.members.forEach(pid => add(members, named(pid, contextName(data, pid))));
          add(content, members);
        }
        detail('复读片段', content);
      }, 'electric-repeat-more');
      more.setAttribute('aria-label', '展开复读片段 ' + (index + 1));
      const meta = el('div', 'electric-repeat-meta');
      add(meta, el('strong', '', fmt(row.value) + ' 条'),
        Number.isFinite(row.senders) ? el('span', '', fmt(row.senders) + ' 人参与') : null, more);
      const person = el('div', 'electric-repeat-byline');
      if (row.initiator != null) {
        add(person, el('span', '', '起头'), named(row.initiator, row.initiatorName || contextName(data, row.initiator)));
      }
      if (Number.isFinite(row.ts) && row.ts > 0) add(person, el('time', '', date(row.ts)));
      const evidence = el('div', 'repeat-evidence');
      if (row.members?.length) {
        const cast = el('div', 'repeat-cast-preview');
        row.members.slice(0, 4).forEach(id => {
          const name = contextName(data, id);
          const avatar = portrait(id, name);
          avatar.title = name;
          add(cast, avatar);
        });
        add(evidence, cast);
      }
      const seconds = row.durationSeconds;
      if (Number.isFinite(seconds) && seconds > 0) {
        const duration = seconds >= 60 ? fmt(Math.round(seconds / 60)) + ' 分钟' : fmt(seconds) + ' 秒';
        add(evidence, el('span', '', '持续约 ' + duration));
        const track = el('span', 'repeat-duration-track');
        track.title = '与榜内最长复读片段相比';
        track.setAttribute('aria-hidden', 'true');
        const fill = el('i');
        fill.style.width = seconds / longest * 100 + '%';
        add(track, fill);
        add(evidence, track);
      }
      add(entry, textBlock(excerpt), meta, person.children.length ? person : null,
        evidence.children.length ? evidence : null);
      return entry;
    };
    tabs(box, [
      ['复读现场', target => batch(target, values, 3, snippet, { balanceLast: true }), ['meme.repeat::personal', '复读', '起头段数排名']],
      ['起头的人', rows(input.start).length && (target => list(target, rows(input.start), input.start)), ['meme.repeatInitiators::main', '起头段数']],
      ['接过的人', rows(input.follow).length && (target => list(target, rows(input.follow), input.follow)), ['meme.repeatFollowers::main', '接着复读的次数']]
    ], context?.personalResult);
  }

  function nameCards(box, p, input, data) {
    const values = rows(p).filter(row => row.names?.length);
    if (!values.length) return empty(box);
    const peakMessages = Math.max(0, ...values.map(row => row.messageCount || 0));
    batch(box, values, 4, (row, index) => {
      const plate = el('article', 'name-sticker name-plate');
      const name = label(row);
      const head = el('header', 'name-card-header');
      add(head, named(row.key, name, 'name-plate-head'));
      const open = button('全部名字', () => {
        const view = el('div');
        row.names.forEach(text => add(view, textBlock(text)));
        detail(name, view);
      }, 'story-action name-card-detail');
      add(head, open);
      add(plate, head);
      const tape = el('div', 'name-tape');
      const variants = el('div', 'name-variants');
      row.names.slice(0, 3).forEach(text => {
        const alias = el('span', '', text);
        alias.title = text;
        add(variants, alias);
      });
      add(tape, variants, index === 0 ? icon('speech', 'name-stamp') : null);
      add(plate, tape);
      const stats = el('div', 'name-ticket-meta');
      add(stats, el('strong', '', fmt(row.names.length) + ' 个名字'));
      if (Number.isFinite(row.messageCount)) {
        if (peakMessages > 0) {
          const track = el('span', 'name-message-track');
          track.title = '与本榜发言最多的成员相比';
          track.setAttribute('aria-hidden', 'true');
          const fill = el('i');
          fill.style.width = row.messageCount / peakMessages * 100 + '%';
          add(track, fill);
          add(stats, track);
        }
        add(stats, el('span', '', '发言 ' + fmt(row.messageCount) + ' 条'));
      }
      add(plate, stats);
      return plate;
    });
  }

  function actions(box, p, input, data, kind, source, context) {
    const verbs = rows(input.verbs).filter(row => row.value > 0);
    if (verbs.length) {
      const breakdown = el('section', 'action-breakdown');
      const total = verbs.reduce((sum, row) => sum + row.value, 0);
      const track = el('div', 'action-breakdown-track');
      track.setAttribute('aria-hidden', 'true');
      const legend = el('div', 'action-breakdown-legend');
      verbs.forEach((row, index) => {
        const color = ['#dcfa61', '#ff9a65', '#c4a7fa', '#9feee1', '#ffe17e'][index % 5];
        const fill = el('span');
        fill.style.flexBasis = row.value / total * 100 + '%';
        fill.style.backgroundColor = color;
        const item = el('span');
        item.title = label(row) + ' · ' + fmt(row.value) + ' 次';
        const mark = el('i');
        mark.style.backgroundColor = color;
        add(item, mark, el('span', '', label(row)), el('strong', '', fmt(row.value) + ' 次'));
        add(track, fill);
        add(legend, item);
      });
      const head = el('header', 'action-breakdown-head');
      add(head, el('h3', '', '全群动作分布'), el('strong', '', fmt(total) + ' 次'));
      add(breakdown, head, track, legend);
      add(box, breakdown);
    }
    const pairs = rows(p);
    const peakPair = Math.max(1, ...pairs.map(row => row.value));
    tabs(box, [['互动组合', target => batch(target, pairs, 4, (r, index) => {
      const moment = el('article', 'gesture-strip');
      const reactions = ['handshake', 'speech', 'sparkles', 'microphone'];
      add(moment, named(r.a, r.a_name), icon(reactions[index % reactions.length]),
        named(r.b, r.b_name), el('strong', '', display(r, p.unit)));
      const track = el('span', 'action-pair-track');
      track.title = '与本榜最高互动次数相比';
      track.setAttribute('aria-hidden', 'true');
      const fill = el('i');
      fill.style.width = r.value / peakPair * 100 + '%';
      add(track, fill);
      add(moment, track);
      return moment;
    }), ['rel.interact::personal', '平台动作搭档']],
    ['发出动作', rows(input.sent).length && (target => list(target, rows(input.sent), input.sent)), ['social.interactSent::main', '发出的平台动作']],
    ['收到动作', rows(input.received).length && (target => list(target, rows(input.received), input.received)), ['social.interactRecv::main', '收到的平台动作']]
    ], context?.personalResult);
  }

  function habits(box, p, input) {
    const values = rows(p).filter(r => r.words?.length);
    const punctuation = rows(input.punct).filter(row => typeof row.label === 'string');
    if (!values.length && !punctuation.length) return empty(box);
    const board = el('div', 'habit-board guessing');
    const badges = ['shush', 'speech', 'melt', 'sparkles', 'upside', 'shush'];
    if (values.length) {
      const guess = button('显示昵称', () => {
        const hidden = board.classList.toggle('guessing');
        guess.setAttribute('aria-pressed', String(hidden));
        guess.textContent = hidden ? '显示昵称' : '猜是谁';
        board.querySelectorAll('.habit-identity').forEach(identity => window.QQ_POP_MOTION.refresh(identity));
      });
      guess.setAttribute('aria-pressed', 'true');
      add(board, guess);
    }
    if (values.length) batch(board, values, 4, (r, index) => {
      const word = r.wordDetails?.find(item => item.word === r.words[0]);
      const punct = punctuation.find(person => person.key === r.key);
      const tile = button('', () => {
        const view = el('div');
        add(view, named(r.key, label(r)));
        facts(view, r.wordDetails?.length ? r.wordDetails.map(item => [item.word, fmt(item.count) + ' 次'])
          : [['常用词', r.words.join('、')]]);
        if (punct) note(view, '标点风格 · ' + display(punct));
        detail(label(r) + '的口头禅', view);
      }, 'habit-bubble');
      const quote = el('div', 'habit-quote');
      add(quote, icon(badges[index % badges.length]), el('strong', '', r.words[0]));
      const identity = el('div', 'habit-identity');
      add(identity, el('span', 'habit-mystery', '点开揭晓'), named(r.key, label(r)));
      const frequency = el('span', 'habit-frequency', word ? fmt(word.count) + ' 次' : '');
      add(tile, quote, identity, frequency, el('small', '', r.words.slice(1, 3).join(' · ')));
      return tile;
    }, {balanceLast: true});
    if (values.length) add(box, board);
    if (punctuation.length) {
      const style = el('section', 'punctuation-cast');
      const head = el('header');
      add(head, icon('speech'), el('h3', '', '群友的标点风格'));
      const represented = new Set();
      const picks = punctuation.filter(row => {
        const type = display(row);
        if (represented.has(type)) return false;
        represented.add(type);
        return true;
      }).slice(0, 4);
      const ordered = [...picks, ...punctuation.filter(row => !picks.includes(row))];
      const grid = el('div', 'punctuation-roster');
      add(style, head);
      batch(style, ordered, 4, row => {
        const cell = el('div', 'punctuation-member');
        const type = display(row);
        const motif = el('span', 'punctuation-motif', { '平稳型': '。', '感叹型': '！' }[type] || '…');
        motif.setAttribute('aria-hidden', 'true');
        add(cell, motif, named(row.key, row.name), el('strong', '', type));
        return cell;
      }, { wall: grid, balanceLast: true });
      add(box, style);
    }
  }

  function calendar(box, p, input, data) {
    const days = rows(p);
    if (!days.length) return empty(box);
    const months = [...new Set(days.map(r => r.x.slice(0, 7)))];
    const indexed = new Map(days.map(row => [row.x, row]));
    const peopleByDate = new Map(rows(input.people).map(row => [row.x, row]));
    const peak = days.reduce((first, current) => current.value > first.value ? current : first);
    let index = months.indexOf(peak.x.slice(0, 7));
    let selected = peak.x;
    const month = el('strong', 'calendar-month');
    const grid = el('div', 'calendar-grid');
    const weekdays = el('div', 'calendar-weekdays');
    [...'一二三四五六日'].forEach(d => add(weekdays, el('span', '', d)));
    const readout = el('output', 'calendar-reading');
    readout.setAttribute('aria-live', 'polite');
    const info = el('div', 'calendar-month-info');
    function change(nextIndex, desiredDay) {
      if (nextIndex < 0 || nextIndex >= months.length) return;
      index = nextIndex;
      selected = desiredDay || days.find(row => row.x.startsWith(months[index])).x;
      render();
      window.QQ_POP_MOTION.refresh(grid);
      window.QQ_POP_MOTION.refresh(info);
    }
    const prev = button(window.QQ_UTIL.iconText('', 'left'), () => change(index - 1));
    const next = button(window.QQ_UTIL.iconText('', 'right'), () => change(index + 1));
    prev.setAttribute('aria-label', '上一月');
    next.setAttribute('aria-label', '下一月');
    const bar = el('div', 'calendar-bar');
    add(bar, prev, month, next);
    const focus = el('div', 'calendar-focus');
    add(focus, readout, bar);
    function select(key) {
      selected = key;
      const row = indexed.get(key);
      const active = peopleByDate.get(key);
      clear(readout);
      const summary = el('span', 'calendar-reading-date', key);
      if (active) add(summary, el('span', '', display(active) + '发言'));
      add(readout, el('strong', '', row ? display(row) : '—'), summary);
      grid.querySelectorAll('button').forEach(cell => cell.setAttribute('aria-pressed', String(cell.dataset.date === key)));
      window.QQ_POP_MOTION.refresh(readout);
    }
    function render() {
      clear(grid);
      clear(info);
      month.textContent = months[index];
      prev.disabled = index === 0;
      next.disabled = index === months.length - 1;
      const [year, monthNumber] = months[index].split('-').map(Number);
      const first = new Date(Date.UTC(year, monthNumber - 1, 1));
      const start = (first.getUTCDay() + 6) % 7;
      for (let i = 0; i < 42; i++) {
        const key = new Date(Date.UTC(year, monthNumber - 1, i - start + 1)).toISOString().slice(0, 10);
        const target = months.indexOf(key.slice(0, 7));
        const row = indexed.get(key);
        const outside = target !== index;
        const available = outside ? target >= 0 : !!row;
        const classes = 'calendar-cell' + (outside ? ' calendar-outside' : '') + (!available ? ' calendar-vacant' : '');
        const cell = available ? button(key.slice(-2), () => {
          if (!outside) return select(key);
          change(target, row ? key : undefined);
          grid.querySelector('[aria-pressed="true"]')?.focus({preventScroll: true});
        }, classes) : el('span', classes, key.slice(-2));
        if (available) {
          cell.dataset.date = key;
          cell.classList.toggle('calendar-peak', !outside && key === peak.x);
          const suffix = key === peak.x && !outside ? '，全期峰值' : '';
          cell.setAttribute('aria-label', key + (outside ? '，切换月份' : '，' + display(row)) + suffix);
        }
        if (row && !outside) {
          cell.style.setProperty('--heat', Math.max(.07, Math.min(1, row.value / Math.max(1, peak.value))));
        }
        add(grid, cell);
      }
      select(selected);
      const leader = (input.champions?.podium || rows(input.champions)).find(row =>
        (row.x || row.month || row.label || row.key) === months[index]);
      const leaders = leader?.members || leader?.podium;
      const header = el('div', 'calendar-leaders-head');
      add(header, el('h3', '', '当月发言前三'));
      add(info, header);
      const members = el('div', 'calendar-leaders');
      if (leaders?.length) {
        leaders.slice(0, 3).forEach((row, index) => {
          const member = el('div', 'calendar-leader');
          add(member, el('span', 'calendar-rank', String(index + 1).padStart(2, '0')),
            named(row.pid, row.name || contextName(data, row.pid)),
            el('strong', '', fmt(row.count ?? row.value) + ' 条'));
          add(members, member);
        });
      } else add(members, el('p', 'calendar-no-leaders', '这个月没有发布发言排行。'));
      add(info, members);
    }
    const sheet = el('div', 'calendar-sheet');
    add(sheet, focus, weekdays, grid);
    add(box, sheet, info);
    render();
  }

  function excerpts(box, p, input, data, kind) {
    function expressionBanner() {
      const banner = el('div', 'expression-banner');
      banner.setAttribute('aria-hidden', 'true');
      add(banner, icon('shush'), icon('exploding-head'), icon('melt'));
      return banner;
    }
    function cards(target, payload) {
      const entries = rows(payload);
      const book = el('div', 'expression-board');
      batch(book, entries, 8, (row, index) => {
        const quote = row.text || row.label || row.samples?.[0] || label(row);
        const card = button('', () => {
          const view = el('div');
          add(view, textBlock(quote));
          facts(view, [['记录', display(row, payload.unit)], ['使用人数', row.senders]]);
          detail('聊天摘录', view);
        }, 'expression-entry');
        const body = el('div');
        add(body, el('strong', 'expression-text', quote), el('small', '',
          [row.name, display(row, payload.unit)].filter(Boolean).join(' · ')));
        if (index === 0) card.classList.add('expression-lead');
        const order = el('span', 'expression-order', String(index + 1).padStart(2, '0'));
        add(card, order, body);
        return card;
      }, {balanceLast: true});
      add(target, expressionBanner(), book);
    }
    function favorites(target, payload) {
      const board = el('div', 'expression-favorites');
      batch(board, rows(payload), 8, row => {
        const pid = row.pid ?? row.key;
        const name = row.name || contextName(data, pid);
        const quote = row.text || row.display;
        const count = Number.isFinite(row.value) ? fmt(row.value) + ' 次' : '';
        const entry = button('', () => {
          const view = el('div');
          add(view, named(pid, name), textBlock(quote));
          facts(view, [['使用次数', count]]);
          detail(name + '常用的表达', view);
        }, 'expression-favorite');
        add(entry, named(pid, name), el('strong', '', quote), el('span', 'expression-count', count));
        return entry;
      }, { balanceLast: true });
      add(target, expressionBanner(), board);
    }
    tabs(box, [['常见表达', target => cards(target, p)],
      ['群友常用', rows(input.personal).length && (target => favorites(target, input.personal))]]);
  }

  function longMemeRows(payload) {
    const longSources = new Set(['A1', 'A2', 'shared', 'family', 'group']);
    return rows(payload).filter(row => typeof row.text === 'string' && row.text.trim() &&
      (longSources.has(row.source) || (row.source === 'review' && Array.from(row.text).length >= 5)));
  }

  function reportExpressions(payload, data, ops) {
    const published = rows(payload).filter(row => typeof row.text === 'string' && row.text.trim() && !/^\p{Nd}+$/u.test(row.text));
    if (!Array.isArray(data.reviewExpressions)) return published;
    const details = new Map(published.map(row => [row.text, row]));
    const hidden = new Set(ops?.drop || []);
    return data.reviewExpressions.filter(row => !hidden.has(row.text)).map(row => ({ ...details.get(row.text), ...row }));
  }

  function longMemes(box, p, input, data, kind, source, context) {
    const eligible = context.phrases;
    if (!eligible.length) return note(box, '这期暂无可展示的表达。');

    const wall = el('div', 'long-meme-wall');
    const roster = new Map((data.roster || []).map(person => [String(person.pid), person.name]));
    const stickers = ['exploding-head', 'rofl', null, null, 'shush', 'melt', null, null, 'scream'];
    const alternateStickers = ['party', 'laugh', null, null, 'clown', 'speech', null, null, 'melt'];
    const sendersFor = row => (row.senderSamples || []).filter(sender => roster.has(String(sender.pid)));
    const senderName = sender => roster.get(String(sender.pid)) || '群友';
    const reading = (value, unit) => Number.isFinite(value) ? fmt(value) + unit : null;
    function viewRecord(row) {
      const view = el('div');
      add(view, textBlock(row.text));
      const first = date(row.first_ts);
      const last = date(row.last_ts);
      facts(view, [['命中消息', reading(row.value, ' 条')], ['发过的群友', reading(row.senders, ' 人')],
        ['出现天数', reading(row.days, ' 天')], ['复用轮次', reading(row.reuse_episodes, ' 轮')],
        ['首次出现', first === '—' ? null : first], ['最近出现', last === '—' || last === first ? null : last]]);
      const senders = sendersFor(row);
      if (senders.length) {
        const people = el('ul', 'long-meme-dialog-senders');
        for (const sender of senders) {
          const person = el('li');
          add(person, named(sender.pid, senderName(sender)), el('small', '', reading(sender.count, ' 条')));
          add(people, person);
        }
        add(view, el('h3', '', senders.length < row.senders ? '部分使用者' : '使用者'), people);
      }
      const quotes = (row.variants || []).filter(variant => variant.text?.trim());
      if (quotes.length) {
        add(view, el('h3', '', '群里发过的原话'));
        quotes.forEach(quote => {
          const message = el('section', 'long-meme-dialog-quote');
          add(message, textBlock(quote.text));
          if (Number.isFinite(quote.count)) add(message, el('small', '', fmt(quote.count) + ' 条'));
          add(view, message);
        });
      }
      detail('表达记录', view);
    }
    batch(box, eligible, 9, (row, index, position) => {
      const card = button('', () => viewRecord(row), 'long-meme-card');
      const size = Array.from(row.text).length;
      const phrase = el('strong', 'long-meme-phrase', row.text);
      phrase.title = row.text;
      phrase.classList.toggle('long-meme-phrase-extended', size > 10);
      const meta = el('span', 'long-meme-meta');
      add(meta, el('span', 'long-meme-count', reading(row.value, ' 条')));
      const senders = sendersFor(row).slice(0, 3);
      if (senders.length) {
        const group = el('span', 'long-meme-cast');
        const names = senders.map(senderName).join('、');
        group.title = `用过这句：${names}`;
        group.setAttribute('aria-label', group.title);
        for (const sender of senders) {
          const face = portrait(sender.pid, senderName(sender));
          face.title = senderName(sender);
          add(group, face);
        }
        add(meta, group);
      }
      if (Number.isFinite(row.senders)) add(meta, el('span', 'long-meme-sender-count', reading(row.senders, ' 人')));
      add(card, phrase, meta);
      const sticker = (index >= 9 ? alternateStickers : stickers)[position];
      if (sticker && (position === 0 || size <= 10)) {
        const art = el('span', 'long-meme-art');
        card.classList.add('long-meme-card-illustrated');
        add(art, icon(sticker));
        add(card, art);
      }
      return card;
    }, { wall, balanceLast: true });
  }

  function map(box, p, input, data) {
    const values = rows(p);
    const maps = p.behaviorMaps || [];
    if (!maps.length) return list(box, values, p);
    const axes = {
      EI: ['互动', '每条消息平均主动 @ 或引用回复的次数', ['E', 'Extraversion', '外向'], ['I', 'Introversion', '内向']],
      SN: ['长文', '长消息占全部消息的比例', ['S', 'Sensing', '实感'], ['N', 'Intuition', '直觉']],
      TF: ['图与表情', '每条消息平均包含的图片和表情资源数', ['T', 'Thinking', '思考'], ['F', 'Feeling', '情感']],
      JP: ['活跃日', '个人发言天数占全群有发言天数的比例', ['J', 'Judging', '判断'], ['P', 'Perceiving', '感知']]
    };
    function explainType() {
      const view = el('div', 'map-letter-guide');
      note(view, '下面是 MBTI 的常见词义。群聊标签按四项聊天数据划分，达到或超过群内中位数取左侧字母，低于中位数取右侧字母。');
      Object.values(axes).forEach(([, description, ...letters]) => {
        const axis = el('section', 'map-letter-axis');
        const pair = el('div', 'map-letter-pair');
        for (const [letter, word, meaning] of letters) {
          const entry = el('div');
          add(entry, el('strong', '', letter), el('span', '', word), el('small', '', meaning));
          add(pair, entry);
        }
        add(axis, pair, el('p', '', description));
        add(view, axis);
      });
      detail('群聊MBTI 字母表', view);
    }
    tabs(box, maps.map(item => [item.xLabel + ' × ' + item.yLabel, target => {
      const field = el('div', 'behavior-map');
      const readout = el('output', 'story-readout');
      const readerName = el('strong', 'map-reader-name');
      readerName.hidden = true;
      const reading = el('span', 'map-reader-values', '点头像看这位群友的读数');
      const percent = n => Number.isFinite(n) ? number.format(n * 100) + '%' : '—';
      // The default theme uses the published coordinates, with an 8% inset on every edge.
      const xPosition = x => 8 + x * 84;
      const yPosition = y => 8 + (1 - y) * 84;
      field.classList.add('behavior-map-aligned');
      field.style.setProperty('--split-x', xPosition(item.xSplit) + '%');
      field.style.setProperty('--split-y', yPosition(item.ySplit) + '%');
      const guides = el('div', 'map-quadrants');
      guides.setAttribute('aria-hidden', 'true');
      for (const [x, y] of [['少', '多'], ['多', '多'], ['少', '少'], ['多', '少']]) {
        const quadrant = el('span', 'map-quadrant');
        add(quadrant, el('strong', '', axes[item.xAxis][0] + x), el('small', '', axes[item.yAxis][0] + y));
        add(guides, quadrant);
      }
      add(field, guides);

      const clusters = [];
      for (const point of item.points || []) {
        const r = values.find(row => String(row.key) === String(point.key));
        if (!r) continue;
        const person = { row: r, key: point.key, name: r.name || contextName(data, point.key) };
        const nearby = clusters.find(({ x, y }) => Math.hypot(point.x - x, point.y - y) < .13);
        if (nearby) nearby.people.push(person);
        else clusters.push({ x: point.x, y: point.y, people: [person] });
      }
      clusters.forEach(({ x, y, people }) => {
        const select = person => {
          field.querySelectorAll('.behavior-dot').forEach(button => button.setAttribute('aria-pressed', String(button === dot)));
          readerName.hidden = false;
          readerName.textContent = person.name;
          readerName.title = person.name;
          reading.textContent = item.xLabel + ' ' + percent(person.row.axes?.[item.xAxis])
            + ' · ' + item.yLabel + ' ' + percent(person.row.axes?.[item.yAxis]);
          window.QQ_POP_MOTION.refresh(readout);
        };
        const dot = button('', () => {
          if (people.length === 1) return select(people[0]);
          const choices = el('div', 'map-cluster-choices');
          people.forEach(person => add(choices, button(person.name, () => {
            select(person);
            choices.closest('dialog')?.close();
          })));
          detail('这一带的群友', choices);
        }, 'behavior-dot');
        dot.setAttribute('aria-label', people.map(person => person.name).join('、'));
        dot.setAttribute('aria-pressed', 'false');
        add(dot, portrait(people[0].key, people[0].name),
          people.length > 1 ? el('small', 'map-cluster-count', '+' + (people.length - 1)) : null);
        dot.style.left = xPosition(x) + '%';
        dot.style.top = yPosition(y) + '%';
        add(field, dot);
      });
      const controls = el('div', 'map-readout');
      add(readout, readerName, reading);
      add(controls, icon('cool', 'map-mark'), posterCounter('speech', '横轴', item.xLabel), posterCounter('sparkles', '纵轴', item.yLabel));
      add(target, controls, field, readout, button('查看字母含义', explainType, 'map-type-help'));
    }]));
  }

  function surge(box, p) {
    if (!p.candidates?.length) {
      const entries = rows(p);
      if (entries.length) add(box, posterCounter('sparkles', '最高同现记录', display(entries[0], p.unit)));
      return list(box, entries, p);
    }
    const front = el('div', 'surge-bulletin');
    const peak = Math.max(1, ...p.candidates.map(row => row.count));
    const glyphs = ['exploding-head', 'bolt', 'sparkles', 'speech', 'shock', 'party'];
    batch(front, p.candidates, 6, (row, index, position) => {
      const feature = button('', () => {
        const view = el('div');
        facts(view, [['日期', row.day], ['当日', fmt(row.count) + ' 次'],
          ['全期日均', fmt(row.mean) + ' 次']]);
        detail(row.word, view);
      }, 'surge-wire');
      const copy = el('div');
      const value = el('div', 'surge-wire-value');
      add(copy, el('time', '', row.day), el('strong', '', row.word));
      add(value, el('strong', '', fmt(row.count) + ' 次'),
        el('small', '', (position === 0 ? '全期日均 ' : '日均 ') + fmt(row.mean)));
      const track = el('span', 'surge-count-track');
      track.title = '当日次数 · 与候选最高次数相比';
      track.setAttribute('aria-hidden', 'true');
      const fill = el('i');
      fill.style.width = row.count / peak * 100 + '%';
      add(track, fill);
      add(feature, icon(glyphs[index % glyphs.length]), copy, value, track);
      return feature;
    }, {balanceLast: true});
    add(box, front);
  }

  function faces(box, p, input, data, kind, source, context) {
    const panels = [
      ['QQ 表情', input.faces || (source === 'face.top::main' ? p : null), 'face.top::personal'],
      ['Unicode Emoji', input.emoji || (source === 'emoji.top::main' ? p : null), 'emoji.top::personal']
    ].filter(([, payload]) => rows(payload).length);
    const labels = [];
    if (panels.length === 1) {
      const [title, payload] = panels[0];
      const top = rows(payload)[0];
      add(box, posterCounter(title === 'QQ 表情' ? 'upside' : 'sparkles', title + ' · 使用最多',
        label(top).replace(/^\//, ''), display(top, payload.unit)));
      if (title === 'QQ 表情') note(box, '这段聊天里没有统计到 Unicode Emoji。');
    }
    function focusMetric(source, title, control) {
      context?.personalResult?.select([source, '常用 ' + title, '使用次数']);
      labels.forEach(label => label.setAttribute('aria-pressed', String(label === control)));
    }
    for (const [title, payload, metric] of panels) {
      const grid = el('div', 'face-keys');
      const head = el('h3', 'story-subhead');
      const control = context?.personalResult && button(title, () => focusMetric(metric, title, control), 'face-metric');
      if (control) {
        control.setAttribute('aria-label', '查看我的' + title);
        labels.push(control);
      }
      add(head, control || title);
      add(box, head);
      rows(payload).slice(0, 5).forEach(r => {
        const key = el('div', 'face-key');
        const value = label(r);
        const path = window.STANDARD_FACE_ASSETS?.[value.replace(/^\//, '')];
        if (title === 'QQ 表情' && path && window.__REPORT_ASSETS__?.[path]) {
          const image = el('img');
          image.src = window.__REPORT_ASSETS__[path];
          image.alt = value;
          add(key, image);
        } else if (title === 'Unicode Emoji' && unicodeArt[value]) add(key, icon(unicodeArt[value], 'unicode-picture'));
        else add(key, el('span', '', value));
        add(key, el('small', '', display(r, payload.unit)));
        add(grid, key);
      });
      add(box, grid);
    }
    if (panels.length && labels.length) focusMetric(panels[0][2], panels[0][0], labels[0]);
  }

  function relay(box, graph, data, glyph) {
    const edges = rows(graph).filter(edge => edge.source != null && edge.target != null)
      .sort((a, b) => b.value - a.value);
    if (!edges.length) return empty(box);
    add(box, posterCounter(glyph, '互动最多的一对', display(edges[0], ' 次'), '按记录次数排列'));
    const board = el('div', 'relay-examples');
    batch(box, edges, 8, edge => {
      const line = el('div', 'relay-example');
      add(line, named(edge.source, edge.source_name || contextName(data, edge.source)),
        el('span', 'relay-arrow', window.QQ_UTIL.icon('right')), named(edge.target, edge.target_name || contextName(data, edge.target)),
        el('strong', '', display(edge, ' 次')));
      return line;
    }, { wall: board, balanceLast: true });
  }

  function replies(box, p, input, data, kind, source, context) {
    function desk(target) {
      const board = el('div', 'talk-desk');
      const sides = [['发出引用', p], ['收到引用', input.received]];
      for (const [name, payload] of sides) {
        if (!rows(payload).length) continue;
        const side = el('section', 'talk-channel');
        const strip = el('div', 'talk-channel-head');
        add(strip, el('h3', '', name), icon(name === '发出引用' ? 'microphone' : 'eyes'));
        add(side, strip);
        const top = rows(payload)[0];
        add(side, posterCounter(name === '发出引用' ? 'speech' : 'handshake', '最高记录', display(top, payload.unit)));
        for (const item of rows(payload).slice(0, 6)) {
          const line = el('div', 'talk-voice');
          add(line, named(item.key, label(item)), el('span', '', display(item, payload.unit)));
          add(side, line);
        }
        add(board, side);
      }
      add(target, board);
    }
    tabs(box, [['引用双栏', desk, [source, '发出引用']],
      ['引用关系', input.graph?.edges?.length && (target => relay(target, input.graph, data, 'speech')), [source, '发出引用']],
      ['@ 提及', input.mentions?.edges?.length && (target => relay(target, input.mentions, data, 'megaphone')), ['social.atSent::main', '发出的提及']]
    ], context?.personalResult);
  }

  function summaries(box, p, input, data, kind, source, context) {
    const glyphs = {
      '撤回': 'melt', '纯标点': 'speech', '颜文字': 'upside', '语气词': 'eyes',
      '单条消息内重复': 'speech', '周末节奏': 'moon', '回复自己': 'upside', '连续引用': 'handshake',
      '发出提及': 'microphone', '收到提及': 'megaphone', '复读搭档': 'speech', '被引用率': 'eyes',
      '引用回复占比': 'sparkles', '常用图': 'heart', '个人独用图': 'cool', '图片与消息': 'speech',
      '文件类型': 'clapper', '最大文件': 'exploding-head', '表情包月趋势': 'bolt', '资源大小': 'balloon'
    };
    const mediaGlyphs = { '常用图': 'camera', '个人独用图': 'camera-with-flash', '图片与消息': 'speech',
      '文件类型': 'disk', '最大文件': 'clapper', '表情包月趋势': 'party', '资源大小': 'balloon' };
    const grid = el('div', 'summary-grid');
    const isLanguage = kind === 'details-language';
    const languageOrder = ['语气词', '颜文字', '纯标点', '撤回', '单条消息内重复', '周末节奏'];
    const entries = isLanguage ? languageOrder.filter(name => input[name]).map(name => [name, input[name]]) : Object.entries(input);
    entries.forEach(([name, payload]) => {
      const values = rows(payload);
      const value = values[0] || payload;
      const featuredImage = kind === 'details-media' && name === '常用图' && values[0]?.md5
        ? values[0] : null;
      const card = button('', () => {
        const body = el('div');
        if (featuredImage) add(body, media(featuredImage, data, '常用图'));
        if (values.length) list(body, values, payload, 20);
        else facts(body, [[name, display(payload)]]);
        note(body, payload.note);
        detail(name, body);
      }, 'summary-card');
      const head = el('div', 'summary-head');
      const caption = el('div');
      const rhythmGroups = name === '周末节奏' ? (payload.typeGroups || []) : [];
      const rhythmCount = group => Array.isArray(group.people) ? group.people.length : Number(group.people) || 0;
      const rhythmTotal = rhythmGroups.reduce((sum, group) => sum + rhythmCount(group), 0);
      const readout = featuredImage ? fmt(value.value) + ' 次' :
        rhythmTotal ? fmt(rhythmTotal) + ' 人' : display(value, payload.unit);
      const reading = el('strong', typeof readout === 'string' && readout.length > 10 ? 'summary-value-long' : '', readout);
      add(caption, el('span', 'summary-label', name), reading);
      const glyph = (kind === 'details-media' ? mediaGlyphs[name] : glyphs[name]) || 'sparkles';
      if (featuredImage) {
        card.classList.add('summary-card-with-image');
        add(caption, named(value.key, label(value)));
        add(head, media(featuredImage, data, '常用图'), caption);
      } else {
        add(head, icon(glyph, 'summary-mark'), caption);
      }
      add(card, head);
      if (isLanguage) {
        card.classList.toggle('language-wide', name === '语气词' || name === '周末节奏');
        const context = el('div', 'language-card-context');
        if (name === '语气词' || name === '颜文字') {
          const chips = el('div', name === '语气词' ? 'language-chips' : 'language-chips language-chips-list');
          values.slice(0, name === '语气词' ? 6 : 3).forEach(item => {
            const chip = el('span', '', item.word || label(item));
            if (Number.isFinite(item.value)) add(chip, el('small', '', fmt(item.value) + ' 次'));
            add(chips, chip);
          });
          if (chips.children.length) add(context, chips);
        } else if (rhythmTotal) {
          const bar = el('div', 'language-rhythm-bar');
          bar.setAttribute('aria-hidden', 'true');
          const legend = el('div', 'language-rhythm-legend');
          rhythmGroups.forEach((group, index) => {
            const members = rhythmCount(group);
            const color = ['#e5f877', '#c0aaff', '#ffb677'][index % 3];
            const segment = el('span');
            segment.style.width = members / rhythmTotal * 100 + '%';
            segment.style.background = color;
            const chip = el('div', 'language-rhythm-group');
            const heading = el('div', 'language-rhythm-group-head');
            add(heading, el('span', '', group.label), el('small', '', fmt(members) + ' 人'));
            chip.style.setProperty('--rhythm-accent', color);
            add(chip, heading);
            const examples = Array.isArray(group.examples) ? group.examples.slice(0, 3) : [];
            examples.forEach(pid => {
              const person = data.roster?.find(row => String(row.pid) === String(pid));
              if (person) add(chip, named(person.pid, person.name));
            });
            add(bar, segment);
            add(legend, chip);
          });
          add(context, bar, legend);
        } else if (name === '单条消息内重复') {
          values.filter(item => item.text).slice(0, 3).forEach(item => {
            const sample = el('span', '', item.text);
            sample.title = item.text;
            add(context, sample);
          });
        } else {
          values.filter(item => item.name).slice(0, 3).forEach(item => {
            const line = el('div', 'language-member-sample');
            add(line, named(item.pid || item.key, item.name),
              item !== value ? el('small', '', display(item, payload.unit)) : null);
            add(context, line);
          });
        }
        if (context.children.length) add(card, context);
      } else if (values.length && kind !== 'details-media') {
        const sample = el('div', 'summary-examples');
        values.slice(0, 3).forEach(item => {
          const itemLabel = item.a_name ? item.a_name + ' ＋ ' + (item.b_name || '群友') : label(item);
          const entry = el('div', 'summary-example');
          const fid = item.pid ?? item.key;
          const member = item.name && data.roster?.some(row => String(row.pid) === String(fid));
          add(entry, member ? named(fid, itemLabel) : el('span', '', itemLabel),
            el('small', '', display(item, payload.unit)));
          add(sample, entry);
        });
        add(card, sample);
      }
      add(grid, card);
    });
    add(box, grid);
  }

  function ending(box, p, input, data, kind, source, context) {
    const dates = (data.group?.selectedRange || data.group?.range || []).join(' — ');
    const check = rows(input.volume).find(row => row.label === '消息条数');
    const datesBadge = dates ? el('p', 'ending-dates', dates) : null;

    const meters = el('div', 'ending-meters');
    const totals = el('dl', 'ending-totals');
    const notes = el('dl', 'ending-notes');
    function metric(label, value) {
      const field = el('div', 'ending-metric');
      const reading = el('dd', '', value);
      reading.title = reading.textContent;
      add(field, el('dt', '', label), reading);
      return field;
    }
    const characters = rows(input.volume).find(row => row.label === '文本字数');
    const daily = rows(input.volume).find(row => row.label === '日均条数');
    const catchphrase = rows(input.memes)[0];
    const topWord = rows(input.cloud)[0];
    const phraseMetric = (caption, phrase) => {
      const field = metric(caption, phrase);
      field.classList.add('ending-catchphrase');
      return field;
    };
    add(totals, check ? metric('群聊消息', display(check)) : null,
      metric('这一段的群友', fmt(data.roster?.length || 0) + ' 人'));
    add(notes, characters ? metric('写下的文字', display(characters)) : null,
      daily ? metric('活跃日日均消息', fmt(daily.value) + ' 条') : null,
      topWord ? phraseMetric('群聊高频词', topWord.word || label(topWord)) : null,
      catchphrase ? phraseMetric('最常出现的表达', catchphrase.text || label(catchphrase)) : null);
    add(meters, totals);
    if (notes.children.length) {
      const postscript = el('section', 'ending-postscript');
      add(postscript, el('h4', '', '散会前，再记一笔'), notes, icon('rofl', 'ending-reaction'));
      add(meters, postscript);
    }
    const art = el('div', 'ending-artwork');
    add(art, icon('waving-hand', 'ending-wave'));
    add(box, art, datesBadge, meters);

    const controls = el('div', 'ending-actions');
    const stickers = rows(input.stickers).map(row => ({
      url: data.media?.images?.[row.md5 || row.key] || row.imageUrl, count: row.value
    })).filter(sticker => sticker.url).slice(0, 3);
    const sum = payload => payload ? rows(payload).reduce((total, row) =>
      total + (Number.isFinite(row.value) ? row.value : 0), 0) : null;
    const save = keepsakeButton('预览群聊纪念卡', {
      group: true,
      name: "群聊纪念卡",
      groupName: data.group?.name,
      messageCount: display(check),
      range: dates,
      lineUp: [
        rows(input.volume).find(row => row.label === '参与人数')?.value,
        characters?.value
      ],
      days: rows(input.days).filter(row => typeof row.x === 'string' && Number.isFinite(row.value))
        .map(row => ({ date: row.x, count: row.value })),
      groupQuote: (longMemeRows(input.memes)[0] || catchphrase)?.text || topWord?.word,
      quoteKind: longMemeRows(input.memes).length ? '全群高频长梗' : '群内高频表达',
      interactions: [sum(input.replies), sum(input.mentions)],
      stickers
    }, 'story-action ending-save');
    add(controls, save, button('回到封面', () => window.QQ_STAGE.goTo(0)));
    if (context.openPerson) add(controls, button('看个人回顾', context.openPerson));
    add(box, controls);
  }

  function keepsakeButton(title, options, className) {
    const open = button(title, () => {
      const content = el('div', 'keepsake-preview');
      const status = el('p', '', '正在生成纪念卡…');
      status.setAttribute('role', 'status');
      const image = el('img');
      image.alt = options.group ? '群聊纪念卡海报' : '个人纪念卡海报';
      image.dataset.poster = 'preview';
      image.hidden = true;
      const save = el('a', 'story-action', '保存 PNG 海报');
      save.dataset.poster = 'save';
      save.hidden = true;
      const retry = button('重新生成', build);
      retry.hidden = true;
      add(content, status, image, save, retry);
      const dialog = detail('预览纪念卡', content);
      dialog.dataset.poster = 'dialog';
      let url;
      const target = location.href;
      dialog.addEventListener('close', () => {
        if (url) URL.revokeObjectURL(url);
      }, { once: true });
      async function build() {
        retry.hidden = true;
        status.textContent = '正在生成纪念卡…';
        try {
          const { blob, filename } = await drawKeepsake(options, target);
          if (!dialog.open) return;
          url = URL.createObjectURL(blob);
          image.src = save.href = url;
          save.download = filename;
          image.hidden = save.hidden = false;
          status.hidden = true;
        } catch {
          status.textContent = '纪念卡未能生成，请重试。';
          retry.hidden = false;
        }
      }
      build();
    }, className);
    open.dataset.poster = 'open';
    return open;
  }


  async function drawKeepsake({ group = false, name, groupName, messageCount, range, words = [], avatar, stickers = [], lineUp = [], days = [], groupQuote, quoteKind, interactions = [], rank, activeDays, hours, longest, stickerUses, badges = [] }, target) {
    const code = window.qrcode(0, 'M');
    code.addData(target, 'Byte');
    code.make();
    const modules = code.getModuleCount();

    async function loadImage(url) {
      if (!url) return null;
      const image = new Image();
      image.referrerPolicy = 'no-referrer';
      try {
        const source = new URL(url, document.baseURI);
        if (!['data:', 'blob:', 'file:', 'http:', 'https:'].includes(source.protocol)) return null;
        if (source.protocol === 'data:' && !source.href.startsWith('data:image/')) return null;
        if (source.protocol === 'http:' || source.protocol === 'https:') image.crossOrigin = 'anonymous';
        image.src = source.href;
        let timeout;
        try {
          await Promise.race([image.decode(), new Promise((_, reject) => {
            timeout = setTimeout(() => reject(new Error('Image unavailable')), 2500);
          })]);
        } finally {
          clearTimeout(timeout);
        }
        const probe = document.createElement('canvas');
        probe.width = probe.height = 1;
        const test = probe.getContext('2d');
        test.drawImage(image, 0, 0, 1, 1);
        test.getImageData(0, 0, 1, 1);
        return image;
      } catch {
        return null;
      }
    }

    const cast = group ? ['cool', 'popcorn', 'party', 'bolt'] : ['rofl', 'bolt', 'sparkles'];
    const [portrait, art, images] = await Promise.all([
      loadImage(avatar),
      Promise.all(cast.map(key => loadImage(icon(key).src))),
      Promise.all(stickers.slice(0, 3).map(async (sticker, i) =>
        ({ ...sticker, rank: i + 1, image: await loadImage(sticker.url) })))
    ]);
    const photos = images.filter(sticker => sticker.image);
    const ticks = Array.isArray(hours) && hours.length === 24
      ? hours.map(n => Number.isFinite(n) && n > 0 ? n : 0) : [];
    const peakHour = ticks.some(Boolean) ? ticks.indexOf(Math.max(...ticks)) : -1;
    const calendar = days.filter(day => Number.isFinite(day.count));
    const peakDay = calendar.reduce((best, day) => day.count > (best?.count || 0) ? day : best, null);
    const clean = text => String(text ?? '').replace(/\s+/g, ' ').trim();
    const cleanName = clean(name) || '群友';
    const amount = clean(messageCount).replace(/\s*条(?:消息)?$/, '') || '—';
    const shownRange = clean(range).replace(/\d{4}-\d{2}-\d{2}/g, value => value.replace(/-/g, '.'));
    const dates = clean(range).match(/\d{4}-\d{2}-\d{2}/g) || [];
    const coveredDays = dates.length === 2
      ? Math.round((Date.parse(dates[1]) - Date.parse(dates[0])) / 86400000) + 1 : null;

    const width = 1080, height = 1440, edge = 48, inner = width - 2 * edge;
    const blue = '#3E4FF6', navy = '#0D1A6B', white = '#FFFFFF', lime = '#C4FF00';
    const yellow = '#FFD426';
    const canvas = document.createElement('canvas');
    canvas.width = width;
    canvas.height = height;
    const ctx = canvas.getContext('2d');
    const sans = '"Microsoft YaHei", "PingFang SC", system-ui, sans-serif';
    const numeric = '"Arial Black", "Arial", system-ui, sans-serif';
    const segmenter = typeof Intl.Segmenter === 'function' ? new Intl.Segmenter('zh', { granularity: 'grapheme' }) : null;
    const glyphs = text => segmenter ? Array.from(segmenter.segment(text), item => item.segment) : Array.from(text);
    function font(size, weight = 850, family = sans) { ctx.font = weight + ' ' + size + 'px ' + family; }
    function type(value, x, y, maxWidth, size, color = navy, opts = {}) {
      let line = clean(value);
      ctx.save();
      if ('letterSpacing' in ctx) ctx.letterSpacing = (opts.tracking || 0) + 'px';
      ctx.textAlign = opts.align || 'left';
      font(size, opts.weight, opts.family);
      const measured = ctx.measureText(line).width;
      if (measured > maxWidth && opts.min) {
        font(Math.max(opts.min, Math.floor(size * maxWidth / measured)), opts.weight, opts.family);
      }
      if (ctx.measureText(line).width > maxWidth) {
        let prefix = '';
        for (const letter of glyphs(line)) {
          if (ctx.measureText(prefix + letter + '…').width > maxWidth) break;
          prefix += letter;
        }
        line = prefix + '…';
      }
      if (opts.centerY) {
        const metrics=ctx.measureText(line);
        y+=(metrics.actualBoundingBoxAscent-metrics.actualBoundingBoxDescent)/2;
      }
      if (opts.shadow) {
        ctx.fillStyle = navy;
        ctx.fillText(line, x + 4, y + 5);
      }
      ctx.fillStyle = color;
      ctx.fillText(line, x, y);
      ctx.restore();
    }
    function rect(x, y, w, h, color) {
      ctx.fillStyle = color;
      ctx.fillRect(x, y, w, h);
    }
    function round(x, y, w, h, r, color) {
      ctx.beginPath();
      ctx.roundRect(x, y, w, h, r);
      ctx.fillStyle = color;
      ctx.fill();
    }
    function card(x, y, w, h, color, r = 28, lift = 8) {
      if (lift) round(x, y + lift, w, h, r, navy);
      round(x, y, w, h, r, color);
    }
    function circle(x, y, r, color) {
      ctx.beginPath();
      ctx.arc(x, y, r, 0, Math.PI * 2);
      ctx.fillStyle = color;
      ctx.fill();
    }
    function polygon(points, color) {
      ctx.beginPath();
      points.forEach(([x, y], i) => i ? ctx.lineTo(x, y) : ctx.moveTo(x, y));
      ctx.closePath();
      ctx.fillStyle = color;
      ctx.fill();
    }
    function contained(img, x, y, w, h) {
      if (!img) return;
      const scale = Math.min(w / img.naturalWidth, h / img.naturalHeight);
      const dw = img.naturalWidth * scale, dh = img.naturalHeight * scale;
      ctx.drawImage(img, x + (w - dw) / 2, y + (h - dh) / 2, dw, dh);
    }
    function pill(label, x, y, w, h, bg, size = 25, color = navy) {
      round(x, y, w, h, h / 2, bg);
      type(label, x + w / 2, y + h/2 + size*.35, w - 14, size,
        color, { align: 'center', min: 16 });
    }
    function backdrop() {
      const base = ctx.createRadialGradient(562,187,25,562,187,1280);
      base.addColorStop(0,'#4D5BFF');
      base.addColorStop(1,'#2B38D4');
      rect(0,0,width,height,base);
      const glow=ctx.createRadialGradient(865,379,32,865,379,620);
      glow.addColorStop(0,'#dbeaff56');
      glow.addColorStop(1,'#dbeaff00');
      rect(300,0,780,970,glow);
      for (let i=0;i<13;i++) {
        const a=i*Math.PI*2/13-.33;
        polygon([[820,353],[820+1610*Math.cos(a),353+1610*Math.sin(a)],
          [820+1610*Math.cos(a+.125),353+1610*Math.sin(a+.125)]],'#edf4ff0e');
      }
      const spine=document.createElement('canvas');
      spine.width=width;
      spine.height=height;
      const spineCtx=spine.getContext('2d');
      spineCtx.save();
      spineCtx.font='950 300px '+numeric;
      const letters=group?'GROUP':'PERSONAL';
      const metrics=spineCtx.measureText(letters);
      spineCtx.translate(metrics.actualBoundingBoxAscent-12,1369);
      spineCtx.rotate(-Math.PI/2);
      spineCtx.scale(1259/metrics.width,1);
      spineCtx.fillStyle=lime;
      spineCtx.fillText(letters,0,0);
      spineCtx.restore();
      const mask=spineCtx.createLinearGradient(0,height*.70,0,height*.83);
      mask.addColorStop(0,'rgba(255,255,255,.27)');
      mask.addColorStop(1,'rgba(255,255,255,0)');
      spineCtx.globalCompositeOperation='destination-in';
      spineCtx.fillStyle=mask;
      spineCtx.fillRect(0,0,width,height);
      ctx.drawImage(spine,0,0);
      ctx.fillStyle='#ecf0ff19';
      for (let y=96;y<1240;y+=15) {
        for (let x=11+(Math.floor(y/15)%2)*7;x<width;x+=15) {
          const intensity=Math.max(0,1-Math.min(
            Math.hypot((x-219)/399,(y-394)/374),
            Math.hypot((x-904)/416,(y-958)/366)));
          const radius=2.25*intensity;
          if (radius<.6) continue;
          ctx.beginPath();
          ctx.arc(x,y,radius,0,Math.PI*2);
          ctx.fill();
        }
      }
      const peaks=Array.from({length:24},(_,i)=>{
        const angle=i*Math.PI/12-.88,r=i%2?.37:1;
        return [853+560*r*Math.cos(angle),(group?392:389)+312*r*Math.sin(angle)];
      });
      polygon(peaks,white);
      rect(edge,86,inner,1,'#ffffff26');
      rect(1039,757,1,420,'#ffffff26');
      rect(1018,1158,43,1,'#ffffff26');
    }
    function emojiLayer(img,x,y,size,angle=0,depth=false) {
      if (!img) return;
      ctx.save();
      ctx.translate(x+size/2,y+size/2);
      ctx.rotate(angle);
      if (depth) {
        const lit=document.createElement('canvas');
        lit.width=lit.height=size;
        const g=lit.getContext('2d');
        const scale=size/Math.max(img.naturalWidth,img.naturalHeight);
        const w=img.naturalWidth*scale,h=img.naturalHeight*scale;
        g.drawImage(img,(size-w)/2,(size-h)/2,w,h);
        g.globalCompositeOperation='source-atop';
        const warm=g.createLinearGradient(size*.31,size*.39,size*.8,size);
        warm.addColorStop(0,'#8f330a00');
        warm.addColorStop(.60,'#a3471210');
        warm.addColorStop(1,'#74311d6b');
        g.fillStyle=warm;
        g.fillRect(0,0,size,size);
        const light=g.createRadialGradient(size*.31,size*.14,5,size*.31,size*.14,size*.43);
        light.addColorStop(0,'#fff4c827');
        light.addColorStop(1,'#fff4c800');
        g.fillStyle=light;
        g.fillRect(0,0,size,size);
        ctx.shadowBlur=28;
        ctx.shadowOffsetX=-7;
        ctx.shadowOffsetY=13;
        ctx.shadowColor='#0d1a6b58';
        ctx.drawImage(lit,-size/2,-size/2);
      } else {
        ctx.shadowBlur=12;
        ctx.shadowOffsetY=6;
        ctx.shadowColor='#0d1a6b45';
        contained(img,-size/2,-size/2,size,size);
      }
      ctx.restore();
    }
    function printGrain() {
      const grain = document.createElement('canvas');
      grain.width = 128;
      grain.height = 128;
      const layer = grain.getContext('2d'), pixels = layer.createImageData(128,128);
      let seed = 937;
      for (let i=0;i<pixels.data.length;i+=4) {
        seed = (Math.imul(1664525,seed)+1013904223)>>>0;
        const light = Boolean(seed & 65536);
        pixels.data.set(light ? [255,255,255,5+(seed>>>29)] : [13,26,107,5+(seed>>>29)],i);
      }
      layer.putImageData(pixels,0,0);
      rect(0,0,width,height,ctx.createPattern(grain,'repeat'));
    }
    const mono = '"Cascadia Mono", monospace';
    function top() {
      type(group?'表情现场  /  GROUP':'表情现场  /  PERSONAL',edge,63,490,22,white,{weight:700});
      type(shownRange,width-edge,63,538,22,white,{family:mono,align:'right',min:18});
    }
    function footer() {
      rect(edge,1248,inner,1,'#ffffff48');
      const publishedGroup=clean(groupName);
      if (publishedGroup) type(publishedGroup,edge,1297,710,35,white,{min:24});
      type(group?'扫码回顾完整群聊数据':'扫码回顾完整个人数据',edge,publishedGroup?1335:1312,672,24,white,{weight:700});
      if (coveredDays > 0) type(fmt(coveredDays)+' DAYS RECAP',edge,publishedGroup?1366:1347,661,18,white,
        {family:mono,weight:550});
      // Draw a small Git branch mark without loading an external asset.
      ctx.save();
      ctx.strokeStyle=lime;
      ctx.lineWidth=2.3;
      ctx.lineCap='round';
      ctx.beginPath();
      ctx.moveTo(edge+5,1390);
      ctx.lineTo(edge+5,1400);
      ctx.moveTo(edge+5,1399);
      ctx.bezierCurveTo(edge+5,1395,edge+19,1397,edge+19,1390);
      for (const [dx,y] of [[5,1387],[5,1404],[19,1387]]) {
        ctx.moveTo(edge+dx+3,y);
        ctx.arc(edge+dx,y,3,0,Math.PI*2);
      }
      ctx.stroke();
      ctx.restore();
      type('GROUPRECAP',edge+29,1404,620,25,lime,{family:numeric,tracking:-.4});
      // Pack the code tightly within a full four-module quiet zone (at
      // least 20 px). All modules remain identical, integer-sized squares.
      const cell=Math.max(2,Math.min(4,Math.floor(159/modules)));
      const field=modules*cell, inset=Math.max(20,4*cell), box=field+2*inset;
      const x=width-edge-box, y=height-16-box;
      round(x,y,box,box,13,white);
      ctx.fillStyle = navy;
      for (let row=0;row<modules;row++) {
        for (let col=0;col<modules;col++) {
          if (code.isDark(row,col)) ctx.fillRect(x+inset+col*cell,y+inset+row*cell,cell,cell);
        }
      }
    }
    function avatarBadge(x,y) {
      ctx.save();
      circle(x+22,y+22,22,white);
      ctx.clip();
      if (portrait) {
        const d=Math.min(portrait.naturalWidth,portrait.naturalHeight);
        ctx.drawImage(portrait,(portrait.naturalWidth-d)/2,(portrait.naturalHeight-d)/2,d,d,x,y,44,44);
      } else {
        type(glyphs(cleanName)[0],x+22,y+31,41,25,navy,{align:'center'});
      }
      ctx.restore();
    }
    function series(values,peak,x,y,w,h,peakColor) {
      const max=values[peak];
      if (!max) return;
      for (let i=1;i<=3;i++) rect(x,y+h-h*i/3,w,1,'#0d1a6b22');
      const step=w/values.length, bw=Math.max(4,Math.min(29,step*.78));
      values.forEach((value,i)=>{
        const scaled=value/max*h, extent=Math.max(7,scaled);
        const left=x+i*step+(step-bw)/2;
        round(left,y+h-extent,bw,extent,Math.min(bw/2,extent/2,6),
          i===peak?peakColor:scaled<=7?'#0d1a6b45':blue);
        if (i===peak) circle(left+bw/2,y+h-extent-9,4,peakColor);
      });
    }

    function decalSource(img,size) {
      const layer=document.createElement('canvas');
      const scale=size/Math.max(img.naturalWidth,img.naturalHeight);
      layer.width=Math.max(1,Math.round(img.naturalWidth*scale));
      layer.height=Math.max(1,Math.round(img.naturalHeight*scale));
      const {width:w,height:h}=layer, g=layer.getContext('2d');
      g.drawImage(img,0,0,w,h);
      const pixels=g.getImageData(0,0,w,h), data=pixels.data;
      const edge=[];
      for (let x=0;x<w;x++) edge.push(x,(h-1)*w+x);
      for (let y=1;y<h-1;y++) edge.push(y*w,y*w+w-1);
      // Preserve native transparency. For opaque images, remove only a clearly
      // uniform border-connected matte; keep photographic backgrounds intact.
      if (edge.some(i=>data[i*4+3]<220)) return layer;
      const close=i=>[0,1,2].every(k=>Math.abs(data[i*4+k]-data[k])<=19);
      if (edge.filter(close).length/edge.length>.88) {
        const visited=new Uint8Array(w*h), queue=new Int32Array(w*h);
        let tail=0;
        const offer=i=>{
          if (!visited[i] && close(i)) {
            visited[i]=1;
            queue[tail++]=i;
          }
        };
        edge.forEach(offer);
        for (let head=0;head<tail;head++) {
          const i=queue[head], x=i%w;
          if (x>0) offer(i-1);
          if (x<w-1) offer(i+1);
          if (i>=w) offer(i-w);
          if (i<w*(h-1)) offer(i+w);
        }
        if (tail>w*h*.04 && tail<w*h*.63) {
          for (let i=0;i<tail;i++) data[queue[i]*4+3]=0;
          g.putImageData(pixels,0,0);
          return layer;
        }
      }
      g.clearRect(0,0,w,h);
      g.beginPath();
      g.roundRect(0,0,w,h,Math.min(w,h)*.11);
      g.clip();
      g.drawImage(img,0,0,w,h);
      return layer;
    }
    function decal({face,x,y,angle}) {
      const border=document.createElement('canvas');
      border.width=face.width+20;
      border.height=face.height+20;
      const g=border.getContext('2d');
      for (let i=0;i<24;i++) {
        const a=i*Math.PI/12;
        g.drawImage(face,10+5*Math.cos(a),10+5*Math.sin(a));
      }
      g.globalCompositeOperation='source-in';
      g.fillStyle=white;
      g.fillRect(0,0,border.width,border.height);
      g.globalCompositeOperation='source-over';
      g.drawImage(face,10,10);
      ctx.save();
      ctx.translate(x,y);
      ctx.rotate(angle);
      ctx.shadowColor='#0d1a6b66';
      ctx.shadowBlur=20;
      ctx.shadowOffsetY=9;
      ctx.drawImage(border,-border.width/2,-border.height/2);
      ctx.restore();
    }
    function decalCount({face,x,y,angle,count},i) {
      if (!Number.isFinite(count)) return;
      const {width:w,height:h}=face;
      const image=face.getContext('2d').getImageData(0,0,w,h).data;
      const [dx,dy]=[[1,-.42],[-.78,1],[.81,1]][i];
      const badgeRadius=i===0?30:25;
      // Find a point on the visible corner, not on the transparent canvas box.
      let edgeX=0,edgeY=0,best=-Infinity;
      for (let yy=0;yy<h;yy++) {
        for (let xx=0;xx<w;xx++) {
          if (image[(yy*w+xx)*4+3]<144) continue;
          const score=xx*dx+yy*dy;
          if (score<=best) continue;
          best=score;
          edgeX=xx-w/2;
          edgeY=yy-h/2;
        }
      }
      const offset=(badgeRadius-5)/Math.hypot(dx,dy);
      const localX=edgeX+dx*offset,localY=edgeY+dy*offset;
      const c=Math.cos(angle),d=Math.sin(angle);
      const badgeX=Math.min(width-badgeRadius-18,Math.max(18+badgeRadius,x+c*localX-d*localY));
      const badgeY=Math.min(1237-badgeRadius,Math.max(935+badgeRadius,y+d*localX+c*localY));
      circle(badgeX,badgeY,badgeRadius,i===0?lime:white);
      type('×'+fmt(count),badgeX,badgeY+7,badgeRadius*2-8,i===0?23:19,navy,
        {family:numeric,align:'center',min:14});
    }
    function gallery() {
      if (!photos.length) return;
      const layers=photos.map((photo,i)=>({
        face:decalSource(photo.image,i===0?240:140),
        count:photo.count,angle:[-.055,-.12,.105][i]
      }));
      const lead=layers[0];
      lead.x=group?818:813;
      lead.y=group?1041:1037;
      layers.slice(1).forEach((layer,i)=>{
        const reach=(lead.face.width+layer.face.width)/2-18;
        const center=lead.x+(i===0?-reach:reach);
        layer.x=Math.min(width-layer.face.width/2-22,center);
        layer.y=lead.y+Math.max(14,Math.min(83,(lead.face.height+layer.face.height)/2-15));
      });
      for (let i=layers.length-1;i>=0;i--) decal(layers[i]);
      layers.forEach(decalCount);
    }
    function whiteChart() {
      card(edge,605,799,309,white,30,7);
      const headerCenter=649;
      type('24 小时活跃节律',79,headerCenter,318,39,navy,{tracking:-.8,centerY:true});
      if (peakHour<0) {
        type('暂无可绘制的分时记录',79,800,622,28);
        return;
      }
      round(404,headerCenter-21,153,42,21,lime);
      type('峰值 '+String(peakHour).padStart(2,'0')+':00',480.5,headerCenter,139,21,navy,
        {align:'center',centerY:true});
      series(ticks,peakHour,80,733,716,126,10,navy);
      type('00:00',80,889,236,21,navy,{family:mono,weight:600});
      type('23:00',795,889,236,21,navy,{family:mono,align:'right',weight:600});
    }
    function yellowChart() {
      card(edge,639,inner,252,yellow,27,7);
      type('全群最热一天',78,697,287,32,navy);
      if (peakDay) {
        const stamp=/^\d{4}-(\d{2})-(\d{2})$/.exec(peakDay.date);
        type(stamp?stamp[1]+'/'+stamp[2]:peakDay.date,74,791,284,88,navy,
          {family:numeric,tracking:-3,min:46});
        type(fmt(peakDay.count)+' 条消息',81,847,284,29,navy,{min:22});
        const sections=Math.min(calendar.length,42),values=[];
        let peak=0;
        for (let i=0;i<sections;i++) {
          const from=Math.floor(i*calendar.length/sections),to=Math.floor((i+1)*calendar.length/sections);
          const bucket=calendar.slice(from,to);
          values.push(Math.max(...bucket.map(day=>day.count)));
          if (bucket.includes(peakDay)) peak=i;
        }
        type('消息起伏  /  每段峰值',369,698,621,24,navy,{weight:700});
        series(values,peak,367,711,623,161,12,navy);
      } else {
        type('暂无可展示的日分布',79,806,796,34);
      }
    }
    function personalHero() {
      round(edge,116,486,232,25,navy);
      type('年度人物',73,216,439,99,white,{tracking:-3,weight:950,min:86});
      type('特刊',71,316,341,101,white,{tracking:-4,weight:950});
      avatarBadge(edge,370);
      const ranked=Number.isFinite(rank)&&rank>0;
      type(cleanName,edge+60,399,ranked?270:435,28,white,{min:20});
      if (ranked) type('全群第 '+fmt(rank)+' 名',edge+344,399,171,21,white,{weight:680,min:18});
      type(amount,44,541,505,132,lime,{tracking:-5,family:numeric,min:66,shadow:true});
      pill('条消息',edge,557,137,38,white,23);
      if (Number.isFinite(activeDays)) pill('活跃 '+fmt(activeDays)+' 天',edge+151,557,188,38,yellow,21);
    }
    function groupHero() {
      round(edge,123,437,140,23,navy);
      type('派对号外',72,221,392,96,white,{tracking:-4,weight:950,min:77});
      type('本期群聊总战报',edge,309,407,27,white,{weight:730});
      type(amount,43,493,515,142,lime,{tracking:-5,min:68,shadow:true,family:numeric,weight:950});
      type('条消息',edge,536,288,29,white);
      const stats=[
        Number.isFinite(lineUp[0])?fmt(lineUp[0])+' 位群友':null,
        Number.isFinite(lineUp[1])?(lineUp[1]>=100000?(lineUp[1]/10000).toFixed(1)+' 万':fmt(lineUp[1]))+' 字':null,
        calendar.length?fmt(calendar.filter(day=>day.count>0).length)+' 活跃日':null
      ].filter(Boolean);
      type(stats.join('    |    '),edge,605,599,25,white,{weight:730,min:22});
    }
    function personalNotes() {
      const n=new Map(badges.filter(([,v])=>v&&v!=='—'));
      const facts=[
        ['字数',n.get('字数')],
        ['最长单条',Number.isFinite(longest)&&longest>0?fmt(longest)+' 字':null],
        ['引用',n.get('引用')]
      ].filter(([,value])=>value);
      const factW=203;
      facts.forEach(([label,value],i)=>{
        const x=edge+i*factW;
        type(label,x,950,factW-16,18,white,{weight:620});
        type(value,x,982,factW-17,26,white,{weight:850,min:20});
      });
      const terms=words.filter(Boolean).slice(0,3);
      if (terms.length) type('高频词印记',edge,1029,383,29,white,{weight:750});
      const positions=[[48,1048,252,66],[312,1062,229,59],[104,1132,230,59]];
      const colors=[white,yellow,lime];
      terms.forEach((word,i)=>{
        const [x,y,w,h]=positions[i];
        pill('#'+(i+1)+' '+word,x,y,w,h,colors[i],i===0?37:32);
      });
      if (Number.isFinite(stickerUses)) {
        pill('表情包  '+fmt(stickerUses)+' 次',edge,1211,397,37,lime,22);
      }
    }
    function groupNotes() {
      if (groupQuote) {
        type(quoteKind||'群内高频表达',edge,952,480,23,white,{weight:690});
        type('“'+groupQuote+'”',edge-2,1022,530,59,white,{tracking:-1,min:32});
      }
      const [replies,mentions]=interactions;
      const y=groupQuote?1075:958;
      const facts=[
        Number.isFinite(replies)?[replies,'次引用']:null,
        Number.isFinite(mentions)?[mentions,'次 @ 提及']:null
      ].filter(Boolean);
      if (facts.length) type('群聊互动',edge,y,430,22,white,{weight:740});
      facts.forEach(([value,label],i)=>{
        const x=edge+i*203;
        type(fmt(value),x,y+59,179,48,white,{family:numeric,min:30,tracking:-1});
        type(label,x+1,y+91,173,24,white,{weight:700});
      });
      if (Number.isFinite(replies)&&Number.isFinite(mentions)&&replies+mentions>0) {
        const x=edge,w=381,piece=w*replies/(replies+mentions);
        round(x,y+107,w,12,6,lime);
        ctx.save();
        ctx.beginPath();
        ctx.roundRect(x,y+107,w,8,4);
        ctx.clip();
        rect(x,y+107,piece,12,white);
        ctx.restore();
      }
    }

    backdrop();
    if (group) {
      yellowChart();
      emojiLayer(art[1],548,205,136,-.22);
      emojiLayer(art[2],552,339,124,.10);
      emojiLayer(art[0],608,86,616,-.245,true);
      emojiLayer(art[3],610,489,77,.22);
      groupHero();
      groupNotes();
    } else {
      whiteChart();
      emojiLayer(art[0],569,72,630,.25,true);
      emojiLayer(art[1],544,207,87,-.29);
      emojiLayer(art[2],555,295,74,.21);
      personalHero();
      personalNotes();
    }
    gallery();
    printGrain();
    top();
    footer();


    const blob = await new Promise(resolve => canvas.toBlob(resolve, 'image/png'));
    if (!blob) throw new Error('PNG unavailable');
    const filename = glyphs(cleanName.replace(/[<>:"/\\|?*\u0000-\u001f]/g, '_')).slice(0, 30).join('').replace(/[. ]+$/, '');
    return { blob, filename: group ? '表情现场 · 群聊纪念卡.png' : (filename || '群友') + ' · 个人纪念卡.png' };
  }

  function inventory(box, p, input, data, kind, source, context) {
    const render = (pane, payload) => batch(pane, rows(payload), 6, (r, index) => {
      const plate = el('article', 'electric-rank-row');
      if ((r.rank ?? index + 1) === 1) plate.classList.add('is-leading');
      add(plate, el('span', 'stock-position', String(r.rank ?? index + 1).padStart(2, '0')),
        named(r.key, label(r)), el('b', '', display(r, payload.unit)));
      return plate;
    });
    const crowd = el('div', 'electric-inventory-crowd');
    crowd.setAttribute('aria-hidden', 'true');
    ['upside', 'melt', 'exploding-head', 'cool', 'shush', 'party'].forEach(name => add(crowd, icon(name)));
    add(box, crowd);
    tabs(box, [
      ['用过的种类', target => render(target, p), [source, '表情包种类']],
      ['发送数量', rows(input.sent).length && (target => render(target, input.sent)), ['pack.count::main', '表情包发送数量']],
      ['使用密度', rows(input.density).length && (target => render(target, input.density)), ['pack.density::main', '表情包使用密度']]
    ], context?.personalResult);
  }

  function boxPairs(box, p, input, data) {
    const items = rows(p);
    const inventories = new Map(rows(input.inventory).map(row => [String(row.key), row]));
    const sentCounts = new Map(rows(input.sent).map(row => [String(row.key), row]));
    const board = el('div', 'shared-board');
    batch(board, items, 3, row => {
      const tile = el('article', 'shared-ticket');
      const photos = (row.stickerIds || []).filter(md5 => data.media?.images?.[md5]);
      const open = button(window.QQ_UTIL.iconText('查看详情', 'right'), () => {
        const details = el('div');
        if (photos.length) {
          const gallery = el('div', 'shared-detail-gallery');
          photos.forEach(md5 => add(gallery, media({ md5 }, data, '两人共用的原图')));
          add(details, gallery);
        }
        [[row.a, row.a_name, '先用'], [row.b, row.b_name, '后用']].forEach(([pid, name, role]) => {
          add(details, el('h3', '', role), named(pid, name));
          const key = String(pid);
          facts(details, [['表情包种类', inventories.has(key) ? display(inventories.get(key), input.inventory?.unit) : null],
            ['发送表情包', sentCounts.has(key) ? display(sentCounts.get(key), input.sent?.unit) : null]]);
        });
        facts(details, [['都用过的图', fmt(row.value) + ' 张'],
          ['先后使用的中位间隔', Number.isFinite(row.hours) ? fmt(row.hours) + ' 小时' : null]]);
        if (Number.isFinite(row.hours)) note(details, '把两人先后使用同一张图的间隔按长短排列，取中间的值；如果有两个中间值，就取两者的平均。');
        detail('两位群友用过的同一张图', details);
      }, 'shared-detail');
      const pair = el('div', 'shared-members');
      [[row.a, row.a_name, '先用'], [row.b, row.b_name, '后用']].forEach(([pid, name, role], i) => {
        const member = el('div', 'shared-member');
        add(member, el('span', '', role), named(pid, name));
        if (i) add(pair, el('span', 'shared-arrow', window.QQ_UTIL.icon('right')));
        add(pair, member);
      });
      const stats = el('div', 'shared-results');
      const interval = el('div', 'shared-figure');
      const intervalLabel = row.value === 1 ? '小时 · 先后使用间隔' : '小时 · 使用间隔中位数';
      add(interval, el('strong', '', Number.isFinite(row.hours) ? fmt(row.hours) : '—'),
        el('span', '', Number.isFinite(row.hours) ? intervalLabel : '暂无间隔'));
      const frame = el('div', 'shared-frame');
      frame.classList.toggle('shared-frame-no-photo', !photos.length);
      add(frame, photos.length ? media({ md5: photos[0] }, data, '两人共用的代表图',
        photos.slice(1).map(md5 => data.media.images[md5])) : el('span', 'shared-image-unavailable', '暂无原图'),
        el('strong', 'shared-count', '共享 ' + fmt(row.value) + ' 张'));
      add(stats, interval, open);
      add(tile, pair, stats, frame);
      return tile;
    }, {balanceLast: true});
    const art = el('div', 'shared-artwork');
    add(art, icon('camera-with-flash', 'shared-camera'), icon('scream', 'shared-reaction'));
    add(board, art);
    add(box, board);
  }

  function lengths(box, p, input, data, kind, source, context) {
    function render(target, payload) {
      const items = rows(payload);
      const leader = items[0];
      if (leader) add(target, posterCounter(payload === p ? 'clown' : 'owl', '本榜最高',
        display(leader, payload.unit), label(leader)));
      const bins = payload.lengthBins;
      let reading;
      if (bins?.length) {
        const main = bins.reduce((first, bin) => bin.count > first.count ? bin : first);
        const range = main.max == null ? main.min + ' 字以上'
          : main.min === main.max ? main.min + ' 字' : main.min + '–' + main.max + ' 字';
        reading = ['最常见长度 · ' + range, fmt(main.count) + ' 条'];
      } else if (payload === input.short) {
        const shares = items.map(row => row.value).filter(Number.isFinite).sort((a, b) => a - b);
        if (shares.length) {
          const middle = Math.floor(shares.length / 2);
          const median = (shares[middle] + shares[Math.ceil(shares.length / 2) - 1]) / 2;
          reading = ['本榜短消息占比中位数', (median * 100).toFixed(1) + '%'];
        }
      } else if (payload === input.long && Number.isFinite(payload.total)) {
        reading = ['全群长消息', fmt(payload.total) + ' 条'];
      } else if (payload === input.long && items.length) {
        reading = ['本榜记录人数', fmt(items.length) + ' 人'];
      }
      if (reading) {
        const distribution = el('div', 'length-distribution');
        add(distribution, icon('sparkles'), el('span', '', reading[0]), el('strong', '', reading[1]));
        add(target, distribution);
      }
      const strip = el('ol', 'length-ribbons');
      const peak = Math.max(1, ...items.slice(0, 6).map(r => Number(r.value) || 0));
      items.slice(0, 6).forEach(r => {
        const line = el('li', 'length-row');
        const track = el('div', 'length-track');
        const fill = el('div', 'length-fill');
        fill.style.setProperty('--length', Math.max(0, Number(r.value) || 0) / peak * 100 + '%');
        add(track, fill);
        add(line, named(r.key, label(r)), track, el('strong', '', display(r, payload.unit)));
        add(strip, line);
      });
      add(target, strip);
      if (items.length > 6) add(target, button('更多群友', () => {
        const view = el('div');
        list(view, items, payload, items.length);
        detail('完整成员记录', view);
      }));
    }
    tabs(box, [['平均字数', target => render(target, p), [source, '平均消息字数']],
      ['短消息', rows(input.short).length && (target => render(target, input.short)), ['msg.short::main', '短消息']],
      ['长消息', rows(input.long).length && (target => render(target, input.long)), ['msg.longPost::main', '长消息']]
    ], context?.personalResult);
  }

  function newcomers(box, p, input) {
    const ribbon = el('div', 'welcome-banner');
    add(ribbon, icon('party'), el('strong', '', display(p)));
    add(box, ribbon);
    facts(box, [['加入后发过言', p.activePeople], ['未发言', p.silentPeople]]);
    batch(box, rows(input.people), 3, r => {
      const ticket = el('article', 'admission-ticket');
      add(ticket, named(r.key, label(r)), el('time', '', date(r.joinTs)),
        el('span', '', display(r, '条') + ' · ' + fmt(r.days) + ' 天活跃'));
      return ticket;
    });
  }

  function links(box, p, input, data, kind, source, context) {
    function drawer(target, payload, glyph, title) {
      const items = rows(payload);
      if (!items.length) return empty(target);
      const total = payload.total ?? items.reduce((sum, row) => sum + (Number(row.value) || 0), 0);
      const shelf = el('div', 'link-shelf');
      const only = items.length === 1 ? items[0] : null;
      add(shelf, posterCounter(only ? 'speech' : glyph, title, fmt(total) + ' 条'));
      if (title !== '已分类的分享') add(shelf.firstElementChild, icon('cool', 'link-reaction'));
      if (only) shelf.classList.add('link-shelf-single');
      function details(row) {
        const info = el('div');
        facts(info, [['来源', label(row)], ['记录数', display(row, payload.unit)]]);
        const people = row.members || row.senders;
        if (Array.isArray(people)) note(info, people.map(member => contextName(data, member.pid ?? member)).join('、'));
        detail(label(row), info);
      }
      const lead = items[0];
      const feature = button('', () => details(lead), 'link-featured-source');
      const readout = el('div', 'link-featured-readout');
      const leadName = el('strong', '', label(lead));
      leadName.title = leadName.textContent;
      add(readout, leadName, el('span', '', display(lead, payload.unit)));
      add(feature, el('small', '', title === '已分类的分享' ? '最多的类别' : '最常见来源'), readout);
      if (total > 0 && lead.value >= 0 && lead.value <= total) {
        const value = lead.value / total * 100;
        const bar = el('span', 'link-featured-track');
        const fill = el('i');
        fill.style.width = value + '%';
        add(bar, fill);
        add(feature, bar, el('div', 'link-featured-share', '占本页总数 ' + value.toFixed(1) + '%'));
        if (items.length > 1) add(feature, el('span', 'link-featured-rest', '其余合计 ' + fmt(total - lead.value) + ' 条'));
      }
      add(shelf, feature);
      if (items.length > 1) batch(shelf, items.slice(1), 4, (row, index) => {
        const entry = button('', () => details(row), 'link-ticket');
        const caption = el('div', 'link-ticket-label');
        const name = el('strong', '', label(row));
        name.title = name.textContent;
        add(caption, name);
        const value = el('span', 'link-ticket-value', display(row, payload.unit));
        add(entry, icon(index % 2 ? 'sparkles' : 'speech'), caption, value);
        return entry;
      }, {balanceLast: true});
      add(target, shelf);
    }
    const cards = source === 'media.cards::main';
    const types = rows(input.types);
    tabs(box, [
      [cards ? '卡片来源' : '链接来源', target => {
        drawer(target, p, 'popcorn', cards ? '群里分享的卡片' : '群里分享的链接');
        if (rows(p).length <= 2 && types.length) {
          const category = el('div', 'link-categories');
          add(category, el('h3', '', '内容类别'));
          const tagged = types.reduce((sum, row) => sum + (Number(row.value) || 0), 0);
          types.slice(0, 3).forEach(row => {
            const item = el('div', 'link-category-meter');
            const bar = el('span', 'link-category-fill');
            const share = tagged > 0 ? Number(row.value) / tagged : 0;
            bar.style.setProperty('--share', Math.max(0, Math.min(1, share)) * 100 + '%');
            add(item, bar, el('span', '', label(row)), el('strong', '', display(row, input.types.unit)));
            add(category, item);
          });
          add(target, category);
        }
      }, [cards ? 'media.cards::personal' : 'social.linkCount::main', cards ? '卡片来源' : '带链接的消息']],
      ['卡片来源', !cards && rows(input.cards).length && (target => drawer(target, input.cards, 'popcorn', '群里分享的卡片')), ['media.cards::personal', '卡片来源']],
      ['内容类别', types.length && (target => drawer(target, input.types, 'clapper', '已分类的分享')), ['topic.linkType::personal', '链接类别']]
    ], context?.personalResult);
  }

  function oldreplies(box, p, input, data) {
    const items = rows(p);
    if (!items.length) return empty(box);
    const route = el('div', 'old-route');
    const controls = el('div', 'old-choices');
    const show = (row, active) => {
      clear(route);
      [...controls.children].forEach(control => control.setAttribute('aria-pressed', String(control === active)));
      const text = row.text || '';
      const [first, ...rest] = text.split('\n');
      const sections = [
        ['原消息', row.sourcePid, row.ts, first.replace(/^原消息[：:]/, ''), 'speech'],
        ['引用回复', row.pid, row.end_ts, rest.join('\n').replace(/^引用回复[：:]/, ''), 'microphone']
      ];
      const messages = el('div', 'old-messages');
      sections.forEach(([kind, pid, ts, quote, glyph], index) => {
        if (index === 1) {
          const gap = el('div', 'old-timeline-gap');
          add(gap, el('span', 'old-timeline-label', '↓ 相隔'), el('strong', '', fmt(row.value) + ' 天'), icon('melt'));
          add(messages, gap);
        }
        const ticket = el('article', 'old-ticket');
        const head = el('header', 'old-ticket-head');
        add(head, icon(glyph), el('h3', '', kind), named(pid, contextName(data, pid)));
        const stamp = el('time', 'old-ticket-time', date(ts));
        add(ticket, head, textBlock(quote), stamp);
        add(messages, ticket);
      });
      add(route, messages);
      if (text) add(route, button('展开原文与回复', () => detail('被引用的旧消息', textBlock(text))));
      window.QQ_POP_MOTION.refresh(route);
    };
    if (items.length === 1) show(items[0]);
    else batch(box, items, 3, row => {
      const control = button('', () => show(row, control), 'story-tab');
      add(control, el('strong', '', fmt(row.value) + ' 天'), el('time', '', date(row.ts)));
      return control;
    }, { wall: controls, onPage: visible => show(visible[0], controls.firstElementChild) });
    add(box, route);
  }

  function longreads(box, p, input, data, kind, source, context) {
    const entries = rows(p);
    const distinct = entries.filter((r, i) => entries.findIndex(item => item.pid === r.pid) === i).slice(0, 3);
    tabs(box, [['长消息选集', target => {
      if (!distinct.length) return empty(target);
      const stack = el('div', 'letter-stack');
      const glyphs = ['shock', 'speech', 'sparkles'];
      distinct.forEach((row, i) => {
        const name = contextName(data, row.pid);
        const full = row.text || '';
        const letter = button('', () => detail(name, textBlock(full)), 'letter-cutout');
        const title = el('div', 'letter-cutout-head');
        const meta = el('div');
        add(meta, el('strong', '', fmt(row.value) + ' 字'), el('time', '', date(row.ts)));
        add(title, icon(glyphs[i]), named(row.pid, name), meta);
        add(letter, title, textBlock(full));
        add(stack, letter);
      });
      add(target, stack);
    }, ['rec.longest::personal', '单条最长消息']],
    ['连续发言', rows(input.flood).length && (target => list(target, rows(input.flood), input.flood)), ['msg.flood::main', '最长连续发言']]
    ], context?.personalResult);
  }

  function forward(box, p, input, data) {
    const wall = el('div', 'dispatch-belt');
    const perSender = p.people > 0 && Number.isFinite(p.value)
      ? Math.round(p.value / p.people * 10) / 10 : null;
    const totalMessages = data.group?.analyzedMessages;
    const messageShare = totalMessages > 0 && Number.isFinite(p.messages) && p.messages <= totalMessages
      ? (p.messages / totalMessages * 100).toFixed(1) : null;
    const messageMetric = messageShare == null
      ? ['带转发的消息', p.messages, '条'] : ['转发消息占比', messageShare, '%'];
    const parts = [['合并转发', Number.isFinite(p.value) ? p.value : display(p), Number.isFinite(p.value) ? '份' : ''],
      ['发送人数', p.people, '人'], messageMetric, ['发送者人均', perSender, '份']];
    parts.forEach(([name, value, unit], i) => {
      if (value == null) return;
      const parcel = el('div', 'dispatch-parcel');
      const count = el('strong', '', typeof value === 'number' ? fmt(value) : value);
      if (unit) add(count, el('small', '', unit));
      add(parcel, el('span', '', name), count);
      add(parcel, icon(['clapper', 'microphone', 'speech', 'eyes'][i], 'parcel-sticker'));
      if (i === 0) add(parcel, icon('upside', 'dispatch-reaction'));
      add(wall, parcel);
    });
    add(box, wall);
    const senders = rows(input.people);
    if (senders.length) {
      const details = el('div', 'dispatch-labels');
      const head = el('div', 'dispatch-label-head');
      add(head, icon('disk'), el('h3', '', '转发次数排行'));
      add(details, head);
      const vouchers = el('div', 'story-list dispatch-vouchers');
      senders.slice(0, 8).forEach(row => {
        const slip = button('', () => {
          const detailBody = el('div');
          facts(detailBody, [['合并转发', display(row, input.people?.unit)],
            ['带转发的消息', Number.isFinite(row.messages) ? fmt(row.messages) + ' 条' : null],
            ['占本人全部消息', Number.isFinite(row.share) ? (row.share * 100).toFixed(1) + '%' : null]]);
          detail(label(row), detailBody);
        }, 'story-list-row');
        add(slip, named(row.key, label(row)), el('strong', '', display(row, input.people?.unit)));
        if (p.value > 0 && Number.isFinite(row.value)) {
          const track = el('span', 'dispatch-voucher-track');
          track.setAttribute('aria-hidden', 'true');
          const fill = el('i');
          const share = row.value / p.value * 100;
          fill.style.width = share + '%';
          add(track, fill);
          add(slip, track, el('small', 'dispatch-voucher-share', share.toFixed(1) + '%'));
        }
        add(vouchers, slip);
      });
      add(details, vouchers);
      add(box, details);
    }
  }

  function numeric(box, p) {
    const items = rows(p);
    if (!items.length) return empty(box);
    const slate = el('div', 'subtitle-slate');
    const choices = el('div', 'story-tabs subtitle-notes');
    const paint = (r, active) => {
      clear(slate);
      [...choices.children].forEach(b => b.setAttribute('aria-pressed', String(b === active)));
      const strip = el('div', 'number-caption');
      add(strip, el('strong', 'subtitle-number', label(r)), icon('clapper', 'subtitle-clapper'));
      add(slate, strip, el('p', 'subtitle-reading', display(r, ' 次')));
      const samples = (r.samples || []).filter(text => typeof text === 'string' && text).slice(0, 2);
      if (samples.length) {
        const opener = button('', () => {
          const examples = el('div');
          samples.forEach(text => add(examples, textBlock(text)));
          detail('数字梗原话', examples);
        }, 'subtitle-excerpt');
        opener.setAttribute('aria-label', '展开数字梗原话');
        samples.forEach(text => add(opener, el('span', '', text)));
        add(slate, opener);
      }
      window.QQ_POP_MOTION.refresh(slate);
    };
    add(box, slate);
    batch(box, items, 5, row => {
      const choice = button('', () => paint(row, choice), 'story-tab');
      add(choice, el('strong', '', label(row)), el('small', '', fmt(row.value) + ' 次'));
      return choice;
    }, { balanceLast: true, wall: choices, onPage: visible => paint(visible[0], choices.firstElementChild) });
  }



  const renderers = {
    stickers, cloud, 'long-memes': longMemes, repeat, names: nameCards,
    habits,
    inventory,
    actions, calendar, memes: excerpts, numeric,
    newcomers,
    map, surge,
    replies,
    lengths, shared: boxPairs, links, faces, longreads, oldreplies, forward,
    'details-language': summaries, 'details-social': summaries, 'details-media': summaries, ending
  };

  function draw(box, instance, kind, data, context) {
    box.classList.add('pop-spread', 'electric-poster');
    const payload = instance.payload || {};
    heading(box, instance.options.title || instance.name, kind);
    add(box, editorial(instance, kind));
    const body = el('div', 'full-story-body');
    renderers[kind](body, payload, instance.inputs || {}, data, kind, instance.source,
      { ...context, visibleCount: instance.options.visibleCount });
    add(box, body);
  }

  window.EMOJI_STORIES = { has: kind => Object.hasOwn(renderers, kind), draw, icon, portrait, named, rows, display, heading, headerRail,
    label, detail, empty, note, commentary, editorial, textBlock, facts, button, tabs, batch, list, media, contextName, fmt, date, keepsakeButton, reportExpressions };
})();
