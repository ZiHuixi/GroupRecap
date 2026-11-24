/* Minimal authoring example. Data is already composed; never recalculate facts. */
(function(){
  'use strict';
  var U=window.QQ_UTIL,E=U.el,A=U.add,manifest,snapshot,memberId,groupLayout;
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
  function render(data,theme,layout){
    snapshot=data;manifest=theme;memberId=layout.member||(data.roster[0]||{}).pid;
    if(layout.scope!=='person')groupLayout=layout;
    var old=document.getElementById('report-context');if(old)old.remove();
    if(data.reader&&data.personalLayout){
      var controls=E('div','report-context');controls.id='report-context';
      var select=E('select');select.setAttribute('aria-label','预览成员');
      data.roster.forEach(function(m){var option=E('option','',m.name);option.value=m.pid;option.selected=m.pid===memberId;A(select,option);});
      var open=E('button','',layout.scope==='person'?'返回群聊':'阅读个人报告');open.type='button';if(layout.scope==='person'&&!groupLayout)open.disabled=true;
      open.onclick=function(){window.__REPORT_LAYOUT__=layout.scope==='person'?groupLayout:Object.assign({},data.personalLayout,{member:select.value});window.QQ_STAGE.start();};
      select.onchange=function(){if(layout.scope==='person'){window.__REPORT_LAYOUT__=Object.assign({},layout,{member:select.value});window.QQ_STAGE.start();}};
      A(controls,select,open);document.body.prepend(controls);
    }
    var deck=document.getElementById('deck');U.clear(deck);
    layout.scenes.forEach(function(scene,index,scenes){
      var page=E('section','sc');page.dataset.scene=scene.id;page.dataset.tier=scene.tier;page.dataset.m=scene.motion.css;page.dataset.gb=scene.groupBoundary;page.dataset.group=scene.group;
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
  window.QQ_THEME={render:render,destroy:function(){U.clear(document.getElementById('deck'));}};
  if(window.__REPORT_BOOT_MANUAL__ && window.QQ_STAGE)window.QQ_STAGE.start();
})();
