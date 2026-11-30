/* Reader controls for the starter. Keep the published hooks when restyling. */
(function () {
  'use strict';
  const { el, add, clear } = window.QQ_UTIL;
  const PNG_WIDTH = 1080;
  const PAGE_SIZE = 12;

  function button(text, action) {
    const node = el('button', '', text);
    node.type = 'button';
    node.onclick = action;
    return node;
  }

  function modal(title, kind, opener) {
    const dialog = el('dialog', 'reader-dialog');
    dialog.dataset[kind] = 'dialog';
    dialog.setAttribute('aria-label', title);
    const header = el('header', 'reader-dialog-header');
    add(header, el('h2', '', title), button('关闭', () => dialog.close()));
    add(dialog, header);
    dialog.addEventListener('close', () => {
      dialog.remove();
      if (opener?.isConnected) opener.focus({ preventScroll: true });
    }, { once: true });
    document.body.append(dialog);
    return dialog;
  }

  function pickMember(data, { current, onPick, opener }) {
    const dialog = modal(current ? '换位群友' : '选择一位群友', 'memberPicker', opener);
    const form = el('form', 'reader-search');
    const search = el('input');
    const status = el('p', 'reader-status');
    const list = el('div', 'reader-members');
    const numberSearch = data.addressing === 'uin' && !data.privacy?.hide?.includes('uin');
    let limit = PAGE_SIZE;
    let matches = [];
    let busy = false;

    search.type = 'search';
    search.autocomplete = 'off';
    search.placeholder = numberSearch ? '搜索群友昵称或 QQ 号' : '搜索群友昵称';
    search.setAttribute('aria-label', search.placeholder);
    search.dataset.memberPicker = 'search';
    status.setAttribute('role', 'status');
    status.dataset.memberPicker = 'status';

    async function choose(member) {
      if (busy) return;
      busy = true;
      form.inert = list.inert = more.disabled = true;
      status.textContent = '正在读取个人报告…';
      try {
        await onPick(member.pid);
        if (dialog.open) dialog.close();
      } catch {
        status.textContent = '暂时无法读取个人报告，请重试。';
      } finally {
        busy = false;
        form.inert = list.inert = more.disabled = false;
      }
    }

    function draw() {
      clear(list);
      const query = search.value.trim().toLocaleLowerCase();
      matches = data.roster.filter(member => (member.name || '').toLocaleLowerCase().includes(query)
        || (numberSearch && (member.address === query || member.pid === query)));
      matches.slice(0, limit).forEach(member => {
        const row = button('', () => choose(member));
        row.dataset.memberPicker = 'option';
        row.dataset.pid = member.pid;
        const portrait = el('span', 'reader-portrait', Array.from(member.name || '群友')[0]);
        portrait.setAttribute('aria-hidden', 'true');
        const url = window.QQ_STAGE.avatarUrl(member.pid);
        if (url) {
          const image = el('img');
          image.alt = '';
          image.referrerPolicy = 'no-referrer';
          image.onerror = () => image.remove();
          image.src = url;
          add(portrait, image);
        }
        add(row, portrait, el('span', 'reader-member-name', member.name || '群友'),
          el('span', 'reader-member-action', member.pid === current ? '当前查看' : '查看'));
        add(list, row);
      });
      status.textContent = matches.length ? '共 ' + matches.length + ' 位群友' : '没有找到符合条件的群友。';
      more.hidden = matches.length <= limit;
    }

    const more = button('显示更多', () => { limit += PAGE_SIZE; draw(); });
    search.addEventListener('input', () => { limit = PAGE_SIZE; draw(); });
    search.addEventListener('keydown', event => {
      if (event.key === 'Escape' && !event.isComposing) {
        event.preventDefault();
        dialog.close();
      }
    });
    form.addEventListener('submit', event => {
      event.preventDefault();
      if (search.value.trim() && matches.length === 1) choose(matches[0]);
    });
    add(form, search);
    add(dialog, form, status, list, more);
    draw();
    dialog.showModal();
    search.focus();
  }

  function posterCanvas(height) {
    const canvas = document.createElement('canvas');
    canvas.width = PNG_WIDTH;
    canvas.height = height;
    return canvas;
  }

  async function showPoster(title, filename, draw, opener) {
    const dialog = modal(title, 'poster', opener);
    const preview = el('img', 'reader-poster-preview');
    preview.dataset.poster = 'preview';
    preview.alt = title;
    preview.hidden = true;
    const save = el('a', 'reader-poster-save', '保存 PNG 海报');
    save.dataset.poster = 'save';
    save.hidden = true;
    const status = el('p', 'reader-status', '正在生成海报…');
    status.setAttribute('role', 'status');
    add(dialog, status, preview, save);
    let url;
    dialog.addEventListener('close', () => { if (url) URL.revokeObjectURL(url); }, { once: true });
    dialog.showModal();

    try {
      const canvas = await draw();
      const blob = await new Promise(resolve => canvas.toBlob(resolve, 'image/png'));
      if (!dialog.open) return;
      if (!blob) throw new Error('PNG 生成失败');
      url = URL.createObjectURL(blob);
      preview.src = url;
      await preview.decode();
      if (!dialog.open) return;
      save.href = url;
      save.download = filename + '.png';
      preview.hidden = save.hidden = false;
      status.textContent = canvas.width + ' × ' + canvas.height + ' · 可长按图片保存';
    } catch {
      if (dialog.open) status.textContent = '海报生成失败，请关闭后重试。';
    }
  }

  window.STARTER_READER = { button, pickMember, posterCanvas, showPoster };
})();
