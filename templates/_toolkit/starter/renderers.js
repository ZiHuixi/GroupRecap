/* Minimal authoring example. Data is already composed; never recalculate facts. */
(function(){
  'use strict';
  var U=window.QQ_UTIL,E=U.el,A=U.add,manifest,snapshot;
  function moduleNode(instance){
    var spec=manifest.modules[instance.module],box=E('article','module');box.dataset.mod=instance.module;
    if(spec.renderer==='cover'){A(box,E('p','',snapshot.group.name),E('h1','',instance.options.title));return box;}
    A(box,E('h2','',instance.name || spec.name));
    var payloads=instance.payload?[instance.payload]:Object.values(instance.inputs || {});
    payloads.forEach(function(p){
      var rows=p.rows || p.checks || [];
      if(!rows.length)A(box,E('p','','当前范围无展示数据'));
      rows.forEach(function(row){var line=E('div','row');A(line,E('span','',row.name || row.label || row.key),E('span','',row.display || '—'));A(box,line);});
      if(p.note)A(box,E('p','',p.note));
    });return box;
  }
  function render(data,theme,layout){
    snapshot=data;manifest=theme;var deck=document.getElementById('deck');U.clear(deck);
    layout.scenes.forEach(function(scene){
      var page=E('section','sc');page.dataset.scene=scene.id;page.dataset.tier=scene.tier;page.dataset.m=scene.motion.css;page.dataset.gb=scene.groupBoundary;page.dataset.group=scene.group;
      var body=E('div',scene.background?'rows':'content');
      if(scene.background){body.dataset.bg=scene.background.module;body.style.setProperty('--slots',scene.modules.length);}
      scene.modules.forEach(function(instance,i){
        if(scene.background){var slot=E('div','slot');slot.dataset.slot=i;if(instance.module)A(slot,moduleNode(instance));A(body,slot);}
        else if(instance.module)A(body,moduleNode(instance));
      });A(page,body,E('footer','page-number',scene.no));A(deck,page);
    });
  }
  window.QQ_THEME={render:render,destroy:function(){U.clear(document.getElementById('deck'));}};
  if(window.__REPORT_BOOT_MANUAL__ && window.QQ_STAGE)window.QQ_STAGE.start();
})();
