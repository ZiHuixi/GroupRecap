/* Minimal authoring example. Data is already composed; never recalculate facts. */
(function(){
  'use strict';
  var U=window.QQ_UTIL,E=U.el,A=U.add,manifest,snapshot,memberId,groupLayout,returnScene=0;
  const reader = window.STARTER_READER;
  function moduleNode(instance){
    var spec=manifest.modules[instance.module],box=E('article','module');box.dataset.mod=instance.module;
    if(spec.renderer==='cover'){A(box,E('p','',snapshot.group.name),E('h1','',instance.options.title));return box;}
    A(box,E('h2','',instance.options.title || instance.name || spec.name));
    var copy=instance.copy,texts=copy&&(copy.texts[spec.scope==='person'?memberId:'']||{});
    if(texts)Object.keys(copy.slots).forEach(function(key){if(copy.slots[key].position==='after-heading'&&texts[key])A(box,E('p','ai-copy',texts[key]));});
    var payloads=instance.payload?[instance.payload]:Object.values(instance.inputs || {});
    payloads.forEach(function(p){
      var rows=p.rows || p.checks || [];
      if(p.personalSource){var projection=snapshot.reader.outputs[p.personalSource],row=projection&&projection.rows[memberId];
        if(row){rows=[row];if(row.rank!=null)A(box,E('p','','全群第 '+row.rank+' 名 / '+row.of+' 人'));}
        else A(box,E('p','',projection?projection.status:'not_computed'));
      }
      if(!rows.length)A(box,E('p','','当前范围无展示数据'));
      rows.forEach(function(row){var line=E('div','row');A(line,E('span','',row.name || row.label || row.key),E('span','',row.display || row.state || '—'));A(box,line);});
      if(p.note)A(box,E('p','',p.note));
    });
    if(texts)Object.keys(copy.slots).forEach(function(key){if(copy.slots[key].position==='after-content'&&texts[key])A(box,E('p','ai-copy',texts[key]));});
    return box;
  }
  function openPoster(data, theme, person, opener) {
    const name = (person ? person.name : data.group.name) || '群聊';
    const title = person ? '个人纪念卡' : '群聊纪念卡';
    const filename = (name + ' - ' + title).replace(/[<>:"/\\|?*]/g, '_');
    reader.showPoster(title, filename, () => {
      const canvas = reader.posterCanvas(1620);
      const ctx = canvas.getContext('2d');
      const accent = theme.theme?.accent || '#2563eb';
      function text(value, y, size, color, weight = 500) {
        ctx.font = weight + ' ' + size + 'px system-ui, sans-serif';
        ctx.fillStyle = color;
        ctx.fillText(value, 84, y, 912);
      }
      ctx.fillStyle = '#edf0f4';
      ctx.fillRect(0, 0, canvas.width, canvas.height);
      ctx.fillStyle = accent;
      ctx.fillRect(0, 0, canvas.width, 28);
      ctx.fillStyle = '#fff';
      ctx.fillRect(52, 320, 976, 940);
      text(title, 180, 46, accent, 700);
      text(name, 555, 76, '#172033', 700);
      const count = person ? person.messages : data.group.analyzedMessages;
      if (Number.isFinite(count)) {
        text(U.num(count), 880, 140, accent, 700);
        text('条消息', 980, 44, '#172033');
      }
      text((data.group.selectedRange || data.group.range || []).join(' — '), 1165, 36, '#45526a');
      const credit = data.attribution;
      if (credit) {
        text([credit.project.name, credit.template, credit.author?.name].filter(Boolean).join(' · '), 1400, 33, '#172033');
        text(credit.project.url.replace(/^https?:\/\//, ''), 1465, 27, '#45526a');
      }
      return canvas;
    }, opener);
  }

  function render(data,theme,layout){
    snapshot=data;manifest=theme;memberId=layout.member||(data.roster[0]||{}).pid;
    const personal = layout.scope === 'person';
    if (!personal) groupLayout = layout;
    const member = personal ? data.roster.find(person => person.pid === memberId) : null;
    const deck = document.getElementById('deck');
    document.body.style.setProperty('--reader-accent', theme.theme?.accent || '#2563eb');
    if (member) deck.dataset.readerMember = member.pid;
    else delete deck.dataset.readerMember;
    var old=document.getElementById('report-context');if(old)old.remove();
    const controls = E('nav', 'report-context');
    controls.id = 'report-context';
    controls.setAttribute('aria-label', '报告操作');
    const stage = window.QQ_STAGE;
    if (data.personalLayout?.scenes.length && data.roster.length && layout.viewport !== 'flat') {
      const open = reader.button(personal ? '换位群友' : '阅读个人报告', event => {
        reader.pickMember(data, { current: member?.pid, opener: event.currentTarget, onPick: pid => {
          if (!personal) returnScene = stage.current();
          window.__REPORT_LAYOUT__ = { ...data.personalLayout, member: pid, scenes: stage.personalScenes(pid) };
          stage.start();
          stage.goTo(0, { instant: true });
        } });
      });
      open.dataset.memberPicker = 'open';
      if (personal && groupLayout) {
        const back = reader.button('返回群聊', () => {
          window.__REPORT_LAYOUT__ = groupLayout;
          stage.start();
          stage.goTo(returnScene, { instant: true });
          document.querySelector('[data-member-picker="open"]')?.focus({ preventScroll: true });
        });
        back.dataset.memberPicker = 'return';
        A(controls, back);
      }
      A(controls, open);
    }
    const scope = personal ? 'person' : 'group';
    if (layout.viewport !== 'flat' && theme.posterScopes?.includes(scope) && (!personal || member && data.personalLayout)) {
      const poster = reader.button(personal ? '预览个人海报' : '预览群聊海报',
        event => openPoster(data, theme, member, event.currentTarget));
      poster.dataset.poster = 'open';
      A(controls, poster);
    }
    U.clear(deck);
    layout.scenes.forEach(function(scene,index,scenes){
      var page=E('section','sc');page.dataset.scene=scene.id;page.dataset.tier=scene.tier;page.dataset.m=scene.motion.css;page.dataset.gb=scene.groupBoundary;page.dataset.group=scene.group;
      if (index===0 && controls.childElementCount) A(page,controls);
      var body=E('div',scene.background?'rows':'content');
      if(scene.background){body.dataset.bg=scene.background.module;body.style.setProperty('--slots',scene.modules.length);}
      scene.modules.forEach(function(instance,i){
        if(scene.background){var slot=E('div','slot');slot.dataset.slot=i;if(instance.module)A(slot,moduleNode(instance));A(body,slot);}
        else if(instance.module)A(body,moduleNode(instance));
      });
      var footer=E('footer','page-number');
      if(index===scenes.length-1)A(footer,U.reportCredit(data.attribution));
      A(footer,E('span','',scene.no));A(page,body,footer);A(deck,page);
    });
  }
  window.QQ_THEME={render:render,destroy:function(){
    document.querySelectorAll('.reader-dialog[open]').forEach(dialog => dialog.close());
    document.getElementById('report-context')?.remove();
    U.clear(document.getElementById('deck'));
  }};
  if(window.__REPORT_BOOT_MANUAL__ && window.QQ_STAGE)window.QQ_STAGE.start();
})();
