/* Curated group Recap. All values and classifications come from declared views. */
(function () {
  'use strict';
  var U = window.QQ_UTIL, E = U.el, A = U.add, data, stage, people = new Map();
  var states = new Map(), dialogs = [], cleanup = [], animated = new WeakSet();
  function personalEnabled(){return !((data.privacy||{}).hide||[]).includes('personal_entry');}
  function text(v) { return U.s(v); }
  function fmt(v) { return typeof v === 'number' ? v.toLocaleString('zh-CN', {maximumFractionDigits:1}) : text(v); }
  function pct(v) { return fmt(v * 100) + '%'; }
  function valid(r) { return r && (!r.state || r.state === 'ok'); }
  function rows(p) { return p ? (p.rows || p.pairs || p.words || p.bins || p.records || p.cells || p.points || p.checks || []).filter(valid) : []; }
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
  function voices(parent,p){
    var list=rows(p).filter(function(r){return people.has(r.key);}).slice(0,6);
    if(list.length<3){ranking(parent,p,6);return;}
    var podium=E('div','rc-voice-podium'),places=[1,0,2],max=Math.max.apply(null,list.map(function(r){return r.value;}));
    podium.setAttribute('aria-label','发言量前三名');
    places.forEach(function(index){var r=list[index],lane=E('article','rc-voice-lane rc-voice-place-'+(index+1)),person=E('div','rc-voice-person'),pedestal=E('div','rc-voice-pedestal');lane.dataset.rank=r.rank || index+1;pedestal.style.setProperty('--voice-rise',(40+r.value/max*30)+'cqw');
      A(person,avatar(r.key,r.name),E('span','rc-name',name(r)));var number=E('strong','rc-voice-number',fmt(r.value));number.dataset.target=r.value;A(pedestal,E('span','rc-voice-place',String(r.rank || index+1).padStart(2,'0')),number,E('span','rc-voice-unit','条消息'));A(lane,person,pedestal);A(podium,lane);
    });
    A(parent,podium);var rest=E('div','rc-voice-rest');rest.setAttribute('aria-label','第四到第六名');list.slice(3).forEach(function(r,i){var it=E('article','rc-voice-runner');it.dataset.rank=i+4;A(it,E('span','rc-voice-runner-rank',String(r.rank || i+4).padStart(2,'0')),avatar(r.key,r.name),E('span','rc-name',name(r)));var number=E('strong','rc-voice-number',fmt(r.value));number.dataset.target=r.value;A(it,number,E('span','rc-voice-unit','条消息'));A(rest,it);});A(parent,rest);
    var self=E('section','rc-voice-self');self.hidden=!personalEnabled();self.setAttribute('aria-label','我的发言位置');
    if(personalEnabled()&&window.STANDARD_PERSONAL)window.STANDARD_PERSONAL.attach(self,'msg.count::main',{label:'我的位置',showName:true,prompt:'找到我，看看我的位置 ↗',find:findSelf});
    A(self,button('换个人',findSelf,'rc-self-change'));A(parent,self);
    var controls=E('div','rc-voice-controls');A(controls,button('完整发言榜 ↗',function(){var d=dialog('完整发言榜');ranking(d,p,rows(p).length,true);d.showModal();},'rc-text-button'));A(parent,controls);
  }
  function facts(parent,p,limit) {
    var list=rows(p);if(!list.length && p && p.value!==undefined)list=[p];
    var grid=E('div','rc-facts');list.slice(0,limit || 4).forEach(function(r){var item=E('div','rc-fact');A(item,E('span','',name(r)),E('strong','',value(r)));A(grid,item);});A(parent,grid);
  }
  function pairs(parent,p,limit,compact) {
    var list=rows(p),grid=E('div','rc-pairs'+(compact?' rc-compact':''));
    if(!list.length){empty(parent);return;}
    list.slice(0,limit || 4).forEach(function(r){var row=E('div','rc-pair'),a=r.a || r.from,b=r.b || r.to;
      var duo=E('div','rc-duo');portrait(duo,a,r.a_name || r.fromName);A(duo,E('span','rc-arrow','↔'));portrait(duo,b,r.b_name || r.toName);A(row,duo,E('strong','rc-pair-value',value(r)));
      if(r.forward!==undefined && r.backward!==undefined)note(row,fmt(r.forward)+' / '+fmt(r.backward)+' 次');A(grid,row);});A(parent,grid);
  }
  function tabs(parent, choices, onChange, initial) {
    var root=E('div','rc-tabs'),current=initial || 0;
    choices.forEach(function(label,i){var b=button(label,function(){current=i;paint();onChange(i);});b.setAttribute('aria-pressed',String(i===current));A(root,b);});
    function paint(){Array.from(root.children).forEach(function(b,i){b.setAttribute('aria-pressed',String(i===current));});}A(parent,root);return root;
  }
  function switchContent(parent, choices, render) { var content=E('div','rc-switch-body');tabs(parent,choices,function(i){U.clear(content);render(i,content);if(!parent.closest('.rc-dense-module'))content.querySelectorAll('.rc-rank-value,.rc-pair-value').forEach(styleValue);reveal(content);});A(parent,content);render(0,content); }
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
  function faceWall(parent,p,limit) { var wall=E('div','rc-face-wall');rows(p).slice(0,limit || 5).forEach(function(r){var block=E('div','rc-face-item'),label=text(r.glyph || r.label || r.word || r.key),glyph=E('strong','rc-glyph',label),path=(window.STANDARD_FACE_ASSETS || {})[label.replace(/^\//,'')],url=path && (window.__REPORT_ASSETS__ || {})[path];if(url){glyph.textContent='';var img=E('img','rc-qq-face');img.src=url;img.alt=label;A(glyph,img);}A(block,glyph,E('span','',value(r)));A(wall,block);});A(parent,wall); }
  function quotes(parent,p,limit,numeric) {
    rows(p).slice(0,limit || 4).forEach(function(r){var item=E('article','rc-quote'+(numeric?' rc-number-quote':'')),str=r.text || r.label || r.word || r.key;
      var quotation=E('blockquote','',text(str));quotation.dataset.recapKey='word:'+text(str);quotation.dataset.fullText=text(str);A(item,quotation,E('div','rc-quote-meta',value(r)+(typeof r.senders==='number'?' · '+fmt(r.senders)+' 人用过':'')));
      if(text(str).length>24)A(item,button('展开原话',function(){var d=dialog('原话');A(d,E('blockquote','',text(str)));d.showModal();},'rc-text-button'));
      if(numeric && r.samples && r.samples.length)A(item,button('查看例句',function(){var d=dialog(text(str)+' · 例句');r.samples.forEach(function(sample){A(d,E('blockquote','',sample));});d.showModal();},'rc-text-button'));A(parent,item);});
  }
  function multiCards(parent,p,kind) {
    var list=rows(p).filter(function(r){return kind==='names' ? r.eligible!==false && r.names && r.names.length>1 : r.words && r.words.length;}),index=0,hidden=kind==='habits';
    if(!list.length){empty(parent,'这段记录里，暂时没有足够的'+(kind==='names'?'名字':'代表词')+'。');return;}
    var controls=E('div','rc-tools'),wall=E('div','rc-language-grid');
    function paint(){U.clear(wall);list.slice(index,index+6).forEach(function(r){var item=E('article','rc-language-item'),who=E('div','rc-language-who');A(who,hidden?E('span','rc-avatar rc-concealed-avatar','?'):avatar(r.key,r.name),E('span','rc-name',hidden?'身份已遮住':name(r)));A(item,who);
      var words=E('div','rc-language-words');(kind==='names'?r.names.slice(0,6):r.words.slice(0,2)).forEach(function(w){var token=E('span','',text(w));token.dataset.recapKey='word:'+text(w);token.title=text(w);if(kind!=='names'){var d=(r.wordDetails || []).find(function(v){return v.word===w;});if(d)A(token,E('small','',fmt(d.count)+' 次'));}A(words,token);});A(item,words);var full=button(kind==='names'?'全部 '+r.names.length+' 个名字 ↗':'查看名片',function(){var d=dialog(hidden?'这些代表词':name(r));(kind==='names'?r.names:r.words).forEach(function(w){A(d,E('blockquote','',text(w)));});d.showModal();},'rc-card-detail');A(item,full);A(wall,item);});}
    if(list.length>6)A(controls,button('换一批',function(){index=index+6>=list.length?0:index+6;paint();reveal(wall);}));
    if(kind==='habits')A(controls,button('遮住 / 揭晓名字',function(){hidden=!hidden;paint();}));A(parent,controls,wall);paint();note(parent,kind==='names'?'记录里出现过的名字，不表示改名的时间顺序。':'个人常用词受分词与样本影响；相同词可以出现在不同成员名片上。');
  }
  function hourChart(parent,p) {
    var list=rows(p),max=Math.max.apply(null,list.map(function(r){return r.value;}).concat([1])),chart=E('div','rc-hours'),read=E('p','rc-chart-readout');read.setAttribute('aria-live','polite');
    list.forEach(function(r,i){var b=button('',function(){read.textContent=(r.label || String(r.x || r.key)+' 时')+' · '+value(r);},'rc-hour');b.setAttribute('aria-label',i+' 时，'+value(r));var bar=E('span');bar.style.height=(r.value/max*90+2)+'%';A(b,bar,E('small','',i%4===0?String(i):''));A(chart,b);});A(parent,chart,read);read.textContent='点选时段查看消息量';
  }
  function graph(parent,p) {
    if(!p || !p.nodes || !p.nodes.length){empty(parent);return;}
    var search=E('select','rc-select');search.setAttribute('aria-label','选择成员查看局部互动图');p.nodes.forEach(function(r){var o=E('option','',r.name || r.label);o.value=r.id || r.key;A(search,o);});var host=E('div','rc-network'),read=E('p','rc-note');A(parent,search,host,read);
    function draw(){U.clear(host);var id=search.value,edges=p.edges.filter(function(e){return e.source===id || e.target===id;}).sort(function(a,b){return b.value-a.value;}).slice(0,12),ids=Array.from(new Set([id].concat(edges.map(function(e){return e.source===id?e.target:e.source;})))),ns='http://www.w3.org/2000/svg',svg=document.createElementNS(ns,'svg');svg.setAttribute('viewBox','0 0 400 400');svg.setAttribute('role','img');svg.setAttribute('aria-label','所选成员与最多 12 位对象的互动；距离仅用于排版');
      var coords=new Map();ids.forEach(function(pid,i){var theta=((i-1)/Math.max(1,ids.length-1))*Math.PI*2-Math.PI/2;coords.set(pid,i===0?{x:200,y:200}:{x:200+Math.cos(theta)*145,y:200+Math.sin(theta)*145});});
      edges.forEach(function(e){var a=coords.get(e.source),b=coords.get(e.target);if(!a||!b)return;var line=document.createElementNS(ns,'line');['x1','y1','x2','y2'].forEach(function(k,i){line.setAttribute(k,String([a.x,a.y,b.x,b.y][i]));});line.setAttribute('stroke','currentColor');line.setAttribute('stroke-opacity','.2');A(svg,line);});A(host,svg);
      ids.forEach(function(pid){var c=coords.get(pid),who=E('div','rc-network-person');who.style.left=c.x/4+'%';who.style.top=c.y/4+'%';A(who,avatar(pid),E('span','',member(pid).name));A(host,who);});read.textContent='只显示选中成员的直接互动 · 布局距离不表示关系亲疏';}
    search.onchange=draw;draw();A(parent,button('查看互动明细 ↗',function(){var d=dialog('互动明细');p.edges.filter(function(e){return e.source===search.value || e.target===search.value;}).sort(function(a,b){return b.value-a.value;}).forEach(function(e){A(d,E('p','rc-note',member(e.source).name+' → '+member(e.target).name+' · '+fmt(e.value)+' 次'));});d.showModal();},'rc-text-button'));
  }
  function mbtiLegend(type){
    var content=E('div','rc-mbti-legend');
    note(content,'四个位置依次是 E/I、S/N、T/F、J/P。常见 MBTI 词义如下；本项目只借用字母，不测量真实人格。');
    [['E / I','外向 Extraversion / 内向 Introversion','本报告：回复与 @ 相对消息量，较高为 E，较低为 I。'],['S / N','实感 Sensing / 直觉 Intuition','本报告：长消息占比，较高为 S，较低为 N。'],['T / F','思考 Thinking / 情感 Feeling','本报告：图片与表情相对消息量，较高为 T，较低为 F。'],['J / P','判断 Judging / 感知 Perceiving','本报告：活跃日占比，较高为 J，较低为 P。']].forEach(function(row){var block=E('section');A(block,E('h3','',row[0]),E('p','',row[1]),E('p','',row[2]));A(content,block);});
    if(type)note(content,type+' 是上述四个位置各取一个字母；结果仅描述这段群聊数据。');
    note(content,'分类按有效样本的群内中位数分界，等于分界值归入较高一侧；不能由长文、发图或活跃天数推断心理特征。');
    return content;
  }
  function mbti(parent,p,key) {
    var eligible=rows(p).filter(function(r){return r.axes && r.type;}),maps=p.behaviorMaps || [];if(eligible.length<4 || maps.length!==2){empty(parent,'至少需要 4 位样本充分的成员，才能展示行为象限。');return;}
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
    function paintDetail(){U.clear(detail);var r=eligible.find(function(v){return v.key===state.pinned;});if(!r){note(detail,'点头像看四轴读数；选中的成员会保留在下一批。');return;}var h=E('div','rc-map-person');A(h,avatar(r.key,r.name),E('strong','',name(r)),E('span','rc-type',r.type));A(detail,h);note(detail,'互动 '+pct(r.axes.EI)+' · 长消息 '+pct(r.axes.SN)+' · 图片表情 '+pct(r.axes.TF)+' · 活跃日 '+pct(r.axes.JP));note(detail,fmt(r.messageCount)+' 条消息'+(r.edge?' · 接近分界':''));}
    function paint(){var plane=maps[state.plane];count.textContent='本批 '+state.batch.length+' / 全体 '+eligible.length+' 人';ylabel.textContent=plane.yLabel+' ↑';U.clear(xlabels);A(xlabels,E('span','','0'),E('span','',plane.xLabel+' → '+pct(plane.xMax)));
      var old=new Map(Array.from(map.querySelectorAll('.rc-dot')).map(function(n){return [n.dataset.pids,n];}));Array.from(map.children).filter(function(n){return !n.classList.contains('rc-dot');}).forEach(function(n){n.remove();});
      var horizontal=E('div','rc-map-divider rc-horizontal'),vertical=E('div','rc-map-divider rc-vertical');horizontal.style.top=(8+(1-plane.ySplit)*84)+'%';vertical.style.left=(8+plane.xSplit*84)+'%';A(map,horizontal,vertical);var names=state.plane===0?['长句多 · 互动少','长句多 · 互动多','长句少 · 互动少','长句少 · 互动多']:['活跃多 · 图片少','活跃多 · 图片多','活跃少 · 图片少','活跃少 · 图片多'];names.forEach(function(label,i){A(map,E('span','rc-quadrant rc-q'+i,label));});
      var points=plane.points.filter(function(v){return state.batch.includes(v.key);}),groups=[],width=map.clientWidth || 320,height=map.clientHeight || 270;
      points.forEach(function(point){var near=groups.find(function(g){return Math.abs(g.point.x-point.x)*width*.84<54 && Math.abs(g.point.y-point.y)*height*.84<58;});if(near)near.ids.push(point.key);else groups.push({point:point,ids:[point.key]});});
      var keep=new Set();groups.forEach(function(g){var id=g.ids.join('|'),n=old.get(id);if(!n){n=button('',function(){select(g.ids[0]);if(g.ids.length>1){var d=dialog('同一位置附近的成员');g.ids.forEach(function(pid){var b=button(member(pid).name,function(){select(pid);d.close();});A(d,b);});d.showModal();}},'rc-dot');n.dataset.pids=id;var who=member(g.ids[0]);A(n,avatar(who.pid,who.name,false),E('span','',who.name));if(g.ids.length>1)A(n,E('small','rc-cluster','+'+(g.ids.length-1)));A(map,n);if(!window.matchMedia('(prefers-reduced-motion: reduce)').matches)n.animate([{opacity:0,scale:'.55'},{opacity:1,scale:'1'}],{duration:650,easing:'cubic-bezier(.16,1,.3,1)'});}n.style.left=(8+g.point.x*84)+'%';n.style.top=(8+(1-g.point.y)*84)+'%';n.setAttribute('aria-label',g.ids.map(function(pid){return member(pid).name;}).join('、'));n.setAttribute('aria-pressed',String(g.ids.includes(state.pinned)));keep.add(id);});old.forEach(function(n,k){if(!keep.has(k))n.remove();});paintDetail();
    }
    paint();A(parent,button('怎么看这张图 ↗',function(){var d=dialog('群聊 MBTI · 图例');A(d,mbtiLegend());note(d,'两轴都以全群中位数分界，两侧分别缩放；坐标来自实际行为读数。头像位置接近时合并，点击可展开。');note(d,'换一批会保留已选成员，也可以直接从名单里找人。');d.showModal();},'rc-text-button'));
    var resize=new ResizeObserver(paint);resize.observe(map);cleanup.push(function(){resize.disconnect();});
  }
  function records(parent,p,kind) {
    var all=p.records || (p.text?[p]:[]),used=new Set(),list=[];
    all.forEach(function(r){var id=kind==='longreads'?r.pid:(r.sourcePid || '')+'|'+r.pid;if(!used.has(id)){used.add(id);list.push(r);}});
    list.slice(0,3).forEach(function(r){var item=E('article','rc-record');item.dataset.recordIndex=String(list.indexOf(r)+1).padStart(2,'0');var who=E('div','rc-record-who');portrait(who,r.pid);if(kind==='oldreplies' && r.sourcePid){A(who,E('span','rc-arrow','↩'));portrait(who,r.sourcePid);}A(item,who,E('strong','rc-record-number',fmt(r.value)+(kind==='oldreplies'?' 天':' 字')),E('p','rc-note',date(r.ts)+(r.end_ts?' → '+date(r.end_ts):'')));
      var excerpt=text(r.text || r.sample);if(excerpt){A(item,E('blockquote','',excerpt.slice(0,90)+(excerpt.length>90?'…':'')));if(excerpt.length>44){A(item,button('展开记录'+(r.truncated?'摘录':''),function(){var d=dialog('消息记录');A(d,E('blockquote','',excerpt));d.showModal();},'rc-text-button'));}}A(parent,item);});
    if(!list.length)empty(parent);note(parent,kind==='longreads'?'不同作者的长消息选集，非全群长度 Top 3。':'按可核验引用统计；每组保留双方作者与日期。');
  }
  var denseDefinitions={
    'details-language':[['recall','撤回次数'],['punctOnly','纯标点消息'],['repeatInMsg','单条内重复'],['kaomoji','颜文字'],['punct','标点密度'],['particle','语气词'],['weekend','周末发言份额差']],
    'details-social':[['selfReply','回复自己'],['chain','连续回复同一人'],['atSent','@ 的往来'],['repeatFaction','一起复读'],['cited','被引用率'],['tendency','引用回复占比'],['forward','合并转发']],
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
    });A(parent,grid);if(!count)empty(parent);note(parent,'只显示有可用结果的项目；点「详情」看完整读数与统计口径。');
  }
  function shelves(parent,p){
    var list=rows(p).filter(function(r){return people.has(r.key);}),wall=E('div','rc-shelves');
    list.slice(0,6).forEach(function(r,i){var card=E('article','rc-shelf');card.style.setProperty('--shelf-fill',Math.max(8,Math.min(100,r.value/Math.max(1,list[0].value)*100))+'%');A(card,E('span','rc-shelf-index',String(r.rank || i+1).padStart(2,'0')),avatar(r.key,r.name),E('span','rc-name',name(r)),E('strong','rc-shelf-value',value(r)));A(wall,card);});A(parent,wall);
    if(!list.length)empty(parent);else A(parent,button('查看完整库存榜 ↗',function(){var d=dialog('表情包使用');ranking(d,p,list.length,true);d.showModal();},'rc-text-button'));
  }
  function speech(parent,p,mode){
    var wall=E('div','rc-speech-wall');rows(p).filter(function(r){return people.has(r.key);}).slice(0,6).forEach(function(r,i){var card=E('article','rc-speech-card'),bubble=E('div','rc-speech-bubble');A(bubble,E('span','rc-note',mode===0?'平均每条':mode===1?'极短消息':'长消息'),E('strong','rc-speech-value',value(r)));A(card,bubble);portrait(card,r.key,r.name);A(wall,card);});A(parent,wall);
  }
  function connections(parent,p,kind){
    var wall=E('div','rc-connections rc-connections-'+kind);rows(p).slice(0,4).forEach(function(r,i){var item=E('article','rc-connection'),duo=E('div','rc-connection-duo'),a=r.a || r.from,b=r.b || r.to;
      A(duo,avatar(a,r.a_name || r.fromName),E('span','rc-connection-link',kind==='actions'?'＋':'↔'),avatar(b,r.b_name || r.toName));A(item,E('span','rc-connection-index',String(r.rank || i+1).padStart(2,'0')),duo);
      var names=E('div','rc-connection-names');A(names,E('span','',r.a_name || r.fromName || member(a).name),E('span','',r.b_name || r.toName || member(b).name));var reading=r.balance!==undefined?pct(r.balance):value(r);A(item,names,E('strong','rc-pair-value',reading));if(r.forward!==undefined)note(item,fmt(r.forward)+' / '+fmt(r.backward)+' 次');A(wall,item);
    });A(parent,wall);
  }
  function orderedSources(p){return rows(p).slice().sort(function(a,b){function other(r){return r.key==='other'||/^其他(?:来源|网站|卡片)?$/.test(name(r));}return Number(other(a))-Number(other(b));});}
  function linkStack(parent,p){
    var wall=E('div','rc-browser-stack');orderedSources(p).slice(0,5).forEach(function(r,i){var it=E('article','rc-browser-card'),bar=E('div','rc-browser-bar');A(bar,E('span','','● ● ●'),E('span','','SHARED / '+String(i+1).padStart(2,'0')));A(it,bar,E('strong','rc-browser-domain',name(r)),E('span','rc-browser-count',value(r)));A(wall,it);});A(parent,wall);A(parent,button('查看全部来源 ↗',function(){var d=dialog('分享来源');orderedSources(p).forEach(function(r){var q=E('p','rc-note',name(r)+' · '+value(r));A(d,q);});d.showModal();},'rc-text-button'));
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
    var list=rows(p),pool=list.slice(0,options.visibleCount || 24),available=pool.filter(function(r){return r.imageUrl || (((data.media || {}).images || {})[r.md5 || r.key]);}),show=available.length>=6?available:pool,wall=E('div','rc-stickers'),tools=E('div','rc-tools'),read=E('span','rc-note'),cursor=0;
    function paint(){U.clear(wall);var batch=show.slice(cursor,cursor+8);if(batch.length<8 && show.length>8)batch=batch.concat(show.slice(0,8-batch.length));wall.dataset.count=batch.length;batch.forEach(function(r){var tile=E('figure');image(tile,r,'常用的表情包');A(tile,E('figcaption','',String(r.rank || list.indexOf(r)+1).padStart(2,'0')+' / '+fmt(r.value)+' 次'+(r.users!==undefined?' · '+r.users+' 人':'')));A(wall,tile);});read.textContent=show.length>8?'第 '+(Math.floor(cursor/8)+1)+' 组 · '+show.length+' 张原图':'这 '+show.length+' 张，都见过吗';}
    A(tools,read);if(show.length>8)A(tools,button('换一组',function(){cursor=cursor+8>=show.length?0:cursor+8;paint();reveal(wall);},'rc-button'));
    A(parent,wall,tools,button('查看完整图片与名次 ↗',function(){var d=dialog('常用表情包');pool.forEach(function(r){var q=E('div','rc-dialog-sticker');image(q,r,'常用的表情包');A(q,E('p','rc-note',String(r.rank || list.indexOf(r)+1).padStart(2,'0')+' · '+fmt(r.value)+' 次 · '+fmt(r.users)+' 人'));A(d,q);});d.showModal();},'rc-text-button'));paint();
  }
  function wordCloud(parent,p,dedup){
    var hasDedup=rows(dedup).length>0;
    function paint(i,node){var words=rows(i?dedup:p),max=Math.max.apply(null,words.map(function(r){return r.value;}).concat([1])),wall=E('div','rc-word-cloud'),read=E('div','rc-chart-readout');read.setAttribute('aria-live','polite');
      words.slice(0,26).forEach(function(r){var b=button(r.word || r.label || r.key,function(){read.textContent=name(r)+' · '+value(r)+' 次';if(r.samples && r.samples[0])A(read,E('p','',r.samples[0]));},'rc-word');b.dataset.recapKey='word:'+text(r.word || r.label || r.key);b.style.fontSize=(3.2+Math.sqrt(r.value/max)*9)+'cqw';A(wall,b);});
      var senders=E('div','rc-word-senders');Array.from(new Set(words.slice(0,5).flatMap(function(r){return (r.senders || []).map(function(v){return v.pid;});}))).slice(0,6).forEach(function(pid){A(senders,avatar(pid));});A(node,wall,read,senders);if(i)note(node,'符合设置条件的复读接龙合并后再统计词频，不是删除所有重复的词。');
    }
    if(hasDedup)switchContent(parent,['全部消息','连续复读计一次'],paint);else paint(0,parent);
  }
  function repeatWall(parent,p){
    var wall=E('div','rc-repeat-wall');rows(p).slice(0,6).forEach(function(r,i){var q=E('article','rc-repeat'),original=text(r.label || r.text || r.key),quote=E('blockquote','',original);quote.dataset.recapKey='word:'+original;
      A(q,quote,E('p','rc-quote-meta',fmt(r.value)+' 条 · '+fmt(r.senders || (r.members || []).length)+' 人'));var faces=E('div','rc-repeat-people');(r.members || []).slice(0,i?4:8).forEach(function(pid){A(faces,avatar(pid));});A(q,faces);
      if(original.length>22){q.setAttribute('role','button');q.tabIndex=0;q.setAttribute('aria-label','展开复读原话');q.onclick=function(){var d=dialog('复读原话');A(d,E('blockquote','',original));d.showModal();};q.onkeydown=function(e){if(e.target===q && (e.key==='Enter'||e.key===' ')){e.preventDefault();q.onclick();}};}
      A(wall,q);});A(parent,wall);note(parent,'同一句话，最多凑了这些人。');
  }
  function calendarStory(parent,p,input){
    var update=calendarHero(parent,p),podium=input.months && input.months.podium || [],index=0,tools=E('div','rc-month-nav'),label=E('span'),mount=E('div','rc-podium');
    function paint(){if(!podium.length)return;var item=podium[index];label.textContent=item.month.replace('-',' / ');U.clear(mount);(item.members || []).slice(0,3).forEach(function(r){var it=E('div');portrait(it,r.pid);A(it,E('strong','',fmt(r.count)+' 条'));A(mount,it);});mount.setAttribute('aria-label',item.month+' 发言前三');mount.querySelectorAll('strong').forEach(styleValue);}
    lineChart(parent,p,'逐日消息量，点选或拖动查看日期',{scrub:true,onChoose:function(r){if(update)update(r);var month=text(r.x || r.key).slice(0,7),found=podium.findIndex(function(v){return v.month===month;});if(found>=0){index=found;paint();}}});
    note(parent,'点选曲线或拖动横杆，翻到任意一天。');
    if(input.people)A(parent,button('查看逐日发言人数 ↗',function(){var d=dialog('逐日发言人数');lineChart(d,input.people,'逐日发言人数',{scrub:true});d.showModal();},'rc-text-button'));
    if(podium.length){A(tools,button('←',function(){index=(index-1+podium.length)%podium.length;paint();reveal(mount);},'rc-month-prev'),label,button('→',function(){index=(index+1)%podium.length;paint();reveal(mount);},'rc-month-next'));tools.firstChild.setAttribute('aria-label','上一个月');tools.lastChild.setAttribute('aria-label','下一个月');A(parent,E('h3','','这个月，谁比较能聊'),tools,mount);paint();}
  }
  function surgeStory(parent,p){
    var candidates=p.candidates && p.candidates.length?p.candidates:p.text?[{word:p.text,day:p.day,count:p.value}]:[],cursor=0,wall=E('div','rc-surge-wall'),tools=E('div','rc-tools'),read=E('span','rc-note');
    if(!candidates.length){var pairsWall=E('div','rc-pairs');rows(p).slice(0,4).forEach(function(r){var q=E('div','rc-source');A(q,E('strong','',text(r.a || r.from)+' / '+text(r.b || r.to)),E('span','',value(r)));A(pairsWall,q);});A(parent,pairsWall);note(parent,'经常一起出现的词；共现不代表语义关系。');return;}
    function paint(){U.clear(wall);candidates.slice(cursor,cursor+6).forEach(function(r,i){var card=E('article','rc-surge'+(i?'':' rc-surge-lead')),word=E('strong','rc-surge-word',r.word || r.text);word.dataset.recapKey='word:'+text(r.word || r.text);A(card,E('span','rc-surge-date',r.day),word,E('strong','rc-surge-count',fmt(r.count)+' 次'));if(r.mean!==undefined)A(card,E('span','rc-surge-baseline','全期日均 '+fmt(r.mean)+' 次'));A(wall,card);});read.textContent='按单日突增强度 · '+(cursor+1)+'–'+Math.min(cursor+6,candidates.length);}
    A(tools,read);if(candidates.length>6)A(tools,button('换一组',function(){cursor=cursor+6>=candidates.length?0:cursor+6;paint();reveal(wall);},'rc-button'));A(parent,wall,tools);paint();
  }
  function body(instance,kind,parent) {
    var p=instance.payload || {},input=instance.inputs || {},list=rows(p),group=data.group || {};
    if(kind==='cover') {A(parent,E('p','rc-cover-edition','GROUP CHAT / RECAP'),E('h1','rc-group-name',group.name || '群聊'),E('p','rc-cover-recap','Recap'),E('p','rc-cover-range',(group.selectedRange || group.range || []).join(' — ')));coverFlow(parent);note(parent,'看看这段时间，群里都聊了些什么。');}
    else if(kind==='volume') {var total=rows(p).find(function(r){return r.label==='消息条数';}),members=rows(p).find(function(r){return r.label==='参与人数';});A(parent,E('div','rc-volume',fmt(total?total.value:group.analyzedMessages)),E('p','rc-volume-unit','条消息'));var fact=E('div','rc-volume-facts');[['发言人数',members?members.value:data.roster.filter(function(r){return r.messages>0;}).length],['记录天数',group.selectedDays || group.days]].forEach(function(r){var it=E('div');A(it,E('strong','',fmt(r[1])),E('span','',r[0]));A(fact,it);});A(parent,fact);var faces=E('div','rc-volume-people');data.roster.slice(0,8).forEach(function(r){A(faces,avatar(r.pid,r.name));});A(parent,faces);A(parent,button('更多基础数据 ↗',function(){var d=dialog('基础数据');facts(d,p,8);d.showModal();},'rc-text-button'));}
    else if(kind==='voices')voices(parent,p);
    else if(kind==='stickers')stickerGallery(parent,p,instance.options || {});
    else if(kind==='cloud')wordCloud(parent,p,input.dedup);
    else if(kind==='inventory')switchContent(parent,['不同种数','发送次数','每条消息使用量'],function(i,n){shelves(n,[p,input.count,input.density][i]);});
    else if(kind==='repeat')repeatWall(parent,p);
    else if(kind==='names' || kind==='habits')multiCards(parent,p,kind);
    else if(kind==='rhythm') {clock(parent,p);if(input.weekday){var week=E('div','rc-week');rows(input.weekday).forEach(function(r,i){var it=E('div');A(it,E('span','',['一','二','三','四','五','六','日'][i]),E('strong','',fmt(r.value)));A(week,it);});A(parent,week);}var duo=E('div','rc-two-columns');[['early','清晨'],['night','夜间']].forEach(function(d){if(input[d[0]]){var col=E('section');A(col,E('h3','',d[1]));ranking(col,input[d[0]],3,true);A(duo,col);}});A(parent,duo);}
    else if(kind==='memes')switchContent(parent,['常见表达','大家常用的梗'],function(i,n){if(i){var all=rows(input.personal).filter(function(r){return r.text;});var grid=E('div','rc-language-grid');all.slice(0,6).forEach(function(r){var card=E('article','rc-language-item');portrait(card,r.key,r.name);A(card,E('blockquote','',r.text),E('small','',value(r)));A(grid,card);});A(n,grid);if(!all.length)empty(n);}else quotes(n,p,4);});
    else if(kind==='actions'){if(input.verbs){var strip=E('div','rc-action-words');rows(input.verbs).slice(0,4).forEach(function(r){A(strip,E('span','',name(r)+' '+fmt(r.value)));});A(parent,strip);}connections(parent,p,'actions');note(parent,'两人之间的动作合计，不区分发起方向。');}
    else if(kind==='calendar')calendarStory(parent,p,input);
    else if(kind==='newcomers'){
      var total=E('div','rc-newcomer-count');A(total,E('strong','',fmt(p.value)),E('span','','位有入群证据的新群友'));A(parent,total);
      var grid=E('div','rc-facts');[[p.activePeople,'入群后发过言'],[p.silentPeople,'尚无发言记录'],[p.messages,'入群后消息']].forEach(function(row){var n=E('div','rc-fact');A(n,E('span','',row[1]),E('strong','',fmt(row[0])));A(grid,n);});A(parent,grid);ranking(parent,input.people,4,true);note(parent,'只认入群系统提示或成员入群时间；首次发言不算入群。重复入群按人去重，统计本段记录内入群后的发言。');
      if(p.unresolvedPeople)note(parent,'另有 '+fmt(p.unresolvedPeople)+' 条入群提示无法关联到具体群友，未推断人数或活跃度。');
    }
    else if(kind==='forward'){
      var total=E('div','rc-newcomer-count');A(total,E('strong','',fmt(p.value)),E('span','','份合并转发'));A(parent,total);var grid=E('div','rc-facts');[[p.people,'搬运成员'],[p.containedMessages,'已知内含消息'],[p.unexpanded,'内含数未知']].forEach(function(row){var n=E('div','rc-fact');A(n,E('span','',row[1]),E('strong','',fmt(row[0])));A(grid,n);});A(parent,grid);var carriers=Object.assign({},input.people||{},{rows:rows(input.people).filter(function(r){return Number(r.value)>0;})});ranking(parent,carriers,4,true);note(parent,'按发送的合并消息卡片计份数；内含消息单独计数，不重复加入群发言总量。未展开的转发不猜测内含数量。');
    }
    else if(kind==='mbti')mbti(parent,p,instance.module);
    else if(kind==='partners')switchContent(parent,['聊得比较多','有来有往'],function(i,n){connections(n,i?input.balance:p,'partners');});
    else if(kind==='surge')surgeStory(parent,p);
    else if(kind==='numeric'){quotes(parent,p,4,true);note(parent,'反复出现的数字表达；是否有梗义，请结合例句。');}
    else if(kind==='replies')switchContent(parent,['引用次数','引用关系图','@ 关系图'],function(i,n){if(i)graph(n,i===1?input.graph:input.mentions);else{var duo=E('div','rc-two-columns');[['发出引用',p],['收到引用',input.received]].forEach(function(r){var col=E('section');A(col,E('h3','',r[0]));ranking(col,r[1],5,true);A(duo,col);});A(n,duo);}});
    else if(kind==='lengths')switchContent(parent,['平均字数','极短消息','长消息'],function(i,n){speech(n,[p,input.short,input.long][i],i);});
    else if(kind==='shared'){connections(parent,p,'shared');note(parent,'记录内先后共同使用，不表示谁把图片传给了谁。');}
    else if(kind==='links'){var onlyCards=instance.source==='media.cards::main';switchContent(parent,onlyCards?['卡片来源']:input.cards?['链接来源','卡片来源']:['链接来源'],function(i,n){linkStack(n,i?input.cards:p);});}
    else if(kind==='faces'){A(parent,E('h3','','QQ 表情'));faceWall(parent,input.faces || (instance.source==='face.top::main'?p:null),3);A(parent,E('h3','','Emoji'));faceWall(parent,input.emoji || (instance.source==='emoji.top::main'?p:null),5);}
    else if(kind==='longreads' || kind==='oldreplies')records(parent,p,kind);
    else if(denseDefinitions[kind])dense(parent,input,kind);
    else if(kind==='ending'){A(parent,E('p','rc-cover-edition','GROUP CHAT / RECAP'),E('h1','rc-group-name',group.name || '群聊'),E('p','rc-ending-range',(group.selectedRange || group.range || []).join(' — ')),E('strong','rc-ending-total',fmt(group.analyzedMessages)+' 条消息'));var wall=E('div','rc-ending-words');rows(input.cloud).slice(0,6).forEach(function(r){A(wall,E('span','',name(r)));});A(parent,wall);var pics=E('div','rc-ending-pics');rows(input.stickers).filter(function(r){return r.imageUrl || (data.media.images || {})[r.md5 || r.key];}).slice(0,3).forEach(function(r){image(pics,r,'常用表情包');});A(parent,pics);note(parent,'看完了，回群聊两句？');var controls=E('div','rc-tools');A(controls,personalEnabled()?button('看看我的',function(){if(window.STANDARD_PERSONAL)window.STANDARD_PERSONAL.openSelf();}):null,button('回看',function(){stage.goTo(0);}));A(parent,controls);A(parent,button('生成分享海报 ↗',function(){window.QQ_RECAP_POSTER.open(data,stage);},'rc-share-poster'));}
  }
  function render(instance) {
    var kind=instance.module.replace(/^recap-/,''),box=E('article','rc-story rc-page-'+kind),opt=instance.options || {},input=instance.inputs || {};
    box.dataset.mod=instance.module;box.dataset.kind=kind;
    if(kind!=='cover' && kind!=='ending'){var head=E('header','rc-heading');A(head,E('p','rc-eyebrow',kind.indexOf('details-')===0?'更多数据 / DETAILS':'群聊 / RECAP'),E('h2','',opt.title || '群聊回顾'));if(opt.subtitle && kind!=='voices')A(head,E('p','rc-subtitle',opt.subtitle));if(kind==='voices'){head.querySelector('h2').textContent=opt.title && opt.title!=='群里谁比较能聊'?opt.title:'群里谁\n比较能聊';A(head,E('span','rc-voice-kicker','TOP / 06'));}A(box,head);}
    var lineTitles={newcomers:'这段时间，\n新来的群友',forward:'聊天记录\n搬运工',inventory:'谁的表情包\n比较多',stickers:'这些图\n都见过吧',cloud:'群里都在\n说什么',repeat:'又说了\n一遍',names:'这些名字\n都见过吗',habits:'不看名字\n认得出来吗',rhythm:'什么时候\n群里最热闹',memes:'群里\n常见的梗',actions:'群里的\n小动作',calendar:'聊天记录里的\n热闹日子',partners:'谁和谁\n聊得比较多',surge:'那天都在\n说这个',numeric:'数字也有\n自己的语境',replies:'你一句\n我一句',lengths:'一句话\n有多长',shared:'这张图\n你也有',links:'聊着聊着\n打开了这些',faces:'一个表情\n就懂了',longreads:'这几条\n有点长',oldreplies:'这句话\n又回来了'};
    if(lineTitles[kind] && opt.title===((stage.manifest.modules[instance.module].options.title || {}).default))box.querySelector('h2').textContent=lineTitles[kind];
    var content=E('div','rc-content');A(box,content);body(instance,kind,content);
    if(kind==='cover'){var ribbon=E('div','rc-cover-index');A(ribbon,E('span','','MESSAGES / PEOPLE / MEMES'),E('span','',String((data.group.selectedRange || [''])[0]).slice(0,4)));A(box,ribbon);}
    var copy=instance.copy,copyTexts=copy && (copy.texts || {})[''] || {};
    if(kind==='voices'){var para=E('p','rc-observation rc-voice-copy',copyTexts.observation || opt.subtitle || '消息一条接一条，话筒基本没闲着。');para.dataset.copySlot='observation';box.querySelector('.rc-heading').appendChild(para);}
    else if(copy){Object.keys(copy.slots || {}).forEach(function(k){if(copyTexts[k]){var para=E('p','rc-observation',copyTexts[k]);para.dataset.copySlot=k;A(box,para);}});}
    var captions={newcomers:'新的名字，开始出现在这段群聊里。',forward:'把别处的热闹，搬进这个聊天框。',cover:'',stickers:'群聊里的表情，基本靠它们。',cloud:'常见的词，点开还能看见出现次数。',volume:'看看这些消息，是怎么攒出来的。',inventory:'有些人的表情包，是真的换着发。',repeat:'同一句话，怎么就轮到每个人都说了。',names:'头像没换，名字已经见过好几个版本。',habits:'先看用词，再看看是不是你想的那个人。',rhythm:'白天和深夜，各有各的在线名单。',memes:'有些话，打出来就知道在说什么。',actions:'戳一下、拍一下，群里也没闲着。',calendar:'把聊天记录摊开，看见几次突然热闹。',mbti:'把群友放进图里，看看都在哪一边。',partners:'聊着聊着，有几组名字总是一起出现。',surge:'有些词，平时不见，那天刷屏。',numeric:'离开聊天上下文，它就只是个数字。',replies:'一句话发出去，又从谁那里接回来。',lengths:'有人一句到位，有人展开说说。',shared:'同一张图，出现在不同人的消息里。',links:'聊天聊到一半，又打开了别的页面。',faces:'有时候，一个表情就够了。',longreads:'聊天框偶尔也会变成阅读理解。',oldreplies:'消息翻了好几页，这句话又回来了。'};
    if(kind!=='voices' && kind!=='cover' && kind!=='ending' && kind.indexOf('details-')!==0){
      box.classList.add('rc-designed');var head=box.querySelector('.rc-heading'),caption=E('p','rc-story-copy',copyTexts.observation || opt.subtitle || captions[kind] || '');caption.dataset.copySlot='observation';A(head,caption);
      box.querySelectorAll(':scope > .rc-observation').forEach(function(n){n.remove();});
      var aliases={newcomers:'life.newcomers::people',forward:'social.forward::main',inventory:instance.source,names:instance.source,habits:instance.source,rhythm:input.night?'time.night::main':'',memes:'meme.hot::personal',actions:'social.interactSent::main',calendar:'cmp.stability::main',numeric:'meme.numeric::personal',replies:instance.source,lengths:instance.source,longreads:'msg.flood::main'};
      var personalSource=aliases[kind];if(personalEnabled() && personalSource && ((data.reader||{}).outputs || {})[personalSource]){var band=E('section','rc-reader-band');window.STANDARD_PERSONAL.attach(band,personalSource,{label:kind==='rhythm'?'我的夜间发言':'我的这一项',showName:true,prompt:'找到我，看看我的这一项 ↗',find:findSelf});A(band,button('换个人',findSelf,'rc-self-change'));A(box,band);}
    }
    if(kind.indexOf('details-')!==0)box.querySelectorAll('.rc-rank-value,.rc-pair-value,.rc-record-number,.rc-shelf-value,.rc-speech-value,.rc-browser-count,.rc-calendar-value,.rc-ending-total,.rc-podium strong').forEach(styleValue);
    return box;
  }
  function styleValue(n){if(n.querySelector('small'))return;var match=n.textContent.match(/^([\d,.]+)(.*)$/);if(match && match[2]){n.textContent=match[1];A(n,E('small','rc-value-unit',match[2]));}}
  function contents(index,trigger){
    var d=dialog('回看哪一屏？'),list=E('div','rc-index-list'),current;
    d.classList.add('rc-index-dialog');d.setAttribute('aria-label','回顾目录');
    stage.layout.scenes.forEach(function(s,i){var page=document.getElementById('deck').children[i],heading=page&&page.querySelector('.rc-heading h2,.rc-group-name,.module-head h2'),label=heading?heading.textContent.replace(/\s+/g,' '):((stage.manifest.groups||{})[s.group]||{}).name||'群聊回顾';if(page&&page.querySelector('.rc-page-cover'))label='开场 · 群聊 Recap';if(page&&page.querySelector('.rc-page-ending'))label='收尾 · 群聊 Recap';var row=button('',function(){d.close();stage.goTo(i);},'rc-index-row');A(row,E('span','rc-index-number',s.no),E('span','rc-index-title',label));if(i===index){row.setAttribute('aria-current','page');A(row,E('span','rc-index-here','当前'));current=row;}A(list,row);});
    A(d,button('生成数据海报 ↗',function(){d.close();window.QQ_RECAP_POSTER.open(data,stage);},'rc-index-share'),list);trigger.setAttribute('aria-expanded','true');d.addEventListener('close',function(){trigger.setAttribute('aria-expanded','false');dialogs=dialogs.filter(function(n){return n!==d;});d.remove();});d.showModal();if(current)list.scrollTop=current.offsetTop-list.clientHeight/2+current.offsetHeight/2;
  }
  function scene(scene,draw) {
    var page=E('section','sc recap-sc');page.dataset.scene=scene.id;page.dataset.group=scene.group;page.dataset.gb=scene.groupBoundary;page.dataset.m=scene.motion.css;page.dataset.tier=scene.tier;
    page.dataset.entrance='pending';
    var top=E('div','rc-page-top');A(top,E('span','',data.group.name || '群聊'),personalEnabled()?button('看自己的 Recap ↗',function(){window.STANDARD_PERSONAL.openSelf();},'rc-self-open'):null,E('span','',scene.no));A(page,top);scene.modules.forEach(function(instance){if(instance.module)A(page,draw(instance));});
    var foot=E('footer','rc-page-foot');var index=Number(scene.index),total=stage.layout.scenes.length,entry=button('',function(){contents(index,entry);},'rc-index-open'),mark=E('span','rc-index-mark');mark.setAttribute('aria-hidden','true');entry.setAttribute('aria-label','打开回顾目录，当前第 '+scene.no+' 屏，共 '+total+' 屏');entry.setAttribute('aria-haspopup','dialog');entry.setAttribute('aria-expanded','false');entry.title='打开回顾目录';A(entry,mark,E('span','',scene.no+' / '+String(total).padStart(2,'0')));A(foot,entry);var progress=E('span','rc-progress'),fill=E('i');fill.style.width=(index+1)/total*100+'%';A(progress,fill);A(foot,progress);
    if(index>0)A(foot,button('↑ 上一页',function(){stage.goTo(index-1);},'rc-text-button'));
    if(index+1<total)A(foot,button('下一页 ↓',function(){stage.goTo(index+1);},'rc-text-button'));A(page,foot);return page;
  }
  function init(snapshot,theme,theStage) {if(data && data.analysisId!==snapshot.analysisId)states.clear();data=snapshot;stage=theStage;people=new Map((data.roster || []).map(function(r){return [r.pid,r];}));
    if(window.QQ_RECAP_MOTION)cleanup.push(window.QQ_RECAP_MOTION.paging(stage));
    var keydown=function(e){if(document.body.classList.contains('personal-route') || document.querySelector('dialog[open]') || e.target.closest('input,select,textarea,button,summary') || e.ctrlKey || e.metaKey || e.altKey)return;var delta=['ArrowDown','ArrowRight','PageDown',' '].includes(e.key)?1:['ArrowUp','ArrowLeft','PageUp'].includes(e.key)?-1:0;if(delta){e.preventDefault();stage.goTo(stage.current()+delta);}};window.addEventListener('keydown',keydown);cleanup.push(function(){window.removeEventListener('keydown',keydown);});
  }
  function reveal(root){if(window.matchMedia('(prefers-reduced-motion: reduce)').matches)return;root.animate([{opacity:0,transform:'translateY(10px)'},{opacity:1,transform:'translateY(0)'}],{duration:500,easing:'cubic-bezier(.16,1,.3,1)'});}
  function enter(page) {
    if(!page || !page.classList.contains('recap-sc'))return;
    if(document.documentElement.dataset.editorMotion==='static'){page.dataset.entrance='ready';return;}
    if(window.matchMedia('(prefers-reduced-motion: reduce)').matches){page.dataset.entrance='ready';return;}
    page.getAnimations({subtree:true}).forEach(function(a){if(a instanceof CSSAnimation || a.effect && a.effect.target && a.effect.target.closest('.rc-flight-layer'))return;a.cancel();});
    var content=page.querySelector('.rc-content');if(content)content.animate([{opacity:0},{opacity:1}],{duration:500,fill:'both'});
    var first=!animated.has(page);animated.add(page);var head=page.querySelector('.rc-heading,.rc-group-name');
    if(page.querySelector('.rc-voice-podium')){
      page.querySelectorAll('.rc-voice-lane').forEach(function(n){var rank=Number(n.dataset.rank),delay=180+(3-rank)*230,pedestal=n.querySelector('.rc-voice-pedestal'),person=n.querySelector('.rc-voice-person');pedestal.animate([{transform:'scaleY(0)'},{transform:'scaleY(1)'}],{duration:1050,delay:delay,easing:'cubic-bezier(.16,1,.3,1)',fill:'both'});person.animate([{opacity:0,transform:'translateY(65px) scale(.7)'},{opacity:1,transform:'translateY(-8px) scale(1.05)',offset:.72},{opacity:1,transform:'translateY(0) scale(1)'}],{duration:1000,delay:delay+80,easing:'cubic-bezier(.16,1,.3,1)',fill:'both'});});
      page.querySelectorAll('.rc-voice-runner').forEach(function(n,i){n.animate([{opacity:0,transform:'translateY(20px)'},{opacity:1,transform:'translateY(0)'}],{duration:650,delay:1000+i*100,easing:'cubic-bezier(.16,1,.3,1)',fill:'both'});});
      page.querySelectorAll('.rc-voice-number').forEach(function(n){var target=Number(n.dataset.target),start=performance.now(),raf;function count(t){var v=Math.max(0,Math.min(1,(t-start-150)/1600));n.textContent=fmt(Math.round(target*(1-Math.pow(1-v,3))));if(v<1)raf=requestAnimationFrame(count);}raf=requestAnimationFrame(count);cleanup.push(function(){cancelAnimationFrame(raf);});});
    }
    var word=page.querySelector('.rc-cover-recap');if(word)word.animate([{opacity:0,transform:'translateY(35px)',clipPath:'inset(100% 0 0 0)'},{opacity:1,transform:'translateY(0)',clipPath:'inset(0 0 0 0)'}],{duration:1000,delay:100,easing:'cubic-bezier(.16,1,.3,1)',fill:'both'});
    if(head)head.animate([{opacity:0,transform:'translateY(22px)'},{opacity:1,transform:'translateY(0)'}],{duration:650,easing:'cubic-bezier(.16,1,.3,1)',fill:'both'});
    var objects=page.querySelectorAll('.rc-rank-row,.rc-stickers figure,.rc-language-item,.rc-repeat,.rc-quote,.rc-pair,.rc-source,.rc-dense-module,.rc-avatar-lane,.rc-face-item,.rc-record,.rc-shelf,.rc-speech-card,.rc-connection,.rc-browser-card,.rc-surge');
    Array.from(objects).forEach(function(n,i){var transform=getComputedStyle(n).transform,base=transform==='none'?'':transform;n.animate([{opacity:0,transform:'translateY(20px) '+base},{opacity:1,transform:'translateY(0) '+base}],{duration:650,delay:90+Math.min(i,8)*65,easing:'cubic-bezier(.16,1,.3,1)',fill:'both'});});
    page.querySelectorAll('.rc-track span').forEach(function(n,i){n.animate([{transform:'scaleX(0)'},{transform:'scaleX(1)'}],{duration:850,delay:150+i*65,easing:'cubic-bezier(.2,.75,.2,1)',fill:'both'});n.style.transformOrigin='left';});
    page.querySelectorAll('.rc-hour>span,.rc-mini-series span').forEach(function(n,i){n.animate([{transform:'scaleY(.03)'},{transform:'scaleY(1)'}],{duration:750,delay:100+i*18,easing:'cubic-bezier(.16,1,.3,1)',fill:'both'});n.style.transformOrigin='bottom';});
    page.querySelectorAll('.rc-line-chart path').forEach(function(n){var length=n.getTotalLength();n.animate([{strokeDasharray:length,strokeDashoffset:length},{strokeDasharray:length,strokeDashoffset:0}],{duration:1300,easing:'cubic-bezier(.4,0,.2,1)',fill:'both'});});
    if(first){var n=page.querySelector('.rc-volume'),target=n?Number(n.textContent.replace(/[^0-9.]/g,'')):0;if(n && typeof target==='number'){n.textContent='0';var start=performance.now(),raf;function tick(t){var ratio=Math.min(1,(t-start)/1100),v=Math.round(target*(1-Math.pow(1-ratio,3)));n.textContent=fmt(v);if(ratio<1)raf=requestAnimationFrame(tick);}raf=requestAnimationFrame(tick);cleanup.push(function(){cancelAnimationFrame(raf);});}}
    page.querySelectorAll('.rc-clock line').forEach(function(n,i){n.animate([{opacity:0,transform:'scale(.72)'},{opacity:1,transform:'scale(1)'}],{duration:900,delay:i*18,easing:'cubic-bezier(.16,1,.3,1)',fill:'both'});});
    page.querySelectorAll('.rc-word').forEach(function(n,i){n.animate([{opacity:0,transform:'translateY(14px) scale(.94)'},{opacity:1,transform:'translateY(0) scale(1)'}],{duration:600,delay:(i%12)*35,easing:'cubic-bezier(.16,1,.3,1)',fill:'both'});});
    // Reveal only after every delayed entrance owns its first frame.
    page.dataset.entrance='ready';
  }
  function destroy(){if(window.QQ_RECAP_POSTER)window.QQ_RECAP_POSTER.destroy();if(window.QQ_RECAP_MOTION)window.QQ_RECAP_MOTION.reset();dialogs.forEach(function(d){d.remove();});dialogs=[];cleanup.forEach(function(fn){fn();});cleanup=[];}
  window.QQ_RECAP={init:init,render:render,scene:scene,destroy:destroy,enter:enter,mbtiLegend:mbtiLegend};
})();
