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
    voice: '语音消息', shared: '先后用过同一张图', links: '链接、卡片与内容来源', shares: '小程序与公众号',
    videofeed: '视频号与直播', faces: '聊天记录里的小表情',
    longreads: '聊天原文选集', oldreplies: '被再次引用的旧消息', forward: '顶层合并聊天记录',
    wallet: '群红包与转账', gatherings: '群接龙与通话',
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
    'volume': '手指敲的是键盘，群聊听着像打击乐。',
    'ranking': '本群麦克风没有开关，只有接力棒。',
    'hours': '时钟负责走，群友负责给它配音。',
    'stickers': '键盘休息的时候，表情包接班。',
    'cloud': '有些词在群里住久了，差点该交房租。',
    'long-memes': '有些句子发完就走，有些顺便在群里办了张年卡。',
    'repeat': '第一个人开口，剩下的人负责把回声做成立体声。',
    'names': '聊天窗偶尔也像片尾字幕，名字一行接一行。',
    'habits': '有些话自带签名，发出去都省了落款。',
    'pairs': '你一句我一句，聊天窗差点装不下两支麦。',
    'inventory': '表情包出门遛弯，回来顺手带了个排行榜。',
    'actions': '有时候一个字都没打，动静倒是不小。',
    'calendar': '日历原本只管报日期，现在还兼职记热闹。',
    'memes': '说完会走的叫句子，隔几天回来的叫群梗。',
    'newcomers': '门铃负责响一声，欢迎词归群友即兴发挥。',
    'map': '群聊没有固定座位，坐标图先替大家贴张座位表。',
    'surge': '有些词临时加了个班，忙完连请假条都没留。',
    'numeric': '这些数字不是来考数学的，是聊天时顺路上镜。',
    'replies': '一条消息发出去，有时还能坐着引用回来。',
    'lengths': '有人标点就收工，有人顺手写了个加长版。',
    'voice': '打字太慢的时候，语音条直接接管聊天窗。',
    'shared': '一张图在群里走亲戚，顺手留下了时间戳。',
    'links': '群里传递的除了话筒，还有一串串门牌号。',
    'shares': '顺手丢进群里的卡片，比聊天还热闹。',
    'videofeed': '刷到好玩的顺手一转，群聊秒变放映厅。',
    'faces': '同一张键盘，两班表情轮着上工。',
    'longreads': '聊天窗说收起，作者说还没讲完。',
    'oldreplies': '引用有时候像个时光机，还省了找遥控器。',
    'forward': '有人负责搬运，聊天窗负责腾地方。',
    'wallet': '手速与心意都在场，这里只记次数不提金额。',
    'gatherings': '一条接龙排起长队，一通连麦拉满气氛。',
    'details-language': '字句负责说话，标点在旁边负责表情管理。',
    'details-social': '聊天窗是个接力场，下一棒可能是引用，也可能是复读。',
    'details-media': '聊天窗看着不大，图和附件住进去倒挺挤。',
    'ending': '这期群聊先合上，麦克风暂时寄存在纪念卡里。',
    'my-identity': '群聊工牌已制作，岗位名称由你本人现场发挥。',
    'my-gallery': '键盘今天可以轮休，表情也有自己的值班表。',
    'my-expressions': '常用的词说顺了，连输入法都快学会抢答。',
    'my-rhythm': '聊天窗没有打卡机，时钟倒记得你何时来过。',
    'my-connections': '聊天不是独角戏，这几位在你的记录里有对手戏。',
    'my-lengths': '字数不负责评判气势，偶尔负责撑开聊天框。',
    'my-repetition': '一句话有了队形，复制键就有了用武之地。',
    'my-records': '聊天记录平时往上滚，今天翻出来当个片花。',
    'my-extras': '群聊工牌背面还有地方，顺手贴几枚数据章。',
    'my-closing': '群聊可以继续，这张卡先替你按一下暂停。'
  };
  const rows = payload => (payload?.rows || payload?.pairs || payload?.words || payload?.records ||
    payload?.bins || payload?.points || payload?.checks || payload?.edges || payload?.cells || []).filter(valid);
  const label = row => row?.name || row?.label || row?.word || row?.text || row?.x || '—';
  const display = (row, unit = '') => {
    if (!valid(row)) return '—';
    return row.display ?? (typeof row.value === 'number' ? number.format(row.value) + unit : row.value ?? '—');
  };
  const fmt = value => Number.isFinite(value) ? number.format(value) : '—';
  function formatSeconds(sec) {
    if (!Number.isFinite(sec) || sec <= 0) return '0"';
    const total = Math.round(sec);
    const hours = Math.floor(total / 3600);
    const mins = Math.floor((total % 3600) / 60);
    const secs = total % 60;
    if (hours > 0) return `${hours}h${String(mins).padStart(2, '0')}'${String(secs).padStart(2, '0')}"`;
    if (mins > 0) return `${mins}'${String(secs).padStart(2, '0')}"`;
    return `${secs}"`;
  }
  // Budget each single-line reading in ems so only the digits shrink, not the surrounding layout.
  function reading(node, text) {
    node.textContent = text;
    const width = Array.from(node.textContent).reduce((sum, char) => sum +
      (/\d/.test(char) ? .65 : /[,.\s]/.test(char) ? .36 : 1.05), 0);
    node.style.setProperty('--reading-ems', Math.max(1, width));
    return node;
  }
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
    const path = 'assets/emoji/' + (name || 'sparkles') + '.png';
    img.src = window.__REPORT_ASSETS__?.[path] || './' + path;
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

  function asterisk() {
    const mark = el('span', 'pop-star');
    mark.setAttribute('aria-hidden', 'true');
    for (const angle of [0, 45, 90, 135]) {
      const ray = el('i');
      ray.style.rotate = angle + 'deg';
      add(mark, ray);
    }
    return mark;
  }

  function detail(title, content, { opener = document.activeElement } = {}) {
    const dialog = el('dialog', 'story-dialog');
    dialog.setAttribute('aria-label', title);
    const close = button('关闭', () => dialog.close());
    close.autofocus = true;
    const head = el('header', 'story-dialog-head');
    add(head, el('h3', '', title), close);
    add(dialog, head, content);
    dialog.addEventListener('close', () => {
      dialog.remove();
      if (opener?.isConnected) opener.focus({ preventScroll: true });
    }, { once: true });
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

  function tabs(box, options, personalResult, initial = 0) {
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
      pane.dispatchEvent(new Event('storycontentchange', {bubbles: true}));
      window.QQ_POP_MOTION.refresh(pane);
    };
    views.forEach(([name], i) => {
      const tab = button(name, () => select(i), 'story-tab');
      tab.dataset.verifyState = 'tab-' + (i + 1);
      add(controls, tab);
    });
    add(box, controls, pane);
    select(Math.min(initial, views.length - 1));
  }

  const adaptiveBatches = new WeakMap();

  function fitBatches(slot, fits, reset) {
    for (const wall of slot.querySelectorAll('[data-adaptive-batch]')) {
      adaptiveBatches.get(wall)?.(fits, reset);
    }
  }

  function batch(box, items, size, paint, {
    balanceLast = false, wall = el('div', 'story-wall'), onPage, minSize = Math.min(size, 2), minLastSize = 1, controlsHost = box, paintPage, fitsWithin
  } = {}) {
    if (!items.length) return empty(box);
    let pages;
    let page = 0;
    let anchor = 0;
    let pageSize = 0;
    const count = el('span', 'story-batch-number');
    const control = el('div', 'story-batch');
    function draw() {
      clear(wall);
      const [start, end] = pages[page];
      const visible = items.slice(start, end);
      if (paintPage) paintPage(wall, visible, {index: page, size: pageSize});
      else visible.forEach((row, i) => add(wall, paint(row, start + i, i)));
      count.textContent = (page + 1) + ' / ' + pages.length;
      control.hidden = pages.length === 1;
      if (control.firstChild) count.setAttribute('aria-live', 'polite');
      onPage?.(visible);
    }
    function paginate(perPage) {
      if (perPage === pageSize) return;
      pageSize = perPage;
      pages = Array.from({ length: Math.ceil(items.length / perPage) }, (_, index) => {
        const start = index * perPage;
        return [start, Math.min(start + perPage, items.length)];
      });
      if (pages.length > 1) {
        const last = pages.at(-1);
        const previous = pages.at(-2);
        const tail = last[1] - last[0];
        if (tail < minLastSize) {
          // Keep the previous batch full and repeat just enough entries in the final batch.
          last[0] = last[1] - Math.min(perPage, minLastSize);
        } else if (balanceLast && perPage > 1 && tail === 1) {
          last[0]--;
          previous[1]--;
        }
      }
      page = pages.findLastIndex(([start]) => start <= anchor);
      draw();
    }
    add(box, wall);
    if (items.length > Math.min(size, minSize)) {
      const next = button('换一批', () => {
        page = (page + 1) % pages.length;
        anchor = pages[page][0];
        draw();
        window.QQ_POP_MOTION.refresh(wall);
      });
      if (wall.classList.contains('word-tokens')) next.dataset.verifyState = 'next-words';
      add(control, count, next);
      add(controlsHost, control);
    }
    paginate(size);
    if (minSize < size && items.length > minSize && window.QQ_STAGE.layout?.viewport !== 'flat') {
      wall.dataset.adaptiveBatch = '';
      adaptiveBatches.set(wall, (fits, reset) => {
        if (wall.contains(document.activeElement)) return;
        if (reset) {
          delete wall.dataset.batchDensity;
          paginate(size);
        }
        const fitsBatch = fitsWithin ? () => fitsWithin(wall) : fits;
        if (fitsBatch()) return;
        wall.dataset.batchDensity = 'compact';
        for (let perPage = Math.min(pageSize, items.length); perPage >= minSize; perPage--) {
          paginate(perPage);
          if (fitsBatch()) break;
        }
      });
    }
  }

  function list(box, items, payload, limit = 6, adaptive = false) {
    if (!items.length) return empty(box);
    const group = el('ul', 'story-list');
    const rowNode = row => {
      const line = el('li', 'story-list-row');
      const text = row.a_name ? row.a_name + ' ＋ ' + (row.b_name || '群友') : label(row);
      const pid = row.pid ?? row.key;
      const person = row.name && window.QQ_STAGE.data?.roster?.some(member => String(member.pid) === String(pid));
      add(line, person ? named(pid, text) : el('span', '', text), el('strong', '', display(row, payload?.unit)));
      return line;
    };
    if (adaptive) return batch(box, items, limit, rowNode, {wall: group, minSize: 1});
    items.slice(0, limit).forEach(row => add(group, rowNode(row)));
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

  function mediaSources(row, data, alternatives = []) {
    return [...new Set([data.media?.images?.[row?.md5 || row?.key], row?.imageUrl, ...alternatives])]
      .filter(url => typeof url === 'string' && url);
  }

  function media(row, data, caption, alternatives) {
    const urls = mediaSources(row, data, alternatives);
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
    const items = window.QQ_UTIL.limitItems(window.QQ_UTIL.qualifiedItems(rows(p), context?.minimumValue), context?.visibleCount ?? 27);
    if (!items.length) return empty(box);
    const wall = el('div', 'sticker-wall');
    const top = items[0];
    const hasAnyImage = items.some(r => data.media?.images?.[r.md5 || r.key] || r.imageUrl);
    add(wall, posterCounter('heart', '使用最多的一张', fmt(top.value) + ' 次',
      Number.isFinite(top.users) ? fmt(top.users) + ' 人用过' : ''));
    const openDetail = row => {
      const body = el('div', 'story-image-detail');
      if (hasAnyImage || data.media?.images?.[row.md5 || row.key] || row.imageUrl) {
        add(body, media(row, data, '群聊表情包'));
      }
      facts(body, [['使用次数', fmt(row.value) + ' 次'], ['使用人数', row.users],
        ['首次观测', date(row.first_ts)], ['最后观测', date(row.last_ts)]]);
      if (row.members?.length) {
        const cast = el('div', 'gallery-cast');
        row.members.slice(0, 6).forEach(pid => add(cast, portrait(pid, contextName(data, pid))));
        add(body, cast);
      }
      detail('表情包使用记录', body);
    };
    if (!hasAnyImage) {
      wall.classList.add('sticker-wall-fallback');
      add(wall, el('p', 'sticker-fallback-note', '本次未下载贴纸原图，保留使用次数统计'));
      const peak = Math.max(1, ...items.map(r => Number(r.value) || 0));
      batch(wall, items, 6, (row, index) => {
        const tile = button('', () => openDetail(row), 'sticker-print sticker-rank-row');
        const rank = row.rank ?? index + 1;
        tile.setAttribute('aria-label', '第 ' + rank + ' 名表情包，使用 ' + fmt(row.value) + ' 次');
        const stats = el('div', 'sticker-print-stats');
        add(stats, el('span', '', String(rank).padStart(2, '0')),
          el('strong', '', fmt(row.value) + ' 次'));
        const bar = el('div', 'sticker-rank-bar');
        bar.setAttribute('aria-hidden', 'true');
        const fill = el('i');
        fill.style.width = Math.max(6, (Number(row.value) || 0) / peak * 100) + '%';
        add(bar, fill);
        const users = Number.isFinite(row.users) ? el('small', 'sticker-rank-users', fmt(row.users) + ' 人用过') : null;
        add(tile, stats, bar, users);
        return tile;
      }, {balanceLast: true, minSize: 3});
      add(box, wall);
      return;
    }
    batch(wall, items, 9, (row, index) => {
      const tile = button('', () => openDetail(row), 'sticker-print');
      const rank = row.rank ?? index + 1;
      tile.setAttribute('aria-label', '第 ' + rank + ' 名表情包，使用 ' + fmt(row.value) + ' 次');
      const stats = el('div', 'sticker-print-stats');
      add(stats, el('span', '', String(rank).padStart(2, '0')),
        el('strong', '', fmt(row.value) + ' 次'));
      const image = data.media?.images?.[row.md5 || row.key] || row.imageUrl;
      add(tile, image ? media(row, data, '群聊表情包') : el('span', 'sticker-print-unavailable', '原图未收录'), stats);
      return tile;
    }, {balanceLast: true, minSize: 3});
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
    box.dataset.verifyRequired = 'word-blackboard word-evidence';
    function words(target, payload) {
      const values = rows(payload);
      if (!values.length) return empty(target);
      const cloud = el('div', 'word-blackboard');
      const tokens = el('div', 'word-tokens');
      const evidence = el('div', 'word-evidence');
      cloud.dataset.verifyRegion = 'word-blackboard';
      evidence.dataset.verifyRegion = 'word-evidence';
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
      let selectedWord = values[0];
      const sheet = el('div', 'word-sheet');
      const board = el('div', 'word-board');
      add(cloud, icon('megaphone', 'word-board-art'), tokens);
      add(board, cloud);
      add(sheet, board, evidence);
      add(target, sheet);
      function selectWord(row) {
        selectedWord = row;
        [...tokens.children].forEach(button => button.setAttribute('aria-pressed', String(button.wordRow === row)));
        paint(row);
      }
      batch(cloud, values, 24, (r, index) => {
        const word = button(r.word || label(r), () => {
          selectWord(r);
          window.QQ_POP_MOTION.refresh(evidence);
        }, 'word-token');
        word.wordRow = r;
        word.dataset.tier = index === 0 ? 'lead' : index < 4 ? 'high' : index < 9 ? 'middle' : 'tail';
        word.setAttribute('aria-label', (r.word || label(r)) + '，' + display(r));
        word.title = r.word || label(r);
        return word;
      }, {wall: tokens, minSize: 12, controlsHost: board, onPage: visible => {
        selectWord(visible.includes(selectedWord) ? selectedWord : visible[0]);
      }});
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
      const excerpt = row.label || row.text || '复读原话已隐藏';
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
      ['复读现场', target => batch(target, values, 3, snippet, { balanceLast: true, minSize: 1 }), ['meme.repeat::personal', '复读', '起头段数排名']],
      ['起头的人', rows(input.start).length && (target => list(target, rows(input.start), input.start, 6, true)), ['meme.repeatInitiators::main', '起头段数']],
      ['接过的人', rows(input.follow).length && (target => list(target, rows(input.follow), input.follow, 6, true)), ['meme.repeatFollowers::main', '接着复读的次数']]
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
    const tails = input.verbs?.tailExamples;
    if (Array.isArray(tails) && tails.length) {
      const strip = el('section', 'action-tails');
      const tags = el('div', 'action-tails-list');
      tails.slice(0, 6).forEach(item => {
        const text = String(item.text || '').trim();
        if (!text) return;
        const chip = el('span', 'action-tail-chip');
        chip.title = `「${text}」×${fmt(item.count)}`;
        add(chip, el('span', '', `「${text}」`), Number.isFinite(item.count) ? el('strong', '', `×${fmt(item.count)}`) : null);
        add(tags, chip);
      });
      if (tags.children.length) {
        add(strip, el('span', 'action-tails-label', '拍一拍热门后缀'), tags);
        add(box, strip);
      }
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
    }, {minSize: 1}), ['rel.interact::personal', '平台动作搭档']],
    ['发出动作', rows(input.sent).length && (target => list(target, rows(input.sent), input.sent, 6, true)), ['social.interactSent::main', '发出的平台动作']],
    ['收到动作', rows(input.received).length && (target => list(target, rows(input.received), input.received, 6, true)), ['social.interactRecv::main', '收到的平台动作']]
    ], context?.personalResult);
  }

  function habits(box, p, input) {
    const values = rows(p).filter(r => r.words?.length);
    const punctuation = rows(input.punct).filter(row => typeof row.label === 'string');
    if (!values.length && !punctuation.length) return empty(box);
    const board = el('div', 'habit-board guessing');
    box.dataset.verifyRequired = [values.length && 'habit-board', punctuation.length && 'punctuation-cast']
      .filter(Boolean).join(' ');
    board.dataset.verifyRegion = 'habit-board';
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
    }, {balanceLast: true, minSize: 2, minLastSize: 2});
    if (values.length) add(box, board);
    if (punctuation.length) {
      const style = el('section', 'punctuation-cast');
      style.dataset.verifyRegion = 'punctuation-cast';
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
      }, { wall: grid, balanceLast: true, minLastSize: 2 });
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
      const summary = el('span', 'calendar-reading-date');
      add(summary, el('time', '', key));
      if (active) add(summary, reading(el('span', 'calendar-reading-people'), display(active) + '发言'));
      add(readout, reading(el('strong'), row ? display(row) : '—'), summary);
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
            reading(el('strong'), fmt(row.count ?? row.value) + ' 条'));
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
      const parts = window.QQ_UTIL.phraseHighlights(rows(payload));
      const entries = parts.highlights.concat(parts.variants);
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
    }, { wall, balanceLast: true, minSize: 3 });
  }

  function behaviorLegend(threshold, data) {
    const resolvedData = data || window.QQ_STAGE?.data;
    const faceLabel = resolvedData?.faceLabel || '自带表情';
    const hasMarketFace = !resolvedData?.capabilities || resolvedData.capabilities.includes('emote.market_face');
    const visualParts = ['图片', '贴纸', faceLabel, ...(hasMarketFace ? ['商城表情'] : []), '正文 emoji '];
    const visualList = visualParts.slice(0, -1).join('、') + '和' + visualParts.at(-1);
    const view = el('div', 'map-letter-guide');
    const midpoint = '每项以发言样本达标成员的中位数分界。';
    if (!Number.isInteger(threshold)) {
      note(view, '这份报告沿用旧版群聊行为分型。' + midpoint);
      note(view, '达到或超过中位数时，主动 @ 与引用回复记 E，长消息占比记 S，图片和表情相对消息量记 T，活跃日覆盖记 J。低于中位数分别记 I、N、F、P。');
      return view;
    }
    note(view, '群聊 MBTI（Member Behavior Type Indicator）按聊天记录划分行为类型。' + midpoint + '达到或超过取左侧字母，低于取右侧。');
    const axes = [
      ['主动 @（排除 @ 全体）与引用回复数之和，除以个人消息数。', ['E', 'Engages', '主动社交'], ['I', 'Individual', '独来独往']],
      [`至少 ${threshold} 字的消息占个人消息的比例。`, ['N', 'Narrative', '长篇抽象'], ['S', 'Short', '短句具体']],
      [`${visualList}的总次数，除以个人消息数。`, ['F', 'Faces', '视觉表达'], ['T', 'Textual', '文字理性']],
      ['个人发言天数占全群有发言天数的比例。', ['J', 'Joins', '规律常驻'], ['P', 'Pop-in', '随缘闪现']]
    ];
    axes.forEach(([description, ...letters]) => {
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
    return view;
  }

  function map(box, p, input, data) {
    const values = rows(p);
    let pageIndex = 0;
    const maps = p.behaviorMaps || [];
    if (!maps.length) return list(box, values, p);
    const axisNames = {EI: '互动', SN: '长文', TF: '图与表情', JP: '活跃日'};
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
        add(quadrant, el('strong', '', axisNames[item.xAxis] + x), el('small', '', axisNames[item.yAxis] + y));
        add(guides, quadrant);
      }
      add(field, guides);

      const members = new Map(values.map(row => [String(row.key), row]));
      const points = (item.points || []).filter(point => members.has(String(point.key)));
      const size = 12;
      const pages = Math.max(1, Math.ceil(points.length / size));
      const status = el('span', 'story-batch-number');
      status.setAttribute('aria-live', 'polite');
      function paint() {
        field.querySelectorAll('.behavior-dot').forEach(dot => dot.remove());
        readerName.hidden = true;
        reading.textContent = '点头像看这位群友的读数';
        const index = pageIndex % pages;
        status.textContent = (index + 1) + ' / ' + pages;
        const clusters = [];
        for (const point of points.slice(index * size, (index + 1) * size)) {
          const r = members.get(String(point.key));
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
      }
      paint();
      const controls = el('div', 'map-readout');
      add(readout, readerName, reading);
      const horizontal = posterCounter('speech', '横轴', item.xLabel);
      if (item.xLabel === '图片表情 / 消息') {
        const label = horizontal.querySelector('strong');
        label.title = item.xLabel;
        clear(label);
        add(label, el('span', 'map-axis-full', item.xLabel), el('span', 'map-axis-short', '图与表情频率'));
      }
      add(controls, icon('cool', 'map-mark'), horizontal, posterCounter('sparkles', '纵轴', item.yLabel));
      const legend = button('地图图例', event => {
        detail('地图图例', behaviorLegend(p.longMessageChars, data), { opener: event.currentTarget });
      }, 'map-type-help');
      legend.setAttribute('aria-haspopup', 'dialog');
      if (pages > 1) {
        const nav = el('div', 'map-navigation');
        const next = button('换一批', () => {
          pageIndex = (pageIndex + 1) % pages;
          paint();
          window.QQ_POP_MOTION.refresh(field);
        }, 'map-type-help');
        add(nav, legend, status, next);
        add(target, controls, field, readout, nav);
      } else add(target, controls, field, readout, legend);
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
        facts(view, [['日期', row.day], ['当日出现', fmt(row.count) + ' 次（同条内重复也计数）'],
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
    }, {balanceLast: true, minSize: 1});
    add(box, front);
  }

  function faces(box, p, input, data, kind, source, context) {
    const facePayload = input.faces || (source === 'face.top::main' ? p : null);
    const faceTitle = facePayload?.faceLabel || facePayload?.facts?.faceLabel || '自带表情';
    const faceCollection = facePayload?.collection || facePayload?.facts?.collection || 'qq-faces';
    const panels = [
      [faceTitle, facePayload, 'face.top::personal', faceCollection],
      ['Unicode Emoji', input.emoji || (source === 'emoji.top::main' ? p : null), 'emoji.top::personal', '']
    ].filter(([, payload]) => rows(payload).length);
    const labels = [];
    if (panels.length === 1) {
      const [title, payload, , collection] = panels[0];
      const top = rows(payload)[0];
      add(box, posterCounter(collection ? 'upside' : 'sparkles', title + ' · 使用最多',
        label(top).replace(/^\//, ''), display(top, payload.unit)));
      if (collection) note(box, '这段聊天里没有统计到 Unicode Emoji。');
    }
    function focusMetric(source, title, control) {
      context?.personalResult?.select([source, '常用 ' + title, '使用次数']);
      labels.forEach(label => label.setAttribute('aria-pressed', String(label === control)));
    }
    const groups = panels.map(([title, payload, metric, collection]) => {
      const entries = rows(payload);
      const head = el('h3', 'story-subhead');
      const control = context?.personalResult && button(title, () => focusMetric(metric, title, control), 'face-metric');
      if (control) {
        control.setAttribute('aria-label', '查看我的' + title);
        labels.push(control);
      }
      add(head, control || title);
      return {entries, title, head, unit: payload.unit, collection};
    });
    const makeKey = (r, title, unit, collection = '') => {
      const key = el('div', 'face-key');
      const value = label(r);
      const url = collection && window.REPORT_SHARED_ASSETS.image(collection, r.faceId || value);
      if (url) {
        const image = el('img');
        image.src = url;
        image.alt = value;
        add(key, image);
      } else if (title === 'Unicode Emoji' && unicodeArt[value]) add(key, icon(unicodeArt[value], 'unicode-picture'));
      else add(key, el('span', '', value));
      add(key, el('small', '', display(r, unit)));
      return key;
    };
    const total = Math.max(0, ...groups.map(group => group.entries.length));
    batch(box, Array.from({length: total}, (_, i) => i), 5, null, {
      wall: el('div', 'face-batches'), minSize: 2,
      paintPage: (wall, _visible, {index, size}) => {
        for (const {entries, title, head, unit, collection} of groups) {
          const start = Math.min(index, Math.ceil(entries.length / size) - 1) * size;
          const grid = el('div', 'face-keys');
          entries.slice(start, start + size).forEach(row => add(grid, makeKey(row, title, unit, collection)));
          add(wall, head, grid);
        }
      }
    });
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
        const entries = rows(payload);
        if (!entries.length) continue;
        const side = el('section', 'talk-channel');
        side.classList.toggle('talk-channel-sparse', entries.length < 3);
        const strip = el('div', 'talk-channel-head');
        add(strip, el('h3', '', name), icon(name === '发出引用' ? 'microphone' : 'eyes'));
        add(side, strip);
        const top = entries[0];
        add(side, posterCounter(name === '发出引用' ? 'speech' : 'handshake', '最高记录', display(top, payload.unit)));
        batch(side, entries, 6, item => {
          const line = el('div', 'talk-voice');
          add(line, named(item.key, label(item)), el('span', '', display(item, payload.unit)));
          return line;
        }, {wall: el('div', 'talk-roster'), minSize: 2, fitsWithin: wall => wall.scrollHeight <= wall.clientHeight + 1});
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
      '发出提及': 'microphone', '收到提及': 'megaphone', '复读搭档': 'speech', '被引用频次': 'eyes',
      '引用回复占比': 'sparkles', '常用图': 'heart', '个人独用图': 'cool', '图片与消息': 'speech',
      '文件类型': 'clapper', '最大文件': 'exploding-head', '表情包月趋势': 'bolt', '资源大小': 'balloon'
    };
    const mediaGlyphs = { '常用图': 'camera', '个人独用图': 'camera-with-flash', '图片与消息': 'speech',
      '文件类型': 'disk', '最大文件': 'clapper', '表情包月趋势': 'party', '资源大小': 'balloon' };
    const grid = el('div', 'summary-grid');
    const isLanguage = kind === 'details-language';
    const languageOrder = ['语气词', '颜文字', '纯标点', '撤回', '单条消息内重复', '周末节奏'];
    const entries = isLanguage ? languageOrder.filter(name => input[name]).map(name => [name, input[name]]) : Object.entries(input);
    batch(box, entries, entries.length, ([name, payload]) => {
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
      return card;
    }, {wall: grid, minSize: Math.min(3, entries.length), minLastSize: 2});
  }

  function ending(box, p, input, data, kind, source, context) {
    const dates = (data.group?.selectedRange || data.group?.range || []).join(' — ');
    const check = rows(input.volume).find(row => row.label === '消息条数');
    const datesBadge = dates ? el('p', 'ending-dates', dates) : null;

    box.dataset.verifyRequired = 'ending-meters ending-actions';
    const meters = el('div', 'ending-meters');
    meters.dataset.verifyRegion = 'ending-meters';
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
    controls.dataset.verifyRegion = 'ending-actions';
    let stickers = rows(input.stickers).slice(0, 3).map(row => ({
      url: data.media?.images?.[row.md5 || row.key] || row.imageUrl, count: row.value
    })).filter(sticker => sticker.url);
    if (!stickers.length && input.faces) {
      const faceCollection = input.faces.collection || input.faces.facts?.collection || data.faceCollection || 'qq-faces';
      stickers = rows(input.faces).slice(0, 3).map(row => ({
        url: window.REPORT_SHARED_ASSETS?.image(faceCollection, row.faceId || String(label(row)).replace(/^\//, '')),
        count: row.value
      })).filter(sticker => sticker.url);
    }
    const sum = payload => payload ? rows(payload).reduce((total, row) =>
      total + (Number.isFinite(row.value) ? row.value : 0), 0) : null;
    const save = keepsakeButton('预览群聊纪念卡', {
      group: true,
      name: "群聊纪念卡",
      groupName: data.group?.name,
      groupAvatar: data.group?.avatarUrl || '',
      messageCount: display(check),
      range: dates,
      lineUp: [
        rows(input.volume).find(row => row.label === '参与人数')?.value,
        characters?.value
      ],
      days: rows(input.days).filter(row => typeof row.x === 'string' && Number.isFinite(row.value))
        .map(row => ({ date: row.x, count: row.value })),
      groupExpressions: window.QQ_UTIL.phraseHighlights(rows(input.memes)).highlights.map(row => row.text).filter(text => typeof text === 'string' && text.trim()),
      interactions: [sum(input.replies), sum(input.mentions)],
      stickers
    }, 'story-action ending-save');
    add(controls, save, button('回到封面', () => window.QQ_STAGE.goTo(0)));
    if (context.openPerson) add(controls, button('看个人回顾', context.openPerson));
    add(box, controls);
  }

  const avatarRequests = new WeakMap();
  async function posterAvatar(data, pid) {
    if (data.rasterAvatarsUrl && !data.media?.rasterAvatars) {
      if (!avatarRequests.has(data)) {
        const request = fetch(data.rasterAvatarsUrl).then(async response => {
          if (!response.ok) throw new Error('头像准备失败');
          data.media ||= {};
          data.media.rasterAvatars = await response.json();
        }).catch(() => avatarRequests.delete(data));
        avatarRequests.set(data, request);
      }
      await avatarRequests.get(data);
    }
    return window.QQ_STAGE.avatarUrl(pid);
  }

  function keepsakeButton(title, options, className) {
    const open = button(title, event => {
      const content = el('div', 'keepsake-preview');
      const status = el('p', '', '正在生成纪念卡…');
      status.setAttribute('role', 'status');
      const image = el('img');
      image.alt = options.group ? '群聊纪念卡海报' : '个人纪念卡海报';
      image.dataset.poster = 'preview';
      const zoom = button('', toggleZoom, 'keepsake-zoom');
      zoom.hidden = true;
      zoom.setAttribute('aria-label', '全屏查看海报');
      add(zoom, image);
      const hint = el('p', 'keepsake-hint', '点海报放大，可直接截图');
      hint.hidden = true;
      const save = el('a', 'story-action', '保存 PNG 海报');
      save.dataset.poster = 'save';
      save.hidden = true;
      const retry = button('重新生成', build);
      retry.hidden = true;
      add(content, status, zoom, hint, save, retry);
      const dialog = detail('预览纪念卡', content, { opener: event.currentTarget });
      function toggleZoom() {
        const expanded = dialog.toggleAttribute('data-poster-expanded');
        zoom.setAttribute('aria-label', expanded ? '退出海报全屏' : '全屏查看海报');
        zoom.setAttribute('aria-pressed', String(expanded));
      }
      dialog.addEventListener('keydown', event => {
        if (event.key === 'Escape' && dialog.hasAttribute('data-poster-expanded')) {
          event.preventDefault();
          event.stopImmediatePropagation();
          toggleZoom();
        }
      }, true);
      dialog.dataset.poster = 'dialog';
      let url;
      const target = window.QQ_UTIL.groupReportUrl();
      dialog.addEventListener('close', () => {
        if (url) URL.revokeObjectURL(url);
      }, { once: true });
      async function build() {
        retry.hidden = true;
        status.textContent = '正在生成纪念卡…';
        try {
          const avatar = typeof options.avatar === 'function' ? await options.avatar() : options.avatar;
          const { blob, filename } = await drawKeepsake({ ...options, avatar }, target);
          if (!dialog.open) return;
          url = URL.createObjectURL(blob);
          image.src = save.href = url;
          save.download = filename;
          zoom.hidden = hint.hidden = save.hidden = false;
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


  async function drawKeepsake({ group = false, name, groupName, groupAvatar, messageCount, range, words = [], avatar, stickers = [], lineUp = [], days = [], groupExpressions = [], interactions = [], rank, activeDays, hours, longest, stickerUses, badges = [] }, target) {
    const code = target ? window.qrcode(0, 'M') : null;
    if (code) {
      code.addData(target, 'Byte');
      code.make();
    }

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
    const [portrait, groupPortrait, art, images] = await Promise.all([
      loadImage(avatar),
      group && groupAvatar ? loadImage(groupAvatar) : null,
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
      const hasGroupAvatar = Boolean(group && groupPortrait);
      const textX = hasGroupAvatar ? edge + 78 : edge;
      const textShift = textX - edge;
      if (hasGroupAvatar) {
        ctx.save();
        const r = 30, cx = edge + r + 3, cy = 1298;
        circle(cx, cy, r + 4, white);
        ctx.beginPath();
        ctx.arc(cx, cy, r, 0, Math.PI * 2);
        ctx.clip();
        const d = Math.min(groupPortrait.naturalWidth, groupPortrait.naturalHeight);
        ctx.drawImage(groupPortrait, (groupPortrait.naturalWidth - d) / 2, (groupPortrait.naturalHeight - d) / 2, d, d,
          cx - r, cy - r, r * 2, r * 2);
        ctx.restore();
      }
      if (publishedGroup) type(publishedGroup,textX,1297,710 - textShift,35,white,{min:24});
      if (code) type('扫码回顾群聊报告',textX,publishedGroup?1335:1312,672 - textShift,24,white,{weight:700});
      if (coveredDays > 0) type(fmt(coveredDays)+' DAYS RECAP',textX,publishedGroup?1366:1347,661 - textShift,18,white,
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
      if (!code) return;
      const modules = code.getModuleCount();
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
      for (const extraKey of ['语音', '红包转账', '小程序']) {
        if (facts.length < 3 && n.get(extraKey)) facts.push([extraKey, n.get(extraKey)]);
      }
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
      } else if (n.get('语音')) {
        pill('语音时长  '+n.get('语音'),edge,1211,397,37,lime,22);
      } else if (n.get('红包转账')) {
        pill('红包与转账  '+n.get('红包转账'),edge,1211,397,37,lime,22);
      }
    }
    function groupNotes() {
      const expressions = [...new Set(groupExpressions.map(clean).filter(Boolean))];
      if (expressions.length) {
        type('常见表达', edge, 952, 480, 23, white, {weight: 690});
        const quote = expression => '“' + expression + '”';
        const line = items => items.map(quote).join('  ');
        const visible = expressions.slice(0, 3);
        const quoteWidth = 530;
        const quoteSize = 38;
        font(quoteSize);
        while (visible.length > 1 && ctx.measureText(line(visible)).width > quoteWidth) visible.pop();
        const first = line(visible);
        if (ctx.measureText(first).width <= quoteWidth) {
          type(first, edge, 1016, quoteWidth, quoteSize, white);
        } else {
          // A long leading expression gets both lines before we truncate its tail.
          const letters = glyphs(first);
          let prefix = '';
          while (letters.length && ctx.measureText(prefix + letters[0]).width <= quoteWidth) prefix += letters.shift();
          type(prefix, edge, 994, quoteWidth, quoteSize, white);
          type(letters.join('').trimStart(), edge, 1038, quoteWidth, quoteSize, white);
        }
      }
      const [replies,mentions]=interactions;
      const y=expressions.length?1075:958;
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
    }, {balanceLast: true, minSize: 2, minLastSize: 2});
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
      batch(target, items, 6, r => {
        const line = el('li', 'length-row');
        const track = el('div', 'length-track');
        const fill = el('div', 'length-fill');
        fill.style.setProperty('--length', Math.min(100, Math.max(0, Number(r.value) || 0) / peak * 100) + '%');
        add(track, fill);
        add(line, named(r.key, label(r)), track, el('strong', '', display(r, payload.unit)));
        return line;
      }, {wall: strip, minSize: 1});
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
    const mostFirst = (a, b) => Number(b.value) - Number(a.value);
    function drawer(target, payload, glyph, title, {categories = false} = {}) {
      const items = rows(payload).sort(mostFirst);
      if (!items.length) return empty(target);
      const total = payload.total ?? items.reduce((sum, row) => sum + (Number(row.value) || 0), 0);
      const shelf = el('div', 'link-shelf');
      const only = items.length === 1 ? items[0] : null;
      const counter = posterCounter(only ? 'speech' : glyph, title, fmt(total) + ' 条');
      if (categories) shelf.classList.add('link-shelf-types');
      if (!only && glyph === 'popcorn') counter.querySelector('.emoji')?.classList.add('link-popcorn');
      add(shelf, counter);
      if (!categories) add(shelf.firstElementChild, icon('cool', 'link-reaction'));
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
      add(feature, el('small', '', categories ? '最多的类别' : '最常见来源'), readout);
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
      }, {balanceLast: true, minSize: 1});
      add(target, shelf);
    }
    const cards = source === 'media.cards::main';
    const types = rows(input.types).sort(mostFirst);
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
      ['内容类别', types.length && (target => drawer(target, input.types, 'clapper', '已分类的分享', {categories: true})), ['topic.linkType::personal', '链接类别']]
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
    const seen = new Set();
    const distinct = window.QQ_UTIL.limitItems(rows(p).filter(row => {
      if (seen.has(row.pid)) return false;
      seen.add(row.pid);
      return true;
    }), context.displayLimit);
    tabs(box, [['长消息选集', target => {
      if (!distinct.length) return empty(target);
      const stack = el('div', 'letter-stack');
      const glyphs = ['shock', 'speech', 'sparkles'];
      batch(target, distinct, 3, (row, _index, slot) => {
        const name = contextName(data, row.pid);
        const full = row.text || '';
        const letter = button('', () => detail(name, textBlock(full)), 'letter-cutout');
        const title = el('div', 'letter-cutout-head');
        const meta = el('div');
        add(meta, el('strong', '', fmt(row.value) + ' 字'), el('time', '', date(row.ts)));
        add(title, icon(glyphs[slot]), named(row.pid, name), meta);
        add(letter, title, textBlock(full));
        return letter;
      }, {wall: stack, minSize: 1});
    }, ['rec.longest::personal', '单条最长消息']],
    ['连续发言', rows(input.flood).length && (target => list(target, rows(input.flood), input.flood, 6, true)), ['msg.flood::main', '最长连续发言']]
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
      batch(details, senders, 8, row => {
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
        return slip;
      }, {wall: vouchers, minSize: 2});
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



  function voice(box, p, input, data, kind, source, context) {
    const durPayload = input.duration;
    const cntPayload = input.count;
    const durRows = rows(durPayload);
    const cntRows = rows(cntPayload);
    if (!durRows.length && !cntRows.length) return empty(box);
    if (Number.isFinite(durPayload?.longest) && durPayload.longest > 0) {
      const holder = durPayload.longestPid ? contextName(data, durPayload.longestPid) : '';
      add(box, posterCounter('microphone', '全群单条最长语音', formatSeconds(durPayload.longest), holder));
    } else if (durRows.length) {
      add(box, posterCounter('microphone', '语音总时长第一', formatSeconds(durRows[0].value), label(durRows[0])));
    } else {
      add(box, posterCounter('microphone', '发送语音最多', fmt(cntRows[0].value) + ' 条', label(cntRows[0])));
    }
    function renderList(target, items, payload, isDuration) {
      const peak = Math.max(1, ...items.map(r => Number(r.value) || 0));
      const wall = el('ol', 'voice-wave-list');
      batch(target, items, 6, (row, index) => {
        const line = el('li', 'voice-wave-row' + (index === 0 ? ' is-leading' : ''));
        const pid = row.key ?? row.pid;
        const pct = Math.max(8, Math.min(100, (Number(row.value) || 0) / peak * 100));
        const track = el('div', 'voice-wave-track');
        track.setAttribute('aria-hidden', 'true');
        const fill = el('div', 'voice-wave-fill');
        fill.style.setProperty('--wave', pct + '%');
        add(track, fill);
        const valueText = isDuration
          ? (Number.isFinite(row.value) ? formatSeconds(row.value) : display(row, payload?.unit))
          : (Number.isFinite(row.value) ? fmt(row.value) + ' 条' : display(row, payload?.unit));
        const subText = isDuration
          ? (Number.isFinite(row.count) && row.count > 0 ? fmt(row.count) + ' 条' : '')
          : (Number.isFinite(row.seconds) && row.seconds > 0 ? formatSeconds(row.seconds) : '');
        const metric = el('div', 'voice-wave-metric');
        add(metric, el('strong', 'voice-value', valueText), subText ? el('small', 'voice-sub', subText) : null);
        add(line, el('span', 'voice-rank', String(row.rank ?? index + 1).padStart(2, '0')),
          named(pid, label(row)), track, metric);
        return line;
      }, { wall, minSize: 2 });
    }
    tabs(box, [
      ['按语音时长', durRows.length && (target => renderList(target, durRows, durPayload, true)), ['media.voiceLength::main', '语音总时长']],
      ['按发送条数', cntRows.length && (target => renderList(target, cntRows, cntPayload, false)), ['media.voice::main', '发出语音条数']]
    ], context?.personalResult);
  }

  function shares(box, p, input, data, kind, source, context) {
    const mostFirst = (a, b) => Number(b.value) - Number(a.value);
    const miniPayload = input.miniApp;
    const artPayload = input.article;
    const miniRows = rows(miniPayload).sort(mostFirst);
    const artRows = rows(artPayload).sort(mostFirst);
    if (!miniRows.length && !artRows.length) return empty(box);
    function drawer(target, items, payload, glyph, noun, counterTitle) {
      if (!items.length) return empty(target);
      const total = Number.isFinite(payload?.shares) ? payload.shares
        : items.reduce((sum, row) => sum + (Number(row.value) || 0), 0);
      const shelf = el('div', 'share-shelf');
      add(shelf, posterCounter(glyph, counterTitle, fmt(total) + ' 次',
        '涉及 ' + fmt(payload?.total ?? items.length) + ' 个来源'));
      function openDetail(row) {
        const info = el('div', 'share-detail-body');
        facts(info, [
          ['来源', label(row)],
          ['分享次数', display(row, payload?.unit || ' 次')],
          ['转发人数', Number.isFinite(row.people) && row.people > 0 ? fmt(row.people) + ' 人' : null]
        ]);
        const samples = (row.samples || []).filter(t => typeof t === 'string' && t.trim());
        if (samples.length) {
          add(info, el('p', 'section-label', '代表标题'));
          samples.slice(0, 6).forEach(text => add(info, textBlock(text)));
        }
        detail(label(row), info);
      }
      const lead = items[0];
      const feature = button('', () => openDetail(lead), 'share-featured');
      const eyebrow = el('div', 'share-featured-head');
      add(eyebrow, el('small', '', '最常分享的' + noun),
        Number.isFinite(lead.people) && lead.people > 0 ? el('span', 'share-people-pill', fmt(lead.people) + ' 人转发') : null);
      const readout = el('div', 'share-featured-readout');
      const leadName = el('strong', '', label(lead));
      leadName.title = leadName.textContent;
      add(readout, leadName, el('span', '', display(lead, payload?.unit || ' 次')));
      add(feature, eyebrow, readout);
      if (total > 0 && lead.value >= 0 && lead.value <= total) {
        const pct = lead.value / total * 100;
        const bar = el('span', 'share-featured-track');
        bar.setAttribute('aria-hidden', 'true');
        const fill = el('i');
        fill.style.width = pct + '%';
        add(bar, fill);
        add(feature, bar, el('div', 'share-featured-share', '占本页分享 ' + pct.toFixed(1) + '%'));
      }
      if (Array.isArray(lead.samples) && lead.samples[0]) {
        const sampleLine = el('p', 'share-sample-preview', '「' + lead.samples[0] + '」');
        sampleLine.title = lead.samples[0];
        add(feature, sampleLine);
      }
      add(shelf, feature);
      if (items.length > 1) {
        batch(shelf, items.slice(1), 4, (row, index) => {
          const entry = button('', () => openDetail(row), 'share-ticket');
          const copy = el('div', 'share-ticket-copy');
          const name = el('strong', '', label(row));
          name.title = name.textContent;
          const subParts = [];
          if (Number.isFinite(row.people) && row.people > 0) subParts.push(fmt(row.people) + ' 人转发');
          if (Array.isArray(row.samples) && row.samples.length) subParts.push(row.samples[0]);
          add(copy, name, subParts.length ? el('small', '', subParts.join(' · ')) : null);
          add(entry, icon(index % 2 ? 'sparkles' : 'speech'), copy,
            el('span', 'share-ticket-value', display(row, payload?.unit || ' 次')));
          return entry;
        }, { balanceLast: true, minSize: 1 });
      }
      add(target, shelf);
    }
    tabs(box, [
      ['常分享小程序', miniRows.length && (target => drawer(target, miniRows, miniPayload, 'popcorn', '小程序', '全群转发小程序')), ['share.miniApp::personal', '常发小程序']],
      ['公众号与文章', artRows.length && (target => drawer(target, artRows, artPayload, 'speech', '公众号', '全群转发文章卡片')), ['share.article::personal', '常发公众号']]
    ], context?.personalResult);
  }

  function videofeed(box, p, input, data, kind, source, context) {
    const items = rows(p).sort((a, b) => Number(b.value) - Number(a.value));
    if (!items.length) return empty(box);
    const total = Number.isFinite(p.shares) ? p.shares
      : items.reduce((sum, row) => sum + (Number(row.value) || 0), 0);
    const liveTotal = Number.isFinite(p.live) ? p.live
      : items.reduce((sum, row) => sum + (Number(row.live) || 0), 0);
    const foot = liveTotal > 0 ? '含 ' + fmt(liveTotal) + ' 次直播'
      : '涉及 ' + fmt(p.total ?? items.length) + ' 位创作者';
    add(box, posterCounter('clapper', '全群转发视频动态', fmt(total) + ' 次', foot));
    const wall = el('div', 'reel-wall');
    const peak = Math.max(1, ...items.map(r => Number(r.value) || 0));
    batch(box, items, 6, (row, index) => {
      const card = button('', () => {
        const info = el('div', 'reel-detail-body');
        facts(info, [
          ['视频号 / 创作者', label(row)],
          ['转发次数', display(row, p.unit || ' 次')],
          ['转发人数', Number.isFinite(row.people) && row.people > 0 ? fmt(row.people) + ' 人' : null],
          ['其中直播', Number.isFinite(row.live) && row.live > 0 ? fmt(row.live) + ' 次' : null]
        ]);
        const samples = (row.samples || []).filter(t => typeof t === 'string' && t.trim());
        if (samples.length) {
          add(info, el('p', 'section-label', '代表视频标题'));
          samples.slice(0, 6).forEach(text => add(info, textBlock(text)));
        }
        detail(label(row), info);
      }, 'reel-card' + (index === 0 ? ' is-featured' : ''));
      const head = el('div', 'reel-card-head');
      add(head, el('span', 'reel-rank', '#' + String(index + 1).padStart(2, '0')),
        Number.isFinite(row.live) && row.live > 0 ? el('span', 'reel-live-badge', 'LIVE · ' + fmt(row.live)) : null);
      const creator = el('strong', 'reel-creator', label(row));
      creator.title = creator.textContent;
      const meta = el('div', 'reel-card-meta');
      add(meta, el('strong', 'reel-count', display(row, p.unit || ' 次')),
        Number.isFinite(row.people) && row.people > 0 ? el('small', '', fmt(row.people) + ' 人转发') : null);
      const bar = el('span', 'reel-bar');
      bar.setAttribute('aria-hidden', 'true');
      const fill = el('i');
      fill.style.width = Math.max(8, (Number(row.value) || 0) / peak * 100) + '%';
      add(bar, fill);
      const sampleText = index === 0 && Array.isArray(row.samples) && row.samples[0]
        ? el('p', 'reel-sample', '「' + row.samples[0] + '」') : null;
      add(card, head, creator, sampleText, meta, bar);
      return card;
    }, { wall, balanceLast: true, minSize: 2 });
  }

  function wallet(box, p, input, data, kind, source, context) {
    const items = rows(p);
    if (!items.length) return empty(box);
    const redPackets = Number.isFinite(p.redPackets) ? p.redPackets
      : items.reduce((sum, row) => sum + (Number(row.redPackets) || 0), 0);
    const transfers = Number.isFinite(p.transfers) ? p.transfers
      : items.reduce((sum, row) => sum + (Number(row.transfers) || 0), 0);
    const hero = el('div', 'wallet-hero');
    const pills = el('div', 'wallet-hero-pills');
    const makePill = (cls, glyph, caption, count) => {
      const card = el('div', 'wallet-pill ' + cls);
      const copy = el('div', 'wallet-pill-copy');
      add(copy, el('span', '', caption), el('strong', '', fmt(count) + ' 次'));
      add(card, icon(glyph), copy);
      return card;
    };
    add(pills,
      makePill('wallet-pill-red', 'confetti', '群红包', redPackets),
      makePill('wallet-pill-gold', 'handshake', '群转账', transfers));
    add(hero, pills, el('p', 'wallet-privacy-note', '仅统计次数，不采集金额'));
    add(box, hero);
    const peak = Math.max(1, ...items.map(r => Number(r.value) || 0));
    const listEl = el('ol', 'wallet-list');
    batch(box, items, 6, (row, index) => {
      const line = el('li', 'wallet-row' + (index === 0 ? ' is-leading' : ''));
      const pid = row.key ?? row.pid;
      const rp = Number(row.redPackets) || 0;
      const tf = Number(row.transfers) || 0;
      const head = el('div', 'wallet-row-head');
      add(head, el('span', 'wallet-rank', String(row.rank ?? index + 1).padStart(2, '0')),
        named(pid, label(row)), el('strong', 'wallet-total', fmt(row.value) + ' 次'));
      const sub = el('div', 'wallet-row-detail');
      const pill = el('span', 'wallet-sub-pill', `红包 ${fmt(rp)} · 转账 ${fmt(tf)}`);
      const track = el('div', 'wallet-bar-track');
      track.setAttribute('aria-hidden', 'true');
      const fill = el('div', 'wallet-bar-fill');
      fill.style.width = Math.max(10, (Number(row.value) || 0) / peak * 100) + '%';
      if (rp > 0) {
        const segR = el('span', 'wallet-seg-red');
        segR.style.flexGrow = String(rp);
        add(fill, segR);
      }
      if (tf > 0) {
        const segT = el('span', 'wallet-seg-transfer');
        segT.style.flexGrow = String(tf);
        add(fill, segT);
      }
      add(track, fill);
      add(sub, pill, track);
      add(line, head, sub);
      return line;
    }, { wall: listEl, minSize: 2 });
  }

  function gatherings(box, p, input, data, kind, source, context) {
    const solPayload = input.solitaire;
    const callPayload = input.call;
    const solRows = rows(solPayload);
    const callRows = rows(callPayload);
    if (!solRows.length && !callRows.length) return empty(box);
    function renderSolitaire(target) {
      const solTotal = Number.isFinite(solPayload?.solitaireTotal) ? solPayload.solitaireTotal
        : solRows.reduce((sum, row) => sum + (Number(row.value) || 0), 0);
      add(target, posterCounter('party', '全群接龙消息', fmt(solTotal) + ' 条',
        fmt(solPayload?.total ?? solRows.length) + ' 人参与'));
      const samples = (solPayload?.samples || []).filter(t => typeof t === 'string' && t.trim());
      if (samples.length) {
        const topics = el('div', 'gathering-topics');
        const chips = el('div', 'gathering-topic-chips');
        samples.slice(0, 4).forEach(topic => {
          const chip = button(topic, () => detail('群接龙主题', textBlock(topic)), 'gathering-topic-chip');
          chip.title = topic;
          add(chips, chip);
        });
        add(topics, el('span', 'gathering-topics-label', '代表接龙主题'), chips);
        add(target, topics);
      }
      const wall = el('ol', 'gathering-list');
      batch(target, solRows, 5, (row, index) => {
        const line = el('li', 'gathering-row' + (index === 0 ? ' is-leading' : ''));
        add(line, el('span', 'gathering-rank', String(row.rank ?? index + 1).padStart(2, '0')),
          named(row.key ?? row.pid, label(row)), el('strong', '', fmt(row.value) + ' 次'));
        return line;
      }, { wall, minSize: 2 });
    }
    function renderCall(target) {
      const voiceCount = Number.isFinite(callPayload?.voice) ? callPayload.voice
        : callRows.reduce((sum, row) => sum + (Number(row.voice) || 0), 0);
      const videoCount = Number.isFinite(callPayload?.video) ? callPayload.video
        : callRows.reduce((sum, row) => sum + (Number(row.video) || 0), 0);
      add(target, posterCounter('megaphone', '群语音与视频通话', fmt(voiceCount + videoCount) + ' 次',
        '语音 ' + fmt(voiceCount) + ' · 视频 ' + fmt(videoCount)));
      const wall = el('ol', 'gathering-list call-list');
      batch(target, callRows, 5, (row, index) => {
        const line = el('li', 'gathering-row call-row' + (index === 0 ? ' is-leading' : ''));
        add(line, el('span', 'gathering-rank', String(row.rank ?? index + 1).padStart(2, '0')),
          named(row.key ?? row.pid, label(row)),
          el('small', 'call-breakdown', `语音 ${fmt(row.voice || 0)} · 视频 ${fmt(row.video || 0)}`),
          el('strong', '', fmt(row.value) + ' 次'));
        return line;
      }, { wall, minSize: 2 });
    }
    tabs(box, [
      ['群接龙', solRows.length && renderSolitaire, ['play.solitaire::main', '群接龙']],
      ['音视频通话', callRows.length && renderCall, ['media.call::main', '音视频通话']]
    ], context?.personalResult);
  }

  const renderers = {
    stickers, cloud, 'long-memes': longMemes, repeat, names: nameCards,
    habits,
    inventory,
    actions, calendar, memes: excerpts, numeric,
    newcomers,
    map, surge,
    replies,
    lengths, voice, shared: boxPairs, links, shares, videofeed, faces, longreads, oldreplies, forward,
    wallet, gatherings,
    'details-language': summaries, 'details-social': summaries, 'details-media': summaries, ending
  };

  // Limit only the lists being browsed. Keep aggregate counts, calendars and axis scales intact.
  const limitedInputs = {
    cloud: ['dedup'], repeat: ['start', 'follow'], inventory: ['sent', 'density'],
    actions: ['sent', 'received'], habits: ['punct'], memes: ['personal'], newcomers: ['people'],
    replies: ['received', 'graph', 'mentions'], lengths: ['short', 'long'],
    voice: ['duration', 'count'], shares: ['miniApp', 'article'], gatherings: ['solitaire', 'call'],
    shared: ['inventory', 'sent'], links: ['cards', 'types'], faces: ['faces', 'emoji'], forward: ['people'], longreads: ['flood']
  };
  function limitList(payload, options, kind) {
    if (!payload) return payload;
    const next = { ...payload };
    for (const field of ['rows', 'words', 'pairs', 'edges', 'records', 'candidates']) {
      if (!Array.isArray(payload[field])) continue;
      let items = payload[field].filter(valid);
      if (kind === 'names') items = items.filter(row => row.names?.length >= (options.minimumNames ?? 3));
      const eligible = window.QQ_UTIL.qualifiedItems(items, options.minimumValue);
      // The long-message selection counts distinct authors, not individual messages.
      next[field] = window.QQ_UTIL.limitItems(eligible, kind === 'longreads' ? undefined : options.displayLimit);
    }
    return next;
  }

  function draw(box, instance, kind, data, context) {
    box.classList.add('pop-spread', 'electric-poster');
    const options = instance.options || {};
    const payload = options.displayLimit != null ? limitList(instance.payload, options, kind) || {} : instance.payload || {};
    const inputs = { ...instance.inputs };
    for (const key of limitedInputs[kind] || []) {
      let inputOptions = options;
      if (kind === 'memes' && key === 'personal') inputOptions = { ...options, minimumValue: options.minimumPersonalValue ?? 5 };
      if (kind === 'forward' && key === 'people') inputOptions = { ...options, minimumValue: options.minimumForwardValue ?? 5 };
      inputs[key] = limitList(inputs[key], inputOptions);
    }
    heading(box, instance.options.title || instance.name, kind);
    add(box, editorial(instance, kind));
    const body = el('div', 'full-story-body');
    renderers[kind](body, payload, inputs, data, kind, instance.source,
      { ...context, ...options, phrases: context?.phrases && window.QQ_UTIL.limitItems(context.phrases, options.displayLimit) });
    add(box, body);
  }

  window.EMOJI_STORIES = { has: kind => Object.hasOwn(renderers, kind), draw, icon, portrait, named, rows, display, heading, headerRail, limitList,
    label, asterisk, detail, behaviorLegend, empty, note, posterAvatar, commentary, editorial, textBlock, facts, button, tabs, batch, fitBatches, list, media, mediaSources, contextName, fmt, formatSeconds, reading, date, keepsakeButton, reportExpressions };
})();
