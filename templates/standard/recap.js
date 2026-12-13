/* Curated group Recap. All values and classifications come from declared views. */
(function () {
  'use strict';
  var U = window.QQ_UTIL, E = U.el, A = U.add, data, stage, people = new Map();
  var states = new Map(), dialogs = [], cleanup = [], animated = new WeakSet();
  function personalEnabled(){return !((data.privacy||{}).hide||[]).includes('personal_entry');}
  function text(v) { return U.s(v); }
  function fmt(v) { return typeof v === 'number' ? v.toLocaleString('zh-CN', {maximumFractionDigits:1}) : text(v); }
  function formatDuration(sec) {
    var s = Math.max(0, Math.round(Number(sec) || 0));
    if (s < 60) return s + '"';
    var h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), rem = s % 60;
    if (h > 0) return h + 'h ' + String(m).padStart(2, '0') + "'" + String(rem).padStart(2, '0') + '"';
    return m + "'" + String(rem).padStart(2, '0') + '"';
  }
  function factsOf(p) { return (p && p.facts) || {}; }
  function groupAvatar(group) {
    if (!group || !group.avatarUrl) return null;
    var wrap = E('span', 'rc-group-avatar'), img = E('img');
    img.src = group.avatarUrl; img.alt = ''; img.loading = 'lazy'; img.referrerPolicy = 'no-referrer';
    img.onerror = function () { wrap.remove(); };
    A(wrap, img);
    return wrap;
  }
  function faceAssetUrl(collection, row) {
    if (!collection || !window.REPORT_SHARED_ASSETS) return '';
    var raw = row.faceId || String(row.label || row.word || row.key || '').replace(/^\/|^\[|\]$/g, '');
    return raw ? (window.REPORT_SHARED_ASSETS.image(collection, raw) || '') : '';
  }
  function count(value,min,max){return Number.isFinite(value)?Math.max(min,Math.min(max,Math.trunc(value))):max;}
  function pct(v) { return fmt(v * 100) + '%'; }
  function valid(r) { return r && (!r.state || r.state === 'ok'); }
  function rows(p) { return p ? (p.rows || p.pairs || p.words || p.bins || p.records || p.cells || p.points || p.checks || []).filter(valid) : []; }
  function withRows(payload,list){return Object.assign({},payload,{rows:list});}
  function batched(parent,list,size,options,paint){
    var items=U.limitItems(U.qualifiedItems(list,options.minimumValue),options.displayLimit),total=Math.ceil(items.length/size);
    if(total<=1){paint(parent,items,0,items);return;}
    var index=0,wall=E('div','rc-batch-content'),controls=E('div','rc-tools rc-batch-tools'),status=E('span','rc-note');
    status.setAttribute('aria-live','polite');
    function draw(){U.clear(wall);paint(wall,items.slice(index*size,(index+1)*size),index,items);status.textContent=(index+1)+' / '+total;wall.querySelectorAll('.rc-rank-value,.rc-pair-value,.rc-share-count,.rc-reel-count').forEach(styleValue);}
    A(controls,status,button('换一批',function(){index=(index+1)%total;draw();reveal(wall);}));
    A(parent,wall,controls);draw();
  }
  function rowBatches(parent,p,size,options,paint,items){
    batched(parent,items||rows(p),size,options,function(target,group,index,all){paint(target,withRows(p,group),index,all);});
  }
  function value(r) { return r ? text(r.display || (r.value === undefined ? '—' : fmt(r.value))).split(' · ')[0] : '—'; }
  function member(pid) { return people.get(pid) || {pid:pid, name:pid || '群友'}; }
  function name(r) { return text(r.name || r.label || r.word || r.text || (people.has(r.key) ? member(r.key).name : r.key) || '—'); }
  function note(parent, str) { if (str) A(parent, E('p', 'rc-note', str)); }
  function button(label, fn, cls) { var b=E('button',cls || 'rc-button',label); b.type='button'; b.onclick=fn; return b; }
  function empty(parent, label) { note(parent, label || '这段记录里，没有足够的可展示内容。'); }
  function date(ts) { return typeof ts==='number' && ts ? new Intl.DateTimeFormat('zh-CN',{timeZone:'Asia/Shanghai',year:'numeric',month:'2-digit',day:'2-digit'}).format(ts) : text(ts); }
  function avatar(pid, label) {
    var n = E('span', 'rc-avatar', (label || member(pid).name || '群').slice(0,1));
    n.dataset.recapKey='person:'+pid;
    n.title=label || member(pid).name;
    var url=stage.avatarUrl(pid);
    if(url) { var img=E('img');img.src=url;img.alt='';img.loading='lazy';img.referrerPolicy='no-referrer';img.onerror=function(){img.remove();};A(n,img); }
    return n;
  }
  function portrait(parent, pid, label) { var item=E('div','rc-person');A(item,avatar(pid,label),E('span','rc-name',label || member(pid).name));A(parent,item);return item; }
  function dialog(title) {
    var d=E('dialog','rc-dialog'),head=E('div','rc-dialog-head');
    A(head,E('h2','',title),button('关闭',function(){d.close();},'rc-button'));A(d,head);document.body.appendChild(d);dialogs.push(d);
    d.addEventListener('click',function(e){if(e.target===d)d.close();});return d;
  }
  function image(parent,row,caption) {
    var url=row.imageUrl || (((data.media || {}).images || {})[row.md5 || row.key]), frame=E('button','rc-image');frame.type='button';frame.setAttribute('aria-label','放大'+(caption || '图片'));
    frame.dataset.recapKey='image:'+(row.md5 || row.key);
    if(url) { var img=E('img');img.src=url;img.alt=caption || '记录中的表情包';img.loading='lazy';img.referrerPolicy='no-referrer';img.onerror=function(){img.remove();frame.classList.add('rc-image-missing');A(frame,E('span','','图片暂不可用'));};A(frame,img);frame.onclick=function(){var d=dialog(caption || '图片');var large=E('img','rc-lightbox');large.src=url;large.alt=caption || '图片';large.referrerPolicy='no-referrer';A(d,large);d.showModal();}; }
    else {frame.classList.add('rc-image-missing');A(frame,E('span','','图片未提供'));frame.onclick=function(){frame.classList.toggle('rc-image-info');};}
    A(parent,frame);return frame;
  }
  function ranking(parent,p,limit,compact) {
    var list=rows(p).filter(function(r){return people.has(r.key);}), root=E('div','rc-ranking'+(compact?' rc-compact':''));
    if(!list.length){empty(parent);return;}
    var max=Math.max.apply(null,list.map(function(r){return Math.abs(Number(r.value)||0);}).concat([1]));
    list.slice(0,limit || 6).forEach(function(r){var line=E('div','rc-rank-row'),head=E('div','rc-rank-head');A(head,E('span','rc-rank-no',r.rank===undefined?'':String(r.rank).padStart(2,'0')),avatar(r.key,r.name,compact?false:undefined),E('span','rc-name',name(r)),E('strong','rc-rank-value',value(r)));A(line,head);
      if(!compact){var track=E('div','rc-track'),fill=E('span');fill.style.width=Math.abs(Number(r.value)||0)/max*100+'%';A(track,fill);A(line,track);}A(root,line);});A(parent,root);
    if(list.length>(limit || 6) && !compact) A(parent,button('查看更多 · '+list.length+' 人',function(){var d=dialog('完整名单');ranking(d,p,list.length,true);d.showModal();},'rc-text-button'));
  }
  function findSelf(){window.STANDARD_PERSONAL.findSelf();}
  function voices(parent,p,limit,all){
    var list=rows(p).filter(function(r){return people.has(r.key);}).slice(0,limit);
    if(list.length<3){ranking(parent,withRows(p,list),limit,true);if(list.length)voiceDetails(parent,p,all);return;}
    var podium=E('div','rc-voice-podium'),places=[1,0,2],max=Math.max.apply(null,list.map(function(r){return r.value;}));
    podium.setAttribute('aria-label','发言量前三名');
    places.forEach(function(index){var r=list[index],lane=E('article','rc-voice-lane rc-voice-place-'+(index+1)),person=E('div','rc-voice-person'),pedestal=E('div','rc-voice-pedestal');lane.dataset.rank=r.rank || index+1;pedestal.style.setProperty('--voice-rise',(40+r.value/max*30)+'cqw');
      A(person,avatar(r.key,r.name),E('span','rc-name',name(r)));var number=E('strong','rc-voice-number',fmt(r.value));number.dataset.target=r.value;A(pedestal,E('span','rc-voice-place',String(r.rank || index+1).padStart(2,'0')),number,E('span','rc-voice-unit','条消息'));A(lane,person,pedestal);A(podium,lane);
    });
    A(parent,podium);var rest=E('div','rc-voice-rest');rest.setAttribute('aria-label','其他展示名次');list.slice(3).forEach(function(r,i){var it=E('article','rc-voice-runner');it.dataset.rank=r.rank || i+4;A(it,E('span','rc-voice-runner-rank',String(r.rank || i+4).padStart(2,'0')),avatar(r.key,r.name),E('span','rc-name',name(r)));var number=E('strong','rc-voice-number',fmt(r.value));number.dataset.target=r.value;A(it,number,E('span','rc-voice-unit','条消息'));A(rest,it);});if(rest.children.length)A(parent,rest);
    var self=E('section','rc-voice-self');self.hidden=!personalEnabled();self.setAttribute('aria-label','我的发言位置');
    if(personalEnabled()&&window.STANDARD_PERSONAL)window.STANDARD_PERSONAL.attach(self,'msg.count::main',{label:'我的位置',showName:true,prompt:'找到我，看看我的位置',find:findSelf});
    A(self,button('换个人',findSelf,'rc-self-change'));A(parent,self);
    voiceDetails(parent,p,all);
  }
  function voiceDetails(parent,p,all){
    var controls=E('div','rc-voice-controls');A(controls,button(U.iconText('查看发言榜','up-right'),function(){var d=dialog('发言榜');ranking(d,withRows(p,all),all.length,true);d.showModal();},'rc-text-button'));A(parent,controls);
  }
  function facts(parent,p,limit) {
    var list=rows(p);if(!list.length && p && p.value!==undefined)list=[p];
    var grid=E('div','rc-facts');list.slice(0,limit || 4).forEach(function(r){var item=E('div','rc-fact');A(item,E('span','',name(r)),E('strong','',value(r)));A(grid,item);});A(parent,grid);
  }
  function pairs(parent,p,limit,compact) {
    var list=rows(p),grid=E('div','rc-pairs'+(compact?' rc-compact':''));
    if(!list.length){empty(parent);return;}
    list.slice(0,limit || 4).forEach(function(r){var row=E('div','rc-pair'),a=r.a || r.from,b=r.b || r.to;
      var duo=E('div','rc-duo');portrait(duo,a,r.a_name || r.fromName);A(duo,A(E('span','rc-arrow'),U.icon('left-right')));portrait(duo,b,r.b_name || r.toName);A(row,duo,E('strong','rc-pair-value',value(r)));
      if(r.forward!==undefined && r.backward!==undefined)note(row,fmt(r.forward)+' / '+fmt(r.backward)+' 次');A(grid,row);});A(parent,grid);
  }
  function tabs(parent, choices, onChange, initial) {
    var root=E('div','rc-tabs'),current=initial || 0;
    choices.forEach(function(label,i){var b=button(label,function(){current=i;paint();onChange(i);});b.setAttribute('aria-pressed',String(i===current));A(root,b);});
    function paint(){Array.from(root.children).forEach(function(b,i){b.setAttribute('aria-pressed',String(i===current));});}A(parent,root);return root;
  }
  function switchContent(parent, choices, render) { var content=E('div','rc-switch-body');tabs(parent,choices,function(i){U.clear(content);render(i,content);if(!parent.closest('.rc-dense-module'))content.querySelectorAll('.rc-rank-value,.rc-pair-value,.rc-share-count,.rc-reel-count,.rc-gathering-hero strong').forEach(styleValue);reveal(content);});A(parent,content);render(0,content); }
  function switchDataGroups(parent, options, groups, render) {
    var visible=groups.map(function(group,index){return {key:group[0],label:group[1],payload:group[2],index:index};})
      .filter(function(group){return options[group.key]!==false && group.payload;});
    if(!visible.length){empty(parent,'本屏没有开启可展示的数据组。');return;}
    switchContent(parent,visible.map(function(group){return group.label;}),function(i,pane){
      var group=visible[i];render(pane,group.payload,group.index);
    });
  }
  function lineChart(parent,p,label,options) {
    var list=rows(p);if(!list.length)return;
    var ns='http://www.w3.org/2000/svg',svg=document.createElementNS(ns,'svg');svg.setAttribute('viewBox','0 0 640 180');svg.setAttribute('preserveAspectRatio','none');svg.setAttribute('role','img');svg.setAttribute('aria-label',label || '随时间的变化');svg.classList.add('rc-line-chart');
    var max=Math.max.apply(null,list.map(function(r){return Number(r.value)||0;}).concat([1])),segments=[],open=false;
    list.forEach(function(r,i){if(typeof r.value!=='number'){open=false;return;}segments.push((open?'L':'M')+(i/Math.max(list.length-1,1)*640).toFixed(1)+','+(160-r.value/max*140).toFixed(1));open=true;});
    var path=document.createElementNS(ns,'path');path.setAttribute('d',segments.join(' '));path.setAttribute('fill','none');path.setAttribute('stroke','currentColor');path.setAttribute('stroke-width','2');path.setAttribute('vector-effect','non-scaling-stroke');A(svg,path);
    if(list.length===1){var dot=document.createElementNS(ns,'circle');dot.setAttribute('cx','0');dot.setAttribute('cy',String(160-list[0].value/max*140));dot.setAttribute('r','4');A(svg,dot);}A(parent,svg);
    var axis=E('div','rc-axis-labels');A(axis,E('span','',text(list[0].x || list[0].label || list[0].key)),E('span','',text(list[list.length-1].x || list[list.length-1].label || list[list.length-1].key)));A(parent,axis);
    var read=E('p','rc-chart-readout');read.setAttribute('aria-live','polite');A(parent,read);
    if(options && options.scrub){
      var marker=document.createElementNS(ns,'circle');marker.classList.add('rc-date-marker');marker.setAttribute('r','4');A(svg,marker);
      var slider=E('input','rc-date-scrub');slider.type='range';slider.min='0';slider.max=String(list.length-1);slider.step='1';slider.setAttribute('aria-label','拖动查看日期');
      function choose(i){i=Math.max(0,Math.min(list.length-1,i));var r=list[i];slider.value=String(i);slider.setAttribute('aria-valuetext',text(r.x || r.key)+' · '+value(r));read.textContent=text(r.x || r.key)+' · '+value(r);marker.setAttribute('cx',String(i/Math.max(list.length-1,1)*640));marker.setAttribute('cy',String(160-r.value/max*140));if(options.onChoose)options.onChoose(r);}
      slider.oninput=function(){choose(Number(slider.value));};
      function point(e){var bounds=svg.getBoundingClientRect();choose(Math.round((e.clientX-bounds.left)/bounds.width*(list.length-1)));}
      svg.onpointerdown=function(e){if(e.button!==0)return;svg.setPointerCapture(e.pointerId);point(e);};svg.onpointermove=function(e){if(svg.hasPointerCapture(e.pointerId))point(e);};svg.onpointerup=function(e){if(svg.hasPointerCapture(e.pointerId))svg.releasePointerCapture(e.pointerId);};
      A(parent,slider);choose(list.indexOf(list.reduce(function(a,b){return b.value>a.value?b:a;},list[0])));
    } else {var select=E('select','rc-select');select.setAttribute('aria-label','查看具体日期数据');list.forEach(function(r,i){var o=E('option','',text(r.x || r.label || r.key));o.value=String(i);A(select,o);});select.onchange=function(){var r=list[Number(select.value)];read.textContent=text(r.x || r.label || r.key)+' · '+value(r);};select.onchange();A(parent,select);}
  }
  function faceWall(parent,p,limit,collection) { var wall=E('div','rc-face-wall '+(collection?'rc-face-wall-qq':'rc-face-wall-emoji'));rows(p).slice(0,limit || 5).forEach(function(r){var block=E('div','rc-face-item'),label=text(r.glyph || r.label || r.word || r.key),glyph=E('strong','rc-glyph',label),url=collection&&window.REPORT_SHARED_ASSETS.image(collection,r.faceId || label);if(url){glyph.textContent='';var img=E('img','rc-qq-face');img.src=url;img.alt=label;A(glyph,img);}A(block,glyph,E('span','',value(r)));A(wall,block);});A(parent,wall); }
  function quotes(parent,p,limit,numeric) {
    rows(p).slice(0,limit || 4).forEach(function(r){var item=E('article','rc-quote'+(numeric?' rc-number-quote':'')),str=r.text || r.label || r.word || r.key;
      var quotation=E('blockquote','',text(str));
      if(numeric)quotation.style.setProperty('--rc-number-length',Math.max(1,Array.from(text(str)).length));
      else if(text(str).length>10)quotation.classList.add('rc-quote-long');
      quotation.dataset.recapKey='word:'+text(str);quotation.dataset.fullText=text(str);A(item,quotation,E('div','rc-quote-meta',value(r)+(typeof r.senders==='number'?' · '+fmt(r.senders)+' 人用过':'')));
      if(text(str).length>24)A(item,button('展开原话',function(){var d=dialog('原话');A(d,E('blockquote','',text(str)));d.showModal();},'rc-text-button'));
      if(numeric && r.samples && r.samples.length)A(item,button('查看例句',function(){var d=dialog(text(str)+' · 例句');r.samples.forEach(function(sample){A(d,E('blockquote','',sample));});d.showModal();},'rc-text-button'));A(parent,item);});
  }
  function expressionBatches(parent,p,opt){
    var items=U.limitItems(U.qualifiedItems(rows(p),opt.minimumValue),opt.displayLimit);
    if(!items.length){empty(parent);return;}
    var parts=U.phraseHighlights(items);
    items=parts.highlights.concat(parts.variants);
    var wall=E('div','rc-expression-wall'),tools=E('div','rc-tools rc-batch-tools'),status=E('span','rc-note');
    var flat=stage.layout.viewport==='flat',size=flat?items.length:1,index=0;
    status.setAttribute('aria-live','polite');
    var next=button('换一批',function(){index=(index+1)%Math.ceil(items.length/size);paint();reveal(wall);});
    A(tools,status,next);A(parent,wall,tools);paint();
    if(flat)return;
    function paint(){
      var total=Math.ceil(items.length/size);
      U.clear(wall);quotes(wall,withRows(p,items.slice(index*size,(index+1)*size)),size);
      tools.classList.toggle('rc-batch-unneeded',total<=1);status.textContent=(index+1)+' / '+total;
    }
    var resize=new ResizeObserver(function(){
      if(!wall.clientHeight){if(!wall.isConnected)resize.disconnect();return;}
      var gap=parseFloat(getComputedStyle(wall).rowGap)||0;
      var row=parseFloat(getComputedStyle(wall.firstElementChild).minHeight);
      var fit=Math.max(1,Math.min(items.length,Math.floor((wall.clientHeight+gap)/(row+gap))));
      if(fit!==size){index=Math.floor(index*size/fit);size=fit;paint();}
    });
    resize.observe(wall);
    cleanup.push(function(){resize.disconnect();});
  }
  function multiCards(parent,p,kind,opt) {
    var list=U.limitItems(rows(p).filter(function(r){return kind==='names' ? r.names && r.names.length>=(opt.minimumNames??3) : r.words && r.words.length;}),opt.displayLimit),index=0,hidden=kind==='habits';
    if(!list.length){empty(parent,'这段记录里，暂时没有足够的'+(kind==='names'?'名字':'代表词')+'。');return;}
    var controls=E('div','rc-tools'),wall=E('div','rc-language-grid');
    function fitWords(words){
      var available=words.clientHeight;
      if(!words.isConnected)return;
      // Keep rows measurable even when a shorter card cannot show all of them.
      Array.from(words.children).forEach(function(token){
        token.classList.toggle('rc-word-clipped',token.offsetTop+token.offsetHeight>available);
      });
    }
    var resize=new ResizeObserver(function(entries){
      entries.forEach(function(entry){fitWords(entry.target);});
    });
    cleanup.push(function(){resize.disconnect();});
    function paint(){
      resize.disconnect();
      U.clear(wall);
      list.slice(index,index+6).forEach(function(r){
        var item=E('article','rc-language-item'),who=E('div','rc-language-who');
        A(who,hidden?E('span','rc-avatar rc-concealed-avatar','?'):avatar(r.key,r.name),E('span','rc-name',hidden?'身份已遮住':name(r)));
        var words=E('div','rc-language-words');
        (kind==='names'?r.names.slice(0,6):r.words.slice(0,2)).forEach(function(w){
          var token=E('span','',text(w));
          token.dataset.recapKey='word:'+text(w);
          token.title=text(w);
          if(kind!=='names'){
            var detail=(r.wordDetails||[]).find(function(v){return v.word===w;});
            if(detail)A(token,E('small','',fmt(detail.count)+' 次'));
          }
          A(words,token);
        });
        var full=button(kind==='names'?U.iconText('全部 '+r.names.length+' 个名字','up-right'):'查看名片',function(){
          var d=dialog(hidden?'这些代表词':name(r));
          (kind==='names'?r.names:r.words).forEach(function(w){A(d,E('blockquote','',text(w)));});
          d.showModal();
        },'rc-card-detail');
        A(item,who,words,full);
        A(wall,item);
        resize.observe(words);
      });
    }
    var countLabel=E('span','rc-note');countLabel.setAttribute('aria-live','polite');
    function showBatch(){countLabel.textContent=(index/6+1)+' / '+Math.ceil(list.length/6);if(toggle)toggle.textContent=hidden?'揭晓名字':'遮住名字';paint();}
    var toggle=kind==='habits'?button('揭晓名字',function(){hidden=!hidden;showBatch();}):null;
    if(toggle)A(controls,toggle);
    if(list.length>6){
      var next=button('换一批',function(){index=index+6>=list.length?0:index+6;hidden=kind==='habits';showBatch();reveal(wall);});
      if(toggle)A(controls,A(E('div','rc-card-paging'),countLabel,next));else A(controls,countLabel,next);
    }
    A(parent,controls.children.length?controls:null,wall);showBatch();
  }
  function hourChart(parent,p) {
    var list=rows(p),max=Math.max.apply(null,list.map(function(r){return r.value;}).concat([1])),chart=E('div','rc-hours'),read=E('p','rc-chart-readout');read.setAttribute('aria-live','polite');
    list.forEach(function(r,i){var b=button('',function(){read.textContent=(r.label || String(r.x || r.key)+' 时')+' · '+value(r);},'rc-hour');b.setAttribute('aria-label',i+' 时，'+value(r));var bar=E('span');bar.style.height=(r.value/max*90+2)+'%';A(b,bar,E('small','',i%4===0?String(i):''));A(chart,b);});A(parent,chart,read);read.textContent='点选时段查看消息量';
  }
  function graph(parent,p,opt) {
    if(!p || !p.nodes || !p.nodes.length){empty(parent);return;}
    var search=E('select','rc-select'),nodes=new Set(p.nodes.map(function(r){return r.id||r.key;}));search.setAttribute('aria-label','选择成员查看局部互动图');p.nodes.forEach(function(r){var o=E('option','',r.name || r.label);o.value=r.id || r.key;A(search,o);});if(nodes.has(p.focus))search.value=p.focus;var plot=E('div','rc-network-plot'),host=E('div','rc-network'),read=E('p','rc-note');A(plot,host);A(parent,search,plot,read);
    function subset(id){return U.limitItems(U.qualifiedItems(p.edges||[],opt.minimumValue).filter(function(e){return nodes.has(e.source)&&nodes.has(e.target)&&(e.source===id||e.target===id);}).sort(function(a,b){return b.value-a.value;}),opt.displayLimit);}
    function draw(){U.clear(host);var id=search.value,edges=subset(id).slice(0,12),ids=Array.from(new Set([id].concat(edges.map(function(e){return e.source===id?e.target:e.source;})))),ns='http://www.w3.org/2000/svg',svg=document.createElementNS(ns,'svg');svg.setAttribute('viewBox','0 0 400 400');svg.setAttribute('preserveAspectRatio','none');svg.setAttribute('aria-hidden','true');
      var coords=new Map();ids.forEach(function(pid,i){var theta=((i-1)/Math.max(1,ids.length-1))*Math.PI*2-Math.PI/2;coords.set(pid,i===0?{x:200,y:200}:{x:200+Math.cos(theta)*145,y:200+Math.sin(theta)*145});});
      edges.forEach(function(e){var a=coords.get(e.source),b=coords.get(e.target);if(!a||!b)return;var line=document.createElementNS(ns,'line');['x1','y1','x2','y2'].forEach(function(k,i){line.setAttribute(k,String([a.x,a.y,b.x,b.y][i]));});line.setAttribute('stroke','currentColor');line.setAttribute('stroke-opacity','.2');A(svg,line);});A(host,svg);
      ids.forEach(function(pid){var c=coords.get(pid),who=button('',function(){if(search.value===pid)return;search.value=pid;draw();Array.from(host.querySelectorAll('.rc-network-person')).find(function(node){return node.dataset.pid===pid;})?.focus({preventScroll:true});},'rc-network-person');who.dataset.pid=pid;who.setAttribute('aria-pressed',String(pid===id));who.title=member(pid).name;who.style.left=c.x/4+'%';who.style.top=c.y/4+'%';A(who,avatar(pid),E('span','',member(pid).name));A(host,who);});read.textContent='点击头像查看这位群友的直接互动';}
    search.onchange=draw;draw();A(parent,button(U.iconText('查看互动明细','up-right'),function(){var d=dialog('互动明细');subset(search.value).forEach(function(e){A(d,E('p','rc-note',member(e.source).name+' →︎ '+member(e.target).name+' · '+fmt(e.value)+' 次'));});d.showModal();},'rc-text-button'));
  }
  function mbtiLegend(type,longMessageChars){
    var content=E('div','rc-mbti-legend');
    var midpoint='以样本充分成员的各轴中位数分界。达到中位数归入较高一侧。';
    if(!Number.isInteger(longMessageChars)){
      note(content,'这份分析使用旧版分型。主动 @ 和回复较多记 E，长消息占比较高记 S，图片和表情相对消息量较高记 T，活跃日占比较高记 J。较低一侧依次记 I、N、F、P。');
      note(content,midpoint+'重新分析后可查看新版字母定义。');
      return content;
    }
    note(content,'MBTI · Member Behavior Type Indicator，根据这段群聊的行为记录分型。');
    var faceName = (data && data.faceLabel) || '自带表情';
    var hasMarket = !data || !data.capabilities || data.capabilities.includes('emote.market_face');
    var axes=[
      ['E Engages · 主动社交 / I Individual · 独来独往','主动 @ 次数加回复消息数，再除以消息总数。较高为 E，较低为 I。'],
      ['S Short · 短句具体 / N Narrative · 长篇抽象','正文至少 '+longMessageChars+' 字的消息占比，较高为 N，较低为 S。'],
      ['T Textual · 文字理性 / F Faces · 视觉表达','每条消息中的图片、贴纸、'+faceName+(hasMarket?'、商城表情':'')+'与正文 emoji 数，较高为 F，较低为 T。'],
      ['J Joins · 规律常驻 / P Pop-in · 随缘闪现','个人活跃日占全群活跃日的比例，较高为 J，较低为 P。']
    ];
    axes.forEach(function(axis){
      var block=E('section');
      A(block,E('h3','',axis[0]),E('p','',axis[1]));
      A(content,block);
    });
    if(type)note(content,'类型 '+type+' 由四个维度各取一个字母组成。');
    note(content,midpoint+'字母只描述这段群聊里的参与方式。');
    return content;
  }
  function mbti(parent,p,key,opt) {
    var qualified=rows(p).filter(function(r){return r.axes && r.type;}),eligible=U.limitItems(qualified,opt.displayLimit),maps=p.behaviorMaps || [];if(qualified.length<4 || maps.length!==2){empty(parent,'至少需要 4 位样本充分的成员，才能展示行为象限。');return;}
    var state=states.get(key) || {plane:0,cursor:0,pinned:'',batch:[]};states.set(key,state);
    function hash(s){var n=2166136261;for(var i=0;i<s.length;i++)n=Math.imul(n^s.charCodeAt(i),16777619);return n>>>0;}
    var ordered=eligible.slice().sort(function(a,b){return hash(data.analysisId+a.key)-hash(data.analysisId+b.key)||a.key.localeCompare(b.key);});
    function next(){var batch=state.pinned?[state.pinned]:[],target=Math.min(12,ordered.length),attempts=0;while(batch.length<target && attempts<ordered.length+12){var r=ordered[state.cursor%ordered.length];state.cursor=(state.cursor+1)%ordered.length;attempts++;if(!batch.includes(r.key))batch.push(r.key);}state.batch=batch;}
    if(!state.batch.length)next();
    var tools=E('div','rc-tools'),count=E('span','rc-note');A(tools,count);if(ordered.length>12)A(tools,button('换一批',function(){next();paint();reveal(map);}));
    var pick=E('select','rc-select');pick.setAttribute('aria-label','找到一位成员');var placeholder=E('option','','找到自己 / 其他成员');placeholder.value='';A(pick,placeholder);eligible.forEach(function(r){var o=E('option','',name(r));o.value=r.key;A(pick,o);});pick.onchange=function(){if(!pick.value)return;state.pinned=pick.value;if(!state.batch.includes(pick.value))state.batch[state.batch.length-1]=pick.value;paint();};
    tabs(parent,['互动 × 长消息','图片表情 × 活跃天数'],function(i){state.plane=i;paint();},state.plane);A(parent,tools,pick);
    var ylabel=E('div','rc-map-axis'),map=E('div','rc-map'),xlabels=E('div','rc-axis-labels'),detail=E('div','rc-map-detail');detail.setAttribute('aria-live','polite');A(parent,ylabel,map,xlabels,detail);
    function select(pid){state.pinned=pid;pick.value=pid;paintDetail();Array.from(map.querySelectorAll('[data-pids]')).forEach(function(n){n.setAttribute('aria-pressed',String(n.dataset.pids.split('|').includes(pid)));});}
    function paintDetail(){U.clear(detail);var r=eligible.find(function(v){return v.key===state.pinned;});if(!r){return;}var h=E('div','rc-map-person');A(h,avatar(r.key,r.name),E('strong','',name(r)),E('span','rc-type',r.type));A(detail,h);note(detail,'互动 '+pct(r.axes.EI)+' · 长消息 '+pct(r.axes.SN)+' · 图片表情 '+pct(r.axes.TF)+' · 活跃日 '+pct(r.axes.JP));note(detail,fmt(r.messageCount)+' 条消息'+(r.edge?' · 接近分界':''));}
    function paint(animate){var plane=maps[state.plane];count.textContent='本批 '+state.batch.length+' / 全体 '+eligible.length+' 人';U.clear(ylabel);A(ylabel,plane.yLabel,' ',U.icon('up'));U.clear(xlabels);A(xlabels,E('span','','0'),A(E('span'),plane.xLabel,' ',U.icon('right'),' '+pct(plane.xMax)));
      var old=new Map(Array.from(map.querySelectorAll('.rc-dot')).map(function(n){return [n.dataset.pids,n];}));Array.from(map.children).filter(function(n){return !n.classList.contains('rc-dot');}).forEach(function(n){n.remove();});
      var horizontal=E('div','rc-map-divider rc-horizontal'),vertical=E('div','rc-map-divider rc-vertical');horizontal.style.setProperty('--rc-map-y',1-plane.ySplit);vertical.style.setProperty('--rc-map-x',plane.xSplit);A(map,horizontal,vertical);var names=state.plane===0?['长消息多 · 互动少','长消息多 · 互动多','长消息少 · 互动少','长消息少 · 互动多']:['活跃多 · 图与表情少','活跃多 · 图与表情多','活跃少 · 图与表情少','活跃少 · 图与表情多'];names.forEach(function(label,i){A(map,E('span','rc-quadrant rc-q'+i,label));});
      var points=plane.points.filter(function(v){return state.batch.includes(v.key);}),groups=[],width=map.clientWidth || 320,height=map.clientHeight || 270;
      points.forEach(function(point){var near=groups.find(function(g){return Math.abs(g.point.x-point.x)*width*.84<54 && Math.abs(g.point.y-point.y)*height*.84<58;});if(near)near.ids.push(point.key);else groups.push({point:point,ids:[point.key]});});
      var keep=new Set();groups.forEach(function(g){var id=g.ids.join('|'),n=old.get(id);if(!n){n=button('',function(){select(g.ids[0]);if(g.ids.length>1){var d=dialog('同一位置附近的成员');g.ids.forEach(function(pid){var b=button(member(pid).name,function(){select(pid);d.close();});A(d,b);});d.showModal();}},'rc-dot');n.dataset.pids=id;var who=member(g.ids[0]);A(n,avatar(who.pid,who.name,false),E('span','',who.name));if(g.ids.length>1)A(n,E('small','rc-cluster','+'+(g.ids.length-1)));A(map,n);if(animate!==false&&!window.matchMedia('(prefers-reduced-motion: reduce)').matches)n.animate([{opacity:0},{opacity:1}],{duration:650,easing:'cubic-bezier(.16,1,.3,1)'});}n.style.setProperty('--rc-map-x',g.point.x);n.style.setProperty('--rc-map-y',1-g.point.y);n.setAttribute('aria-label',g.ids.map(function(pid){return member(pid).name;}).join('、'));n.setAttribute('aria-pressed',String(g.ids.includes(state.pinned)));keep.add(id);});old.forEach(function(n,k){if(!keep.has(k))n.remove();});paintDetail();
    }
    paint();A(parent,button(U.iconText('怎么看这张图','up-right'),function(){var d=dialog('群聊 MBTI · 图例');A(d,mbtiLegend('',p.longMessageChars));note(d,'两轴都以全群中位数分界，两侧分别缩放；坐标来自实际行为读数。头像位置接近时合并，点击可展开。');note(d,'换一批会保留已选成员，也可以直接从名单里找人。');d.showModal();},'rc-text-button'));
    var resize=new ResizeObserver(function(){paint(false);});resize.observe(map);cleanup.push(function(){resize.disconnect();});
  }
  function records(parent,p,kind,opt) {
    var all=p.records || (p.text?[p]:[]),used=new Set(),list=[];
    all.forEach(function(r){var id=kind==='longreads'?r.pid:(r.sourcePid || '')+'|'+r.pid;if(!used.has(id)){used.add(id);list.push(r);}});
    batched(parent,list,3,opt,function(target,group){group.forEach(function(r){var item=E('article','rc-record');item.dataset.recordIndex=String(list.indexOf(r)+1).padStart(2,'0');var who=E('div','rc-record-who');portrait(who,r.pid);if(kind==='oldreplies' && r.sourcePid){A(who,A(E('span','rc-arrow'),U.icon('reply')));portrait(who,r.sourcePid);}A(item,who,E('strong','rc-record-number',fmt(r.value)+(kind==='oldreplies'?' 天':' 字')),E('p','rc-note',date(r.ts)+(r.end_ts?' →︎ '+date(r.end_ts):'')));
      var excerpt=text(r.text || r.sample);if(excerpt){A(item,E('blockquote','',excerpt.slice(0,90)+(excerpt.length>90?'…':'')));if(excerpt.length>44){A(item,button('展开记录'+(r.truncated?'摘录':''),function(){var d=dialog('消息记录');A(d,E('blockquote','',excerpt));d.showModal();},'rc-text-button'));}}A(target,item);});if(!group.length)empty(target);});
  }
  var denseDefinitions={
    'details-language':[['recall','撤回次数'],['punctOnly','纯标点消息'],['repeatInMsg','单条内重复'],['kaomoji','颜文字'],['punct','标点密度'],['particle','语气词'],['weekend','周末发言份额差']],
    'details-social':[['selfReply','回复自己'],['chain','连续回复同一人'],['atSent','@ 的往来'],['repeatFaction','一起复读'],['cited','被引用频次'],['tendency','引用回复占比'],['forward','合并转发']],
    'details-media':[['favorite','各自常用的一张'],['solo','独用表情包种数'],['ratio','图片 / 消息'],['fileTypes','文件类型'],['fileSize','各自最大的文件'],['timeline','表情包月趋势'],['space','资源体积']]
  };
  function dense(parent,input,kind) {
    var grid=E('div','rc-dense-grid'),defs=denseDefinitions[kind].filter(function(d){return input[d[0]] && rows(input[d[0]]).length;});
    // A single observed month has no trend. Keep the module truthful and use the declared fallback.
    defs=defs.filter(function(d){return d[0]!=='timeline' || rows(input.timeline).length>1;});
    var count=0;
    defs.forEach(function(def){if(count>=6)return;var p=input[def[0]],list=rows(p);if(!list.length)return;count++;var block=E('section','rc-dense-module');block.dataset.input=def[0];A(block,E('h3','',def[1]));
      if(def[0]==='favorite'){var wall=E('div','rc-favorite-strip');list.filter(function(r){return r.eligible!==false;}).slice(0,3).forEach(function(r){var it=E('div','rc-favorite');image(it,r,member(r.key).name+'常用的表情包');A(it,E('span','rc-name',name(r)),E('strong','',value(r)));A(wall,it);});A(block,wall);}
      else if(def[0]==='atSent')switchContent(block,['发出','收到'],function(i,n){ranking(n,i?input.atRecv:p,4,true);});
      else if(p.pairs)pairs(block,p,3,true);
      else if(p.prim==='series'){var mini=E('div','rc-mini-series'),max=Math.max.apply(null,list.map(function(r){return r.value;}).concat([1]));list.slice(-12).forEach(function(r){var bar=E('div'),mark=E('span');mark.style.height=(r.value/max*55+2)+'px';A(bar,mark,E('small','',text(r.x || r.key).slice(-2)));bar.title=text(r.x || r.key)+' · '+value(r);A(mini,bar);});A(block,mini);}
      else if(list.some(function(r){return people.has(r.key);}))ranking(block,p,4,true);
      else if(p.prim==='cloud')faceWall(block,p,3);
      else {list.slice(0,4).forEach(function(r){var row=E('div','rc-mini-fact');A(row,E('span','',name(r)),E('strong','',value(r)));A(block,row);});}
      var more=button('详情',function(){var d=dialog(def[1]);if(def[0]==='atSent'){switchContent(d,['发出 @','收到 @'],function(i,n){var source=i?input.atRecv:p;ranking(n,source,rows(source).length,true);});}else if(list.some(function(r){return people.has(r.key);}))ranking(d,p,list.length,true);else if(p.pairs)pairs(d,p,20);else if(p.prim==='series')lineChart(d,p,def[1]);else quotes(d,p,20);if(def[0]==='repeatInMsg')list.slice(0,6).forEach(function(r){if(r.text){var q=E('blockquote','',r.text);A(d,q);}});if(def[0]==='fileSize')list.slice(0,6).forEach(function(r){if(r.filename)note(d,name(r)+' · '+r.filename);});note(d,p.note);d.showModal();},'rc-text-button');A(block,more);A(grid,block);
    });A(parent,grid);if(!count)empty(parent);
  }
  function shelves(parent,p,index,all){
    var list=rows(p).filter(function(r){return people.has(r.key);}),wall=E('div','rc-shelves');
    list.slice(0,6).forEach(function(r,i){var card=E('article','rc-shelf');card.style.setProperty('--shelf-fill',Math.max(8,Math.min(100,r.value/Math.max(1,list[0].value)*100))+'%');A(card,E('span','rc-shelf-index',String(r.rank || i+1).padStart(2,'0')),avatar(r.key,r.name),E('span','rc-name',name(r)),E('strong','rc-shelf-value',value(r)));A(wall,card);});A(parent,wall);
    if(!list.length)empty(parent);else A(parent,button(U.iconText('查看库存榜','up-right'),function(){var d=dialog('表情包使用');ranking(d,withRows(p,all),all.length,true);d.showModal();},'rc-text-button'));
  }
  function speech(parent,p,mode){
    var wall=E('div','rc-speech-wall');rows(p).filter(function(r){return people.has(r.key);}).slice(0,6).forEach(function(r,i){var card=E('article','rc-speech-card'),bubble=E('div','rc-speech-bubble');A(bubble,E('span','rc-note',mode===0?'平均每条':mode===1?'极短消息':'长消息'),E('strong','rc-speech-value',value(r)));A(card,bubble);portrait(card,r.key,r.name);A(wall,card);});A(parent,wall);
  }
  function connections(parent,p,kind){
    var wall=E('div','rc-connections rc-connections-'+kind);rows(p).slice(0,4).forEach(function(r,i){var item=E('article','rc-connection'),duo=E('div','rc-connection-duo'),a=r.a || r.from,b=r.b || r.to;
      A(duo,avatar(a,r.a_name || r.fromName),A(E('span','rc-connection-link'),kind==='actions'?'＋':U.icon('left-right')),avatar(b,r.b_name || r.toName));A(item,E('span','rc-connection-index',String(r.rank || i+1).padStart(2,'0')),duo);
      var names=E('div','rc-connection-names');A(names,E('span','',r.a_name || r.fromName || member(a).name),E('span','',r.b_name || r.toName || member(b).name));var reading=r.balance!==undefined?pct(r.balance):value(r);A(item,names,E('strong','rc-pair-value',reading));if(r.forward!==undefined)note(item,fmt(r.forward)+' / '+fmt(r.backward)+' 次');A(wall,item);
    });A(parent,wall);
  }
  function orderedSources(p){return rows(p).slice().sort(function(a,b){function other(r){return r.key==='other'||/^其他(?:来源|网站|卡片)?$/.test(name(r));}return Number(other(a))-Number(other(b));});}
  function linkStack(parent,p,index,all){
    var wall=E('div','rc-browser-stack');orderedSources(p).slice(0,5).forEach(function(r,i){var it=E('article','rc-browser-card'),bar=E('div','rc-browser-bar');A(bar,E('span','','● ● ●'),E('span','','SHARED / '+String(i+1).padStart(2,'0')));A(it,bar,E('strong','rc-browser-domain',name(r)),E('span','rc-browser-count',value(r)));A(wall,it);});A(parent,wall);A(parent,button(U.iconText('查看来源列表','up-right'),function(){var d=dialog('分享来源');all.forEach(function(r){var q=E('p','rc-note',name(r)+' · '+value(r));A(d,q);});d.showModal();},'rc-text-button'));
  }
  function calendarHero(parent,p){
    var list=rows(p),peak=list.reduce(function(a,b){return !a || b.value>a.value?b:a;},null);if(!peak)return;
    var card=E('div','rc-calendar-hero'),day=text(peak.x || peak.key),parts=day.split('-');card.dataset.recapKey='date:'+day;
    A(card,E('span','rc-calendar-month',parts.slice(0,2).join('.')),E('strong','rc-calendar-day',parts[2] || day),E('span','rc-calendar-caption','消息最多的一天'),E('strong','rc-calendar-value',value(peak)));A(parent,card);
    return function(row){var day=text(row.x || row.key),parts=day.split('-');card.dataset.recapKey='date:'+day;card.querySelector('.rc-calendar-month').textContent=parts.slice(0,2).join('.');card.querySelector('.rc-calendar-day').textContent=parts[2] || day;card.querySelector('.rc-calendar-caption').textContent=row===peak?'消息最多的一天':'选中的一天';var reading=card.querySelector('.rc-calendar-value');reading.textContent=value(row);styleValue(reading);};
  }
  function clock(parent,p){
    var list=rows(p);if(!list.length)return;var peak=list.reduce(function(a,b){return b.value>a.value?b:a;},list[0]),peakIndex=list.indexOf(peak),max=peak.value || 1,ns='http://www.w3.org/2000/svg',wrap=E('div','rc-clock'),svg=document.createElementNS(ns,'svg');svg.setAttribute('viewBox','0 0 320 320');svg.setAttribute('aria-label','24 小时消息量；点击时段查看');
    var read=E('div','rc-clock-readout');read.setAttribute('aria-live','polite');
    function choose(i){U.clear(read);A(read,E('strong','',String(i).padStart(2,'0')+':00'),E('span','',value(list[i])));Array.from(svg.querySelectorAll('line')).forEach(function(line,j){line.classList.toggle('rc-clock-selected',i===j);});}
    list.forEach(function(r,i){var theta=i/24*Math.PI*2-Math.PI/2,inner=91,outer=inner+14+Number(r.value)/max*45,line=document.createElementNS(ns,'line');line.setAttribute('x1',String(160+Math.cos(theta)*inner));line.setAttribute('y1',String(160+Math.sin(theta)*inner));line.setAttribute('x2',String(160+Math.cos(theta)*outer));line.setAttribute('y2',String(160+Math.sin(theta)*outer));line.setAttribute('stroke-width','10');var target=document.createElementNS(ns,'g'),hit=document.createElementNS(ns,'circle');target.setAttribute('tabindex','0');target.setAttribute('role','button');target.setAttribute('aria-label',String(i)+' 时 · '+value(r));hit.setAttribute('cx',String(160+Math.cos(theta)*(inner+10)));hit.setAttribute('cy',String(160+Math.sin(theta)*(inner+10)));hit.setAttribute('r','10');hit.setAttribute('fill','transparent');target.onclick=function(){choose(i);};target.onkeydown=function(e){if(e.key==='Enter' || e.key===' '){e.preventDefault();choose(i);}};A(target,line,hit);A(svg,target);});
    [0,6,12,18].forEach(function(h){var theta=h/24*Math.PI*2-Math.PI/2,label=document.createElementNS(ns,'text');label.setAttribute('x',String(160+Math.cos(theta)*78));label.setAttribute('y',String(164+Math.sin(theta)*78));label.setAttribute('text-anchor','middle');label.textContent=String(h).padStart(2,'0');A(svg,label);});A(wrap,svg,read);A(parent,wrap);choose(peakIndex);note(parent,'高亮时段消息最多 · 点刻度查看其他小时');
  }
  function coverFlow(parent){
    var faces=E('div','rc-cover-avatars');faces.setAttribute('aria-label','群成员头像，缓慢流动展示');
    [0,1,2].forEach(function(lane){var viewport=E('div','rc-avatar-lane'),track=E('div','rc-avatar-track'),members=(data.roster || []).filter(function(_,i){return i%3===lane;});track.style.setProperty('--flow-duration',Math.max(25,members.length*2.4)+'s');
      [0,1].forEach(function(copy){var group=E('div','rc-avatar-run');if(copy)group.setAttribute('aria-hidden','true');members.forEach(function(r){var face=avatar(r.pid,r.name);face.title=r.name;if(copy)face.tabIndex=-1;A(group,face);});A(track,group);});A(viewport,track);A(faces,viewport);
    });A(parent,faces);
  }
  function stickerGallery(parent,p,options){
    var list=U.qualifiedItems(rows(p),options.minimumValue);
    var pool=U.limitItems(list,options.visibleCount??24);
    if(!pool.length){empty(parent);return;}
    var hasImages=pool.some(function(r){return r.imageUrl || ((data.media && data.media.images) || {})[r.md5 || r.key];});
    if(!hasImages){
      parent.dataset.stickerCounts='true';
      var maxVal=Math.max.apply(null,pool.map(function(r){return Number(r.value)||0;}).concat([1]));
      batched(parent,pool,6,options,function(target,batch){
        var ul=E('div','rc-sticker-text-list');
        batch.forEach(function(r){
          var rowEl=E('div','rc-sticker-text-row'),rankNo=String(r.rank || list.indexOf(r)+1).padStart(2,'0');
          var head=E('div','rc-sticker-text-head');
          A(head,E('span','rc-rank-no','#'+rankNo),E('strong','rc-sticker-text-count',fmt(r.value)+' 次'),r.users!==undefined?E('span','rc-note',fmt(r.users)+' 人用过'):null);
          var track=E('div','rc-track'),fill=E('span');fill.style.width=(Number(r.value)||0)/maxVal*100+'%';A(track,fill);
          A(rowEl,head,track);A(ul,rowEl);
        });
        A(target,ul);
      });
      note(parent,'本次未下载贴纸原图，保留使用次数统计。');
      return;
    }
    var size=8,wall=E('div','rc-stickers'),tools=E('div','rc-tools'),read=E('span','rc-note'),cursor=0;
    function paint(){
      U.clear(wall);
      var batch=pool.slice(cursor,cursor+size);
      wall.dataset.count=batch.length;
      batch.forEach(function(r){var tile=E('figure');image(tile,r,'常用的表情包');A(tile,E('figcaption','',String(r.rank || list.indexOf(r)+1).padStart(2,'0')+' / '+fmt(r.value)+' 次'+(r.users!==undefined?' · '+r.users+' 人':'')));A(wall,tile);});
      read.textContent=pool.length>size?'第 '+(Math.floor(cursor/size)+1)+' 组 · 共 '+pool.length+' 张':'这 '+pool.length+' 张，都见过吗';
    }
    A(tools,read);if(pool.length>size)A(tools,button('换一组',function(){cursor=cursor+size>=pool.length?0:cursor+size;paint();reveal(wall);},'rc-button'));
    A(parent,wall,tools,button(U.iconText('查看完整图片与名次','up-right'),function(){var d=dialog('常用表情包');pool.forEach(function(r){var q=E('div','rc-dialog-sticker');image(q,r,'常用的表情包');A(q,E('p','rc-note',String(r.rank || list.indexOf(r)+1).padStart(2,'0')+' · '+fmt(r.value)+' 次 · '+fmt(r.users)+' 人'));A(d,q);});d.showModal();},'rc-text-button'));paint();
  }
  function voiceStory(parent,input,opt){
    var dur=input.duration,cnt=input.count;
    var durRows=rows(dur).filter(function(r){return people.has(r.key);});
    var cntRows=rows(cnt).filter(function(r){return people.has(r.key);});
    if(!durRows.length && !cntRows.length){empty(parent,'这段记录里，暂时没有语音消息。');return;}
    var longest=dur?(dur.longest ?? factsOf(dur).longest ?? 0):0;
    var longestPid=dur?(dur.longestPid ?? factsOf(dur).longestPid ?? ''):'';
    if(longest>0){
      var hero=E('div','rc-voice-hero');
      var meta=E('div','rc-voice-hero-meta');
      A(meta,E('span','rc-voice-hero-label','全群单条最长语音'));
      if(longestPid)portrait(meta,longestPid);
      A(hero,meta,E('strong','rc-voice-hero-val',formatDuration(longest)));
      A(parent,hero);
    }
    function paintBars(pane,source,isDuration,allList){
      var list=rows(source);
      if(!list.length){empty(pane);return;}
      var max=Math.max.apply(null,allList.map(function(r){return Number(r.value)||0;}).concat([1]));
      var wall=E('div','rc-voice-bars');
      list.forEach(function(r,i){
        var rowEl=E('article','rc-voice-bar-row'),head=E('div','rc-voice-bar-head');
        var valText=isDuration?formatDuration(r.value):fmt(r.value)+' 条';
        var subText=isDuration?(r.count?fmt(r.count)+' 条':''):(r.seconds?formatDuration(r.seconds):'');
        A(head,E('span','rc-rank-no',String(r.rank || i+1).padStart(2,'0')),avatar(r.key,r.name),E('span','rc-name',name(r)),E('div','rc-voice-bar-metrics',E('strong','rc-voice-bar-val',valText),subText?E('span','rc-voice-bar-sub',subText):null));
        var pctFill=Math.max(6,Math.min(100,(Number(r.value)||0)/max*100));
        var wave=E('div','rc-voice-wave'),fill=E('span','rc-voice-wave-fill');
        fill.style.width=pctFill+'%';
        A(wave,fill);
        A(rowEl,head,wave);
        A(wall,rowEl);
      });
      A(pane,wall);
      if(allList.length>6){
        A(pane,button(U.iconText('查看完整语音榜 · '+allList.length+' 人','up-right'),function(){
          var d=dialog(isDuration?'按语音时长':'按语音条数');
          var wrap=E('div','rc-ranking rc-compact');
          allList.forEach(function(r){
            var line=E('div','rc-rank-row'),h=E('div','rc-rank-head');
            A(h,avatar(r.key,r.name),E('span','rc-name',name(r)),E('strong','rc-rank-value',isDuration?formatDuration(r.value):fmt(r.value)+' 条'));
            A(line,h);A(wrap,line);
          });
          A(d,wrap);d.showModal();
        },'rc-text-button'));
      }
    }
    var modes=[];
    if(durRows.length)modes.push({label:'按语音时长',source:dur,items:durRows,isDuration:true});
    if(cntRows.length)modes.push({label:'按语音条数',source:cnt,items:cntRows,isDuration:false});
    function renderMode(pane,mode){
      rowBatches(pane,mode.source,5,opt,function(target,batch,idx,all){paintBars(target,batch,mode.isDuration,all);},mode.items);
    }
    if(modes.length>1)switchContent(parent,modes.map(function(m){return m.label;}),function(i,pane){renderMode(pane,modes[i]);});
    else renderMode(parent,modes[0]);
  }
  function sharesStory(parent,input,opt){
    var mini=input.miniApp,art=input.article;
    var miniRows=rows(mini),artRows=rows(art);
    var modes=[];
    if(miniRows.length)modes.push({label:'小程序',tag:'MINI APP',source:mini,items:miniRows});
    if(artRows.length)modes.push({label:'公众号文章',tag:'ARTICLE',source:art,items:artRows});
    if(!modes.length){empty(parent,'这段记录里，暂时没有小程序或文章分享。');return;}
    function renderMode(pane,mode){
      var src=mode.source,f=factsOf(src);
      var totalShares=src.shares ?? f.shares ?? mode.items.reduce(function(s,r){return s+(Number(r.value)||0);},0);
      var distinctCount=src.total ?? f.total ?? mode.items.length;
      var summary=E('div','rc-share-summary');
      A(summary,E('span','','共转发 '+fmt(totalShares)+' 次'),E('span','',fmt(distinctCount)+' 个来源'));
      A(pane,summary);
      rowBatches(pane,src,5,opt,function(target,batch,idx,all){
        var stack=E('div','rc-share-stack');
        rows(batch).forEach(function(r,i){
          var card=button('',function(){
            var d=dialog(name(r));
            note(d,'共转发 '+fmt(r.value)+' 次'+(r.people?' · '+fmt(r.people)+' 人转发过':''));
            var samples=Array.isArray(r.samples)?r.samples.filter(Boolean):[];
            if(samples.length){
              A(d,E('p','rc-note','代表分享标题'));
              samples.forEach(function(s){A(d,E('blockquote','',text(s)));});
            } else note(d,'暂无可展示的代表标题。');
            d.showModal();
          },'rc-share-card');
          var bar=E('div','rc-share-bar');
          A(bar,E('span','',mode.tag+' / '+String(r.rank || (idx*5+i+1)).padStart(2,'0')),r.people?E('span','',fmt(r.people)+' 人转发'):null);
          var foot=E('div','rc-share-foot');
          A(foot,E('strong','rc-share-count',fmt(r.value)+' 次'),Array.isArray(r.samples)&&r.samples.length?E('span','rc-share-hint','查看标题 ↗'):null);
          A(card,bar,E('strong','rc-share-name',name(r)),foot);
          A(stack,card);
        });
        A(target,stack);
        if(all.length>5)A(target,button(U.iconText('查看全部来源 · '+all.length+' 个','up-right'),function(){var d=dialog(mode.label+'来源');all.forEach(function(r){A(d,E('p','rc-note',name(r)+' · '+fmt(r.value)+' 次'+(r.people?' · '+fmt(r.people)+' 人':'')));});d.showModal();},'rc-text-button'));
      },mode.items);
    }
    if(modes.length>1)switchContent(parent,modes.map(function(m){return m.label;}),function(i,pane){renderMode(pane,modes[i]);});
    else renderMode(parent,modes[0]);
  }
  function videoFeedStory(parent,p,opt){
    var items=rows(p);
    if(!items.length){empty(parent,'这段记录里，暂时没有视频号分享。');return;}
    var f=factsOf(p);
    var totalShares=p.shares ?? f.shares ?? items.reduce(function(s,r){return s+(Number(r.value)||0);},0);
    var distinctCount=p.total ?? f.total ?? items.length;
    var liveTotal=p.live ?? f.live ?? items.reduce(function(s,r){return s+(Number(r.live)||0);},0);
    var summary=E('div','rc-reel-summary');
    A(summary,E('span','','共转发 '+fmt(totalShares)+' 次 · '+fmt(distinctCount)+' 位作者'),liveTotal>0?E('span','rc-live-badge','含 '+fmt(liveTotal)+' 次直播'):null);
    A(parent,summary);
    rowBatches(parent,p,5,opt,function(target,batch,idx,all){
      var stack=E('div','rc-reel-stack');
      rows(batch).forEach(function(r,i){
        var card=button('',function(){
          var d=dialog(name(r));
          note(d,'共转发 '+fmt(r.value)+' 次'+(r.people?' · '+fmt(r.people)+' 人转发':'')+(r.live?' · 含 '+fmt(r.live)+' 次直播':''));
          var samples=Array.isArray(r.samples)?r.samples.filter(Boolean):[];
          if(samples.length){
            A(d,E('p','rc-note','代表视频标题'));
            samples.forEach(function(s){A(d,E('blockquote','',text(s)));});
          } else note(d,'暂无可展示的代表视频标题。');
          d.showModal();
        },'rc-reel-card');
        var top=E('div','rc-reel-top');
        A(top,E('span','rc-reel-no','REEL / '+String(r.rank || (idx*5+i+1)).padStart(2,'0')),r.live>0?E('span','rc-live-pill','含直播'):null);
        var bottom=E('div','rc-reel-bottom');
        A(bottom,E('span','rc-reel-people',r.people?fmt(r.people)+' 人转发':''),E('strong','rc-reel-count',fmt(r.value)+' 次'));
        A(card,top,E('strong','rc-reel-creator',name(r)),bottom);
        A(stack,card);
      });
      A(target,stack);
      if(all.length>5)A(target,button(U.iconText('查看全部作者 · '+all.length+' 位','up-right'),function(){var d=dialog('视频号作者');all.forEach(function(r){A(d,E('p','rc-note',name(r)+' · '+fmt(r.value)+' 次'+(r.live?' · 含 '+fmt(r.live)+' 次直播':'')));});d.showModal();},'rc-text-button'));
    },items);
  }
  function walletStory(parent,p,opt){
    var items=rows(p).filter(function(r){return people.has(r.key);});
    if(!items.length){empty(parent,'这段记录里，暂时没有红包或转账记录。');return;}
    var f=factsOf(p);
    var totalRP=p.redPackets ?? f.redPackets ?? items.reduce(function(s,r){return s+(Number(r.redPackets)||0);},0);
    var totalTR=p.transfers ?? f.transfers ?? items.reduce(function(s,r){return s+(Number(r.transfers)||0);},0);
    var hero=E('div','rc-wallet-hero');
    var col1=E('div','rc-wallet-stat'),col2=E('div','rc-wallet-stat');
    A(col1,E('span','','红包'),E('strong','',fmt(totalRP)+' 次'));
    A(col2,E('span','','转账'),E('strong','',fmt(totalTR)+' 次'));
    A(hero,col1,col2,E('p','rc-wallet-caption','仅统计消息条数，不采集具体金额'));
    A(parent,hero);
    var max=Math.max.apply(null,items.map(function(r){return Number(r.value)||0;}).concat([1]));
    rowBatches(parent,p,5,opt,function(target,batch,idx,all){
      var listEl=E('div','rc-wallet-list');
      rows(batch).forEach(function(r,i){
        var rp=Number(r.redPackets)||0,tr=Number(r.transfers)||0,tot=Math.max(1,Number(r.value)||(rp+tr));
        var rowEl=E('article','rc-wallet-row'),head=E('div','rc-wallet-head');
        A(head,E('span','rc-rank-no',String(r.rank || (idx*5+i+1)).padStart(2,'0')),avatar(r.key,r.name),E('span','rc-name',name(r)),E('strong','rc-rank-value',fmt(r.value)+' 次'));
        var bar=E('div','rc-wallet-bar'),scale=Math.max(8,Math.min(100,tot/max*100));
        var segRP=E('span','rc-wallet-seg-rp'),segTR=E('span','rc-wallet-seg-tr');
        segRP.style.width=(rp/tot*scale)+'%';
        segTR.style.width=(tr/tot*scale)+'%';
        A(bar,segRP,segTR);
        A(rowEl,head,bar,E('p','rc-wallet-sub','红包 '+fmt(rp)+' · 转账 '+fmt(tr)));
        A(listEl,rowEl);
      });
      A(target,listEl);
      if(all.length>5)A(target,button(U.iconText('查看完整名单 · '+all.length+' 人','up-right'),function(){var d=dialog('红包与转账');all.forEach(function(r){A(d,E('p','rc-note',name(r)+' · 共 '+fmt(r.value)+' 次（红包 '+fmt(r.redPackets||0)+' · 转账 '+fmt(r.transfers||0)+'）'));});d.showModal();},'rc-text-button'));
    },items);
  }
  function gatheringsStory(parent,input,opt){
    var sol=input.solitaire,call=input.call;
    var solRows=rows(sol).filter(function(r){return people.has(r.key);});
    var callRows=rows(call).filter(function(r){return people.has(r.key);});
    var modes=[];
    if(solRows.length)modes.push({label:'群接龙',kind:'solitaire',source:sol,items:solRows});
    if(callRows.length)modes.push({label:'音视频通话',kind:'call',source:call,items:callRows});
    if(!modes.length){empty(parent,'这段记录里，暂时没有群接龙或音视频通话。');return;}
    function renderMode(pane,mode){
      var src=mode.source,f=factsOf(src);
      if(mode.kind==='solitaire'){
        var solTotal=src.solitaireTotal ?? f.solitaireTotal ?? mode.items.reduce(function(s,r){return s+(Number(r.value)||0);},0);
        var partCount=src.total ?? f.total ?? mode.items.length;
        var hero=E('div','rc-gathering-hero');
        A(hero,A(E('div'),E('span','','群接龙条数'),E('strong','',fmt(solTotal)+' 条')),A(E('div'),E('span','','参与人数'),E('strong','',fmt(partCount)+' 人')));
        A(pane,hero);
        var samples=src.samples || f.samples || [];
        if(samples.length){
          var chips=E('div','rc-solitaire-chips');
          samples.slice(0,6).forEach(function(s){
            var chip=button(text(s),function(){var d=dialog('接龙主题');A(d,E('blockquote','',text(s)));d.showModal();},'rc-solitaire-chip');
            A(chips,chip);
          });
          A(pane,chips);
        }
        rowBatches(pane,src,4,opt,function(target,batch){ranking(target,batch,4,true);},mode.items);
      } else {
        var voiceCnt=src.voice ?? f.voice ?? mode.items.reduce(function(s,r){return s+(Number(r.voice)||0);},0);
        var videoCnt=src.video ?? f.video ?? mode.items.reduce(function(s,r){return s+(Number(r.video)||0);},0);
        var hero=E('div','rc-gathering-hero');
        A(hero,A(E('div'),E('span','','语音通话'),E('strong','',fmt(voiceCnt)+' 次')),A(E('div'),E('span','','视频通话'),E('strong','',fmt(videoCnt)+' 次')));
        A(pane,hero);
        rowBatches(pane,src,4,opt,function(target,batch,idx){
          var listEl=E('div','rc-call-list');
          rows(batch).forEach(function(r,i){
            var rowEl=E('article','rc-call-row'),head=E('div','rc-rank-head');
            A(head,E('span','rc-rank-no',String(r.rank || (idx*4+i+1)).padStart(2,'0')),avatar(r.key,r.name),E('span','rc-name',name(r)),E('strong','rc-rank-value',fmt(r.value)+' 次'));
            A(rowEl,head,E('p','rc-call-sub','语音 '+fmt(r.voice||0)+' · 视频 '+fmt(r.video||0)));
            A(listEl,rowEl);
          });
          A(target,listEl);
        },mode.items);
      }
    }
    if(modes.length>1)switchContent(parent,modes.map(function(m){return m.label;}),function(i,pane){renderMode(pane,modes[i]);});
    else renderMode(parent,modes[0]);
  }
  function wordCloud(parent,p,dedup,limit,opt){
    var hasDedup=rows(dedup).length>0;
    var resize=new ResizeObserver(function(entries){entries.forEach(function(entry){fitCloud(entry.target);});});
    cleanup.push(function(){resize.disconnect();});
    function fitCloud(wall){
      if(!wall.clientHeight)return;
      // Keep each batch within its allotted area, including when words wrap differently.
      for(var scale=1;scale>=.45;scale-=.05){
        wall.style.setProperty('--rc-cloud-scale',scale);
        if(Array.from(wall.children).every(function(w){return w.offsetTop>=2&&w.offsetTop+w.offsetHeight<=wall.clientHeight-2;}))break;
      }
    }
    function paint(i,node){
      resize.disconnect();
      var source=rows(i?dedup:p),max=source.reduce(function(peak,r){return Math.max(peak,r.value||0);},1);
      batched(node,source,limit,opt,function(node,words){
        resize.disconnect();
        var wall=E('div','rc-word-cloud'),read=E('div','rc-chart-readout rc-cloud-readout'),label=E('span','','点一个词，看看它的用法'),example=E('p');
        read.setAttribute('aria-live','polite');A(read,label,example);
        words.forEach(function(r){var b=button(r.word || r.label || r.key,function(){label.textContent=name(r)+' · '+fmt(r.value)+' 次';example.textContent=(r.samples || [])[0] || '';},'rc-word');b.dataset.recapKey='word:'+text(r.word || r.label || r.key);b.style.setProperty('--rc-word-size',(3.2+Math.sqrt(r.value/max)*9)+'cqw');A(wall,b);});
        var senders=E('div','rc-word-senders');Array.from(new Set(words.slice(0,5).flatMap(function(r){return (r.senders || []).map(function(v){return v.pid;});}))).slice(0,6).forEach(function(pid){A(senders,avatar(pid));});
        A(node,wall,read,senders);if(i)note(node,'符合设置条件的复读接龙合并后再统计词频，不是删除所有重复的词。');
        resize.observe(wall);
      });
    }
    if(hasDedup)switchContent(parent,['全部消息','连续复读计一次'],paint);else paint(0,parent);
  }
  function repeatWall(parent,p,limit){
    var wall=E('div','rc-repeat-wall');rows(p).slice(0,limit).forEach(function(r,i){var q=E('article','rc-repeat'),original=text(r.label || r.text || '');
      var duration=Number.isFinite(r.durationSeconds)?' · '+formatDuration(r.durationSeconds):'';
      var summary=fmt(r.senders || (r.members || []).length)+' 人接力'+duration;
      var quote=E('blockquote','',original || summary),quoteArea=E('div','rc-repeat-text');
      if(original)quote.dataset.recapKey='word:'+original;
      var meta=fmt(r.value)+' 条'+(original?' · '+fmt(r.senders || (r.members || []).length)+' 人':'');
      A(quoteArea,quote);A(q,quoteArea,E('p','rc-quote-meta',meta));var faces=E('div','rc-repeat-people');(r.members || []).slice(0,i?4:8).forEach(function(pid){A(faces,avatar(pid));});A(q,faces);
      if(original.length>22){q.setAttribute('role','button');q.tabIndex=0;q.setAttribute('aria-label','展开复读原话');q.onclick=function(){var d=dialog('复读原话');A(d,E('blockquote','',original));d.showModal();};q.onkeydown=function(e){if(e.target===q && (e.key==='Enter'||e.key===' ')){e.preventDefault();q.onclick();}};}
      A(wall,q);});A(parent,wall);note(parent,(data.privacy?.hide || []).includes('excerpts')?'复读原话已隐藏，仅展示接力统计。':'同一句话，最多凑了这些人。');
  }
  function calendarStory(parent,p,input){
    var update=calendarHero(parent,p),podium=input.months && input.months.podium || [],index=0,tools=E('div','rc-month-nav'),label=E('span'),mount=E('div','rc-podium');
    function paint(){if(!podium.length)return;var item=podium[index];label.textContent=item.month.replace('-',' / ');U.clear(mount);(item.members || []).slice(0,3).forEach(function(r){var it=E('div');portrait(it,r.pid);A(it,E('strong','',fmt(r.count)+' 条'));A(mount,it);});mount.setAttribute('aria-label',item.month+' 发言前三');mount.querySelectorAll('strong').forEach(styleValue);}
    lineChart(parent,p,'逐日消息量，点选或拖动查看日期',{scrub:true,onChoose:function(r){if(update)update(r);var month=text(r.x || r.key).slice(0,7),found=podium.findIndex(function(v){return v.month===month;});if(found>=0){index=found;paint();}}});
    note(parent,'点选曲线或拖动横杆，翻到任意一天。');
    if(input.people)A(parent,button(U.iconText('查看逐日发言人数','up-right'),function(){var d=dialog('逐日发言人数');lineChart(d,input.people,'逐日发言人数',{scrub:true});d.showModal();},'rc-text-button'));
    if(podium.length){A(tools,button(U.iconText('','left'),function(){index=(index-1+podium.length)%podium.length;paint();reveal(mount);},'rc-month-prev'),label,button(U.iconText('','right'),function(){index=(index+1)%podium.length;paint();reveal(mount);},'rc-month-next'));tools.firstChild.setAttribute('aria-label','上一个月');tools.lastChild.setAttribute('aria-label','下一个月');A(parent,E('h3','','这个月，谁比较能聊'),tools,mount);paint();}
  }
  function surgeStory(parent,p,opt){
    var candidates=U.limitItems(p.candidates && p.candidates.length?p.candidates:p.text?[{word:p.text,day:p.day,count:p.value}]:[],opt.displayLimit),cursor=0,wall=E('div','rc-surge-wall'),tools=E('div','rc-tools'),read=E('span','rc-note');
    if(!candidates.length){batched(parent,rows(p),4,opt,function(target,items){if(!items.length){empty(target);return;}var wall=E('div','rc-pairs');items.forEach(function(r){var q=E('div','rc-source');A(q,E('strong','',text(r.a || r.from)+' / '+text(r.b || r.to)),E('span','',value(r)));A(wall,q);});A(target,wall);note(target,'经常一起出现的词；共现不代表语义关系。');});return;}
    function paint(){U.clear(wall);candidates.slice(cursor,cursor+6).forEach(function(r,i){var card=E('article','rc-surge'+(i?'':' rc-surge-lead')),word=E('strong','rc-surge-word',r.word || r.text);word.dataset.recapKey='word:'+text(r.word || r.text);A(card,E('span','rc-surge-date',r.day),word,E('strong','rc-surge-count',fmt(r.count)+' 次'));if(r.mean!==undefined)A(card,E('span','rc-surge-baseline','全期日均 '+fmt(r.mean)+' 次'));A(wall,card);});read.textContent='按单日突增强度 · '+(cursor+1)+'–'+Math.min(cursor+6,candidates.length);}
    A(tools,read);if(candidates.length>6)A(tools,button('换一组',function(){cursor=cursor+6>=candidates.length?0:cursor+6;paint();reveal(wall);},'rc-button'));A(parent,wall,tools);paint();
  }
  function body(instance,kind,parent) {
    var p=instance.payload || {},input=instance.inputs || {},list=rows(p),group=data.group || {},opt=instance.options || {};
    if(kind==='cover') {
      var title=rows(input.profile).find(function(r){return r.label==='群名';});
      var range=rows(input.span).filter(function(r){return r.label==='第一天'||r.label==='最后一天';}).map(value).join(' — ');
      A(parent,E('p','rc-cover-edition','GROUP CHAT / RECAP'));
      if(title)A(parent,E('h1','rc-group-name',title.display || title.value));
      A(parent,E('p','rc-cover-recap',opt.title));
      if(range)A(parent,E('p','rc-cover-range',range));
      coverFlow(parent);if(opt.subtitle)note(parent,opt.subtitle);
    }
    else if(kind==='volume') {var total=rows(p).find(function(r){return r.label==='消息条数';}),members=rows(p).find(function(r){return r.label==='参与人数';});A(parent,E('div','rc-volume',fmt(total?total.value:group.analyzedMessages)),E('p','rc-volume-unit','条消息'));var fact=E('div','rc-volume-facts');[['发言人数',members?members.value:data.roster.filter(function(r){return r.messages>0;}).length],['记录天数',group.selectedDays || group.days]].forEach(function(r){var it=E('div');A(it,E('strong','',fmt(r[1])),E('span','',r[0]));A(fact,it);});A(parent,fact);var faces=E('div','rc-volume-people');data.roster.slice(0,8).forEach(function(r){A(faces,avatar(r.pid,r.name));});A(parent,faces);A(parent,button(U.iconText('更多基础数据','up-right'),function(){var d=dialog('基础数据');facts(d,p,8);d.showModal();},'rc-text-button'));}
    else if(kind==='voices'){var size=count(opt.shownPeople,3,6),all=U.limitItems(list.filter(function(r){return people.has(r.key);}),opt.displayLimit);voices(parent,withRows(p,all),size,all);}
    else if(kind==='stickers')stickerGallery(parent,p,instance.options || {});
    else if(kind==='cloud')wordCloud(parent,p,input.dedup,count(opt.wordCount,5,26),opt);
    else if(kind==='inventory')switchDataGroups(parent,opt,[['showKinds','不同种数',p],['showSent','发送次数',input.count],['showDensity','每条消息使用量',input.density]],function(n,source){rowBatches(n,source,6,opt,shelves,rows(source).filter(function(r){return people.has(r.key);}));});
    else if(kind==='repeat'){
      var size=count(opt.exampleCount,1,6),seen=new Set(),first=[],later=[];
      U.limitItems(U.qualifiedItems(list,opt.minimumValue),opt.displayLimit).forEach(function(row){
        var phrase=row.label || row.text;
        (phrase && seen.has(phrase)?later:first).push(row);
        if(phrase)seen.add(phrase);
      });
      rowBatches(parent,p,size,opt,function(n,source){repeatWall(n,source,size);},first.concat(later));
    }
    else if(kind==='names' || kind==='habits')multiCards(parent,p,kind,opt);
    else if(kind==='rhythm') {clock(parent,p);if(input.weekday){var week=E('div','rc-week');rows(input.weekday).forEach(function(r,i){var it=E('div');A(it,E('span','',['一','二','三','四','五','六','日'][i]),E('strong','',fmt(r.value)));A(week,it);});A(parent,week);}var duo=E('div','rc-two-columns');[['early','清晨'],['night','夜间']].forEach(function(d){if(input[d[0]]){var col=E('section');A(col,E('h3','',d[1]));rowBatches(col,input[d[0]],3,opt,function(n,source){ranking(n,source,3,true);});A(duo,col);}});A(parent,duo);}
    else if(kind==='memes')switchContent(parent,['常见表达','大家常用的梗'],function(i,n){if(i){var all=rows(input.personal).filter(function(r){return r.text;});batched(n,all,6,opt,function(n,batch){var grid=E('div','rc-language-grid');batch.forEach(function(r){var card=E('article','rc-language-item');portrait(card,r.key,r.name);A(card,E('blockquote','',r.text),E('small','',value(r)));A(grid,card);});A(n,grid);if(!batch.length)empty(n);});}else expressionBatches(n,p,opt);});
    else if(kind==='actions'){
      if(input.verbs){
        var strip=E('div','rc-action-words');
        rows(input.verbs).slice(0,4).forEach(function(r){A(strip,E('span','',name(r)+' '+fmt(r.value)));});
        A(parent,strip);
        var tails=input.verbs.tailExamples || factsOf(input.verbs).tailExamples || [];
        if(tails.length){
          var pills=E('div','rc-pat-tails');
          tails.slice(0,6).forEach(function(t){if(t && t.text)A(pills,E('span','rc-pat-tail','「'+text(t.text)+'」×'+fmt(t.count)));});
          if(pills.children.length)A(parent,pills);
        }
      }
      rowBatches(parent,p,4,opt,function(n,source){connections(n,source,'actions');});
    }
    else if(kind==='calendar')calendarStory(parent,p,input);
    else if(kind==='newcomers'){
      var total=E('div','rc-newcomer-count');A(total,E('strong','',fmt(p.value)),E('span','','位有入群证据的新群友'));A(parent,total);
      var grid=E('div','rc-facts');[[p.activePeople,'入群后发过言'],[p.silentPeople,'尚无发言记录'],[p.messages,'入群后消息']].forEach(function(row){var n=E('div','rc-fact');A(n,E('span','',row[1]),E('strong','',fmt(row[0])));A(grid,n);});A(parent,grid);rowBatches(parent,input.people,4,opt,function(n,source){ranking(n,source,4,true);});
      if(p.unresolvedPeople)note(parent,'另有 '+fmt(p.unresolvedPeople)+' 条入群提示无法关联到具体群友，未推断人数或活跃度。');
    }
    else if(kind==='forward'){
      var total=E('div','rc-newcomer-count');A(total,E('strong','',fmt(p.value)),E('span','','份合并转发'));A(parent,total);var grid=E('div','rc-facts');[[p.people,'搬运成员'],[p.messages??'—','带转发的消息'],[p.people>0?p.value/p.people:'—','发送者人均份数']].forEach(function(row){var n=E('div','rc-fact');A(n,E('span','',row[1]),E('strong','',fmt(row[0])));A(grid,n);});A(parent,grid);var carriers=Object.assign({},input.people||{},{rows:rows(input.people).filter(function(r){return Number(r.value)>0;})});rowBatches(parent,carriers,4,opt,function(n,source){ranking(n,source,4,true);});
    }
    else if(kind==='mbti')mbti(parent,p,instance.module,opt);
    else if(kind==='partners')switchDataGroups(parent,opt,[['showVolume','聊得比较多',p],['showBalance','有来有往',input.balance]],function(n,source){rowBatches(n,source,4,opt,function(target,batch){connections(target,batch,'partners');});});
    else if(kind==='surge')surgeStory(parent,p,opt);
    else if(kind==='numeric'){if(list.length){var size=count(opt.exampleCount,1,4);rowBatches(parent,p,size,opt,function(n,source){quotes(n,source,size,true);});}else empty(parent,'当前没有展示的数字表达。');}
    else if(kind==='replies')switchDataGroups(parent,opt,[['showCounts','引用次数',p],['showReplyGraph','引用关系图',input.graph],['showMentionGraph','@ 关系图',input.mentions]],function(n,source,i){
      if(i){graph(n,source,opt);return;}
      var duo=E('div','rc-two-columns');[['发出引用',source],['收到引用',input.received]].forEach(function(r){var col=E('section');A(col,E('h3','',r[0]));rowBatches(col,r[1],5,opt,function(n,source){ranking(n,source,5,true);});A(duo,col);});A(n,duo);
    });
    else if(kind==='lengths')switchDataGroups(parent,opt,[['showAverage','平均字数',p],['showShort','极短消息',input.short],['showLong','长消息',input.long]],function(n,source,mode){rowBatches(n,source,6,opt,function(target,batch){speech(target,batch,mode);},rows(source).filter(function(r){return people.has(r.key);}));});
    else if(kind==='shared'){rowBatches(parent,p,4,opt,function(n,source){connections(n,source,'shared');});}
    else if(kind==='links'){var onlyCards=instance.source==='media.cards::main';switchContent(parent,onlyCards?['卡片来源']:input.cards?['链接来源','卡片来源']:['链接来源'],function(i,n){var source=i?input.cards:p;rowBatches(n,source,5,opt,linkStack,orderedSources(source));});}
    else if(kind==='faces'){
      var faceSource=input.faces||(instance.source==='face.top::main'?p:null);
      var faceFacts=(faceSource&&faceSource.facts)||{};
      var faceTitle=(faceSource&&faceSource.faceLabel)||faceFacts.faceLabel||'自带表情';
      var faceCollection=(faceSource&&faceSource.collection)||faceFacts.collection||'qq-faces';
      var groups=[
        {enabled:opt.showFaces!==false&&rows(faceSource).length>0,title:faceTitle,source:faceSource,size:count(opt.faceCount,1,3),collection:faceCollection},
        {enabled:opt.showEmoji!==false,title:'Emoji',source:input.emoji||(instance.source==='emoji.top::main'?p:null),size:count(opt.emojiCount,1,5),collection:''}
      ].filter(function(g){return g.enabled;});
      groups.forEach(function(g){g.items=U.limitItems(U.qualifiedItems(rows(g.source),opt.minimumValue),opt.displayLimit);g.pages=Math.ceil(g.items.length/g.size);});
      var pages=Math.max.apply(null,groups.map(function(g){return g.pages;}).concat([1])),index=0,controls=E('div','rc-tools rc-batch-tools rc-faces-batch'),read=E('span','rc-note');
      read.setAttribute('aria-live','polite');
      if(!groups.length)empty(parent,'本屏没有开启表情数据组。');
      function paint(){
        U.clear(parent);
        groups.forEach(function(g){var start=Math.min(index,Math.max(0,g.pages-1))*g.size;A(parent,E('h3','',g.title));faceWall(parent,withRows(g.source,g.items.slice(start,start+g.size)),g.size,g.collection);});
        read.textContent=(index+1)+' / '+pages;
        if(pages>1)A(parent,controls);
      }
      if(groups.length){A(controls,read,button('换一批',function(){index=(index+1)%pages;paint();controls.lastElementChild.focus({preventScroll:true});}));paint();}
    }
    else if(kind==='voice')voiceStory(parent,input,opt);
    else if(kind==='shares')sharesStory(parent,input,opt);
    else if(kind==='videofeed')videoFeedStory(parent,p,opt);
    else if(kind==='wallet')walletStory(parent,p,opt);
    else if(kind==='gatherings')gatheringsStory(parent,input,opt);
    else if(kind==='longreads' || kind==='oldreplies')records(parent,p,kind,opt);
    else if(denseDefinitions[kind])dense(parent,input,kind);
    else if(kind==='ending'){
      A(parent,E('p','rc-cover-edition','GROUP CHAT / RECAP'));
      var endAv=groupAvatar(group);
      if(endAv){var egh=E('div','rc-group-header');A(egh,endAv,E('h1','rc-group-name',group.name || '群聊'));A(parent,egh);}
      else A(parent,E('h1','rc-group-name',group.name || '群聊'));
      A(parent,E('p','rc-ending-range',(group.selectedRange || group.range || []).join(' — ')),E('strong','rc-ending-total',fmt(group.analyzedMessages)+' 条消息'));
      var wall=E('div','rc-ending-words');rows(input.cloud).slice(0,6).forEach(function(r){A(wall,E('span','',name(r)));});A(parent,wall);
      var stickerPics=rows(input.stickers).slice(0,3).filter(function(r){return r.imageUrl || (data.media.images || {})[r.md5 || r.key];});
      if(stickerPics.length){
        var pics=E('div','rc-ending-pics');stickerPics.forEach(function(r){image(pics,r,'常用表情包');});A(parent,pics);
      } else if(input.faces && rows(input.faces).length){
        var faceCol=(input.faces.collection)||(factsOf(input.faces).collection)||data.faceCollection||'qq-faces';
        var faceWrap=E('div','rc-ending-faces');
        rows(input.faces).slice(0,3).forEach(function(r){
          var u=faceAssetUrl(faceCol,r);
          if(u){var it=E('div','rc-ending-face'),im=E('img');im.src=u;im.alt=name(r);A(it,im,E('span','',name(r)));A(faceWrap,it);}
        });
        if(faceWrap.children.length)A(parent,faceWrap);
      }
      if(instance.options.subtitle)note(parent,instance.options.subtitle);
      var controls=E('div','rc-tools');A(controls,personalEnabled()?button('看看我的',function(){if(window.STANDARD_PERSONAL)window.STANDARD_PERSONAL.openSelf();}):null,button('回看',function(){stage.goTo(0);}));A(parent,controls);
      var poster=button(U.iconText('生成分享海报','up-right'),function(event){window.QQ_RECAP_POSTER.open(data,stage,null,event.currentTarget);},'rc-share-poster');poster.dataset.poster='open';A(parent,poster);
    }
  }
  function render(instance) {
    var kind=instance.module.replace(/^recap-/,''),box=E('article','rc-story rc-page-'+kind),opt=instance.options || {},input=instance.inputs || {};
    box.dataset.mod=instance.module;box.dataset.kind=kind;
    var head;
    if(kind!=='cover' && kind!=='ending'){
      head=E('header','rc-heading');
      var eyebrow=kind.indexOf('details-')===0?'更多数据 / DETAILS':'群聊 / RECAP';
      A(head,E('p','rc-eyebrow',eyebrow),E('h2','',opt.title));
      if(kind==='voices')A(head,E('span','rc-voice-kicker','TOP / '+String(count(opt.shownPeople,3,6)).padStart(2,'0')));
      A(box,head);
    }
    var content=E('div','rc-content');A(box,content);body(instance,kind,content);
    if(kind==='cover'){var ribbon=E('div','rc-cover-index');A(ribbon,E('span','','MESSAGES / PEOPLE / MEMES'),E('span','',String((data.group.selectedRange || [''])[0]).slice(0,4)));A(box,ribbon);}
    var copy=instance.copy,copyTexts=copy && (copy.texts || {})[''] || {};
    var designed=!!head && kind!=='voices' && kind.indexOf('details-')!==0;
    // A manual page description takes precedence. The theme default can be replaced by generated copy.
    var subtitleSpec=stage.manifest.modules[instance.module].options?.subtitle;
    var useCopy=opt.subtitle===subtitleSpec?.default && !!copyTexts.observation;
    var subtitle=useCopy?copyTexts.observation:opt.subtitle;
    if(content.dataset.stickerCounts){
      if(opt.title===stage.manifest.modules[instance.module].options?.title?.default)head.querySelector('h2').textContent='表情包使用排行';
      if(!useCopy && opt.subtitle===subtitleSpec?.default)subtitle='看看最常用的表情包，有多少人发过。';
    }
    if(head && subtitle){
      var cls=kind==='voices'?'rc-observation rc-voice-copy':designed?'rc-story-copy':'rc-subtitle';
      var para=E('p',cls,subtitle);
      if(useCopy)para.dataset.copySlot='observation';
      A(head,para);
    }
    if(copy)Object.keys(copy.slots || {}).forEach(function(key){
      if((designed || kind==='voices') && key==='observation')return;
      if(copyTexts[key]){
        var para=E('p','rc-observation',copyTexts[key]);
        para.dataset.copySlot=key;
        A(box,para);
      }
    });
    if(designed){
      box.classList.add('rc-designed');
      var aliases={newcomers:'life.newcomers::people',forward:'social.forward::main',inventory:opt.showKinds!==false?instance.source:'',names:instance.source,habits:instance.source,rhythm:input.night?'time.night::main':'',memes:'meme.hot::personal',actions:'social.interactSent::main',calendar:'cmp.stability::main',numeric:'meme.numeric::personal',replies:opt.showCounts!==false?instance.source:'',lengths:opt.showAverage!==false?instance.source:'',longreads:'msg.flood::main',voice:rows(input.duration).length?'media.voiceLength::main':'media.voice::main',shares:rows(input.miniApp).length?'share.miniApp::personal':'share.article::personal',videofeed:'share.videoFeed::personal',wallet:'play.wallet::main',gatherings:rows(input.solitaire).length?'play.solitaire::main':'media.call::main'};
      var personalSource=aliases[kind];if(personalEnabled() && personalSource && ((data.reader||{}).outputs || {})[personalSource]){var band=E('section','rc-reader-band');window.STANDARD_PERSONAL.attach(band,personalSource,{label:kind==='rhythm'?'我的夜间发言':'我的这一项',showName:true,prompt:'找到我，看看我的这一项',find:findSelf});A(band,button('换个人',findSelf,'rc-self-change'));A(box,band);}
    }
    if(kind.indexOf('details-')!==0)box.querySelectorAll('.rc-rank-value,.rc-pair-value,.rc-record-number,.rc-shelf-value,.rc-speech-value,.rc-browser-count,.rc-calendar-value,.rc-ending-total,.rc-podium strong,.rc-share-count,.rc-reel-count,.rc-wallet-hero strong,.rc-gathering-hero strong').forEach(styleValue);
    return box;
  }
  function styleValue(n){if(n.querySelector('small'))return;var match=n.textContent.match(/^([\d,.]+)(.*)$/);if(match && match[2]){n.textContent=match[1];A(n,E('small','rc-value-unit',match[2]));}}
  function contents(index,trigger){
    var d=dialog('回看哪一屏？'),list=E('div','rc-index-list'),current;
    d.classList.add('rc-index-dialog');d.setAttribute('aria-label','回顾目录');
    stage.layout.scenes.forEach(function(s,i){var page=document.getElementById('deck').children[i],heading=page&&page.querySelector('.rc-heading h2,.rc-group-name,.module-head h2'),label=heading?heading.textContent.replace(/\s+/g,' '):((stage.manifest.groups||{})[s.group]||{}).name||'群聊回顾';if(page&&page.querySelector('.rc-page-cover'))label='开场 · 群聊 Recap';if(page&&page.querySelector('.rc-page-ending'))label='收尾 · 群聊 Recap';var row=button('',function(){d.close();window.QQ_RECAP_MOTION.goTo(stage,i);},'rc-index-row');A(row,E('span','rc-index-number',s.no),E('span','rc-index-title',label));if(i===index){row.setAttribute('aria-current','page');A(row,E('span','rc-index-here','当前'));current=row;}A(list,row);});
    A(d,button(U.iconText('生成数据海报','up-right'),function(){d.close();window.QQ_RECAP_POSTER.open(data,stage,null,trigger);},'rc-index-share'),list);trigger.setAttribute('aria-expanded','true');d.addEventListener('close',function(){trigger.setAttribute('aria-expanded','false');dialogs=dialogs.filter(function(n){return n!==d;});d.remove();});d.showModal();if(current)list.scrollTop=current.offsetTop-list.clientHeight/2+current.offsetHeight/2;
  }
  function scene(scene,draw) {
    var page=E('section','sc recap-sc');page.dataset.scene=scene.id;page.dataset.group=scene.group;page.dataset.gb=scene.groupBoundary;page.dataset.m=scene.motion.css;page.dataset.tier=scene.tier;
    page.dataset.entrance='pending';
    var top=E('div','rc-page-top');A(top,E('span','',data.group.name || '群聊'),personalEnabled()?button(U.iconText('看自己的 Recap','up-right'),function(){window.STANDARD_PERSONAL.openSelf();},'rc-self-open'):null,String(scene.no).padStart(2,'0')==='01'&&data.personalLayout?.scenes.length?window.STANDARD_PERSONAL.memberEntry():null,E('span','',scene.no));A(page,top);scene.modules.forEach(function(instance){if(instance.module)A(page,draw(instance));});
    var foot=E('footer','rc-page-foot');var index=Number(scene.index),total=stage.layout.scenes.length,entry=button('',function(){contents(index,entry);},'rc-index-open'),mark=E('span','rc-index-mark');mark.setAttribute('aria-hidden','true');entry.setAttribute('aria-label','打开回顾目录，当前第 '+scene.no+' 屏，共 '+total+' 屏');entry.setAttribute('aria-haspopup','dialog');entry.setAttribute('aria-expanded','false');entry.title='打开回顾目录';A(entry,mark,E('span','',scene.no+' / '+String(total).padStart(2,'0')));A(foot,entry);var progress=E('span','rc-progress'),fill=E('i');fill.style.width=(index+1)/total*100+'%';A(progress,fill);A(foot,progress);
    if(index===0 && stage.layout.scenes.some(function(s){return s.modules.some(function(m){return m.module==='recap-ending';});})){
      A(foot,button('群聊海报',function(event){window.QQ_RECAP_POSTER.open(data,stage,null,event.currentTarget);},'rc-text-button rc-cover-poster'));
    }
    if(index>0)A(foot,button(U.iconText('上一页','up',true),function(){window.QQ_RECAP_MOTION.goTo(stage,index-1);},'rc-text-button'));
    if(index+1<total)A(foot,button(U.iconText('下一页','down'),function(){window.QQ_RECAP_MOTION.goTo(stage,index+1);},'rc-text-button'));A(page,foot);return page;
  }
  function init(snapshot,theme,theStage) {if(data && data.analysisId!==snapshot.analysisId)states.clear();data=snapshot;stage=theStage;people=new Map((data.roster || []).map(function(r){return [r.pid,r];}));
    if(window.QQ_RECAP_MOTION)cleanup.push(window.QQ_RECAP_MOTION.paging(stage));
    var keydown=function(e){if(document.body.classList.contains('personal-route') || document.querySelector('dialog[open]') || e.target.closest('input,select,textarea,button,summary') || e.ctrlKey || e.metaKey || e.altKey)return;var delta=['ArrowDown','ArrowRight','PageDown',' '].includes(e.key)?1:['ArrowUp','ArrowLeft','PageUp'].includes(e.key)?-1:0;if(delta){e.preventDefault();window.QQ_RECAP_MOTION.goTo(stage,stage.current()+delta);}};window.addEventListener('keydown',keydown);cleanup.push(function(){window.removeEventListener('keydown',keydown);});
  }
  function reveal(root){if(window.matchMedia('(prefers-reduced-motion: reduce)').matches)return;root.animate([{opacity:0,transform:'translateY(10px)'},{opacity:1,transform:'translateY(0)'}],{duration:500,easing:'cubic-bezier(.16,1,.3,1)'});}
  function hasFlight(node){return node.matches('[data-recap-flight]')||!!node.querySelector('[data-recap-flight]');}
  function enter(page) {
    if(!page || !page.classList.contains('recap-sc'))return;
    if(document.documentElement.dataset.editorMotion==='static'){page.dataset.entrance='ready';return;}
    if(window.matchMedia('(prefers-reduced-motion: reduce)').matches){page.dataset.entrance='ready';return;}
    page.getAnimations({subtree:true}).forEach(function(a){if(a instanceof CSSAnimation || a.effect && a.effect.target && a.effect.target.closest('.rc-flight-layer'))return;a.cancel();});
    var content=page.querySelector('.rc-content');if(content&&!hasFlight(content))content.animate([{opacity:0},{opacity:1}],{duration:500,fill:'both'});
    var first=!animated.has(page);animated.add(page);var head=page.querySelector('.rc-heading,.rc-group-name');
    if(page.querySelector('.rc-voice-podium')){
      page.querySelectorAll('.rc-voice-lane').forEach(function(n){var rank=Number(n.dataset.rank),delay=180+(3-rank)*230,pedestal=n.querySelector('.rc-voice-pedestal'),person=n.querySelector('.rc-voice-person');pedestal.animate([{transform:'scaleY(0)'},{transform:'scaleY(1)'}],{duration:1050,delay:delay,easing:'cubic-bezier(.16,1,.3,1)',fill:'both'});if(!hasFlight(person))person.animate([{opacity:0,transform:'translateY(65px) scale(.7)'},{opacity:1,transform:'translateY(-8px) scale(1.05)',offset:.72},{opacity:1,transform:'translateY(0) scale(1)'}],{duration:1000,delay:delay+80,easing:'cubic-bezier(.16,1,.3,1)',fill:'both'});});
      page.querySelectorAll('.rc-voice-runner').forEach(function(n,i){if(!hasFlight(n))n.animate([{opacity:0,transform:'translateY(20px)'},{opacity:1,transform:'translateY(0)'}],{duration:650,delay:1000+i*100,easing:'cubic-bezier(.16,1,.3,1)',fill:'both'});});
      page.querySelectorAll('.rc-voice-number').forEach(function(n){var target=Number(n.dataset.target),start=performance.now(),raf;function count(t){var v=Math.max(0,Math.min(1,(t-start-150)/1600));n.textContent=fmt(Math.round(target*(1-Math.pow(1-v,3))));if(v<1)raf=requestAnimationFrame(count);}raf=requestAnimationFrame(count);cleanup.push(function(){cancelAnimationFrame(raf);});});
    }
    var word=page.querySelector('.rc-cover-recap');if(word)word.animate([{opacity:0,transform:'translateY(35px)',clipPath:'inset(100% 0 0 0)'},{opacity:1,transform:'translateY(0)',clipPath:'inset(0 0 0 0)'}],{duration:1000,delay:100,easing:'cubic-bezier(.16,1,.3,1)',fill:'both'});
    if(head&&!hasFlight(head))head.animate([{opacity:0,transform:'translateY(22px)'},{opacity:1,transform:'translateY(0)'}],{duration:650,easing:'cubic-bezier(.16,1,.3,1)',fill:'both'});
    var objects=page.querySelectorAll('.rc-rank-row,.rc-stickers figure,.rc-sticker-text-row,.rc-language-item,.rc-repeat,.rc-quote,.rc-pair,.rc-source,.rc-dense-module,.rc-avatar-lane,.rc-face-item,.rc-record,.rc-shelf,.rc-speech-card,.rc-connection,.rc-browser-card,.rc-surge,.rc-voice-hero,.rc-voice-bar-row,.rc-share-card,.rc-reel-card,.rc-wallet-hero,.rc-wallet-row,.rc-gathering-hero,.rc-call-row');
    Array.from(objects).forEach(function(n,i){if(hasFlight(n))return;var transform=getComputedStyle(n).transform,base=transform==='none'?'':transform;n.animate([{opacity:0,transform:'translateY(20px) '+base},{opacity:1,transform:'translateY(0) '+base}],{duration:650,delay:90+Math.min(i,8)*65,easing:'cubic-bezier(.16,1,.3,1)',fill:'both'});});
    page.querySelectorAll('.rc-track span,.rc-voice-wave-fill,.rc-wallet-bar').forEach(function(n,i){n.animate([{transform:'scaleX(0)'},{transform:'scaleX(1)'}],{duration:850,delay:150+i*65,easing:'cubic-bezier(.2,.75,.2,1)',fill:'both'});n.style.transformOrigin='left';});
    page.querySelectorAll('.rc-hour>span,.rc-mini-series span').forEach(function(n,i){n.animate([{transform:'scaleY(.03)'},{transform:'scaleY(1)'}],{duration:750,delay:100+i*18,easing:'cubic-bezier(.16,1,.3,1)',fill:'both'});n.style.transformOrigin='bottom';});
    page.querySelectorAll('.rc-line-chart path').forEach(function(n){var length=n.getTotalLength();n.animate([{strokeDasharray:length,strokeDashoffset:length},{strokeDasharray:length,strokeDashoffset:0}],{duration:1300,easing:'cubic-bezier(.4,0,.2,1)',fill:'both'});});
    if(first){var n=page.querySelector('.rc-volume'),target=n?Number(n.textContent.replace(/[^0-9.]/g,'')):0;if(n && typeof target==='number'){n.textContent='0';var start=performance.now(),raf;function tick(t){var ratio=Math.min(1,(t-start)/1100),v=Math.round(target*(1-Math.pow(1-ratio,3)));n.textContent=fmt(v);if(ratio<1)raf=requestAnimationFrame(tick);}raf=requestAnimationFrame(tick);cleanup.push(function(){cancelAnimationFrame(raf);});}}
    page.querySelectorAll('.rc-clock line').forEach(function(n,i){n.animate([{opacity:0,transform:'scale(.72)'},{opacity:1,transform:'scale(1)'}],{duration:900,delay:i*18,easing:'cubic-bezier(.16,1,.3,1)',fill:'both'});});
    page.querySelectorAll('.rc-word').forEach(function(n,i){if(!hasFlight(n))n.animate([{opacity:0,transform:'translateY(14px) scale(.94)'},{opacity:1,transform:'translateY(0) scale(1)'}],{duration:600,delay:(i%12)*35,easing:'cubic-bezier(.16,1,.3,1)',fill:'both'});});
    // Reveal only after every delayed entrance owns its first frame.
    page.dataset.entrance='ready';
  }
  function destroy(){if(window.QQ_RECAP_POSTER)window.QQ_RECAP_POSTER.destroy();if(window.QQ_RECAP_MOTION)window.QQ_RECAP_MOTION.reset();dialogs.forEach(function(d){d.remove();});dialogs=[];cleanup.forEach(function(fn){fn();});cleanup=[];}
  window.QQ_RECAP={init:init,render:render,scene:scene,destroy:destroy,enter:enter,mbtiLegend:mbtiLegend};
})();
