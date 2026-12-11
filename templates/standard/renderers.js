/* Standard theme: named-output adapters share drawing mechanics, never calculations. */
(function () {
  'use strict';
  var U = window.QQ_UTIL, profiles = window.STANDARD_ADAPTATIONS;
  var data = {}, manifest = {}, stage, observer, cleanup = [];
  var E = U.el, A = U.add, S = U.s;
  var labels = {count:'次数',counts:'分类次数',total:'总计',messages:'消息数',messageCount:'消息数',people:'人数',senders:'使用人数',days:'天数',span:'跨度',hours:'小时',durationSeconds:'时长（秒）',seconds:'总时长（秒）',share:'占比',shares:'总分享数',ratio:'比例',score:'评分',median:'中位数',average:'平均值',averageChars:'平均字数',chars:'字数',charsPerMessage:'每条字数',bytes:'字节',size:'大小',filename:'文件名',sample:'原文摘录',samples:'代表标题',text:'原文',names:'使用过的名字',aliases:'别名',title:'头衔',type:'类型',label:'分组',word:'词语',words:'词数',distinct:'不同词数',vector:'特征分布',bins:'分布',buckets:'分桶',axes:'坐标',before:'前期',after:'后期',change:'变化',first:'首次',last:'末次',first_ts:'首次出现',last_ts:'最后出现',start:'开始',end:'结束',start_ts:'开始时间',end_ts:'结束时间',ts:'时间',minute:'分钟',second:'秒',hour:'小时',month:'月份',weekday:'星期',day:'日期',date:'日期',week:'周',year:'年',kind:'类别',kinds:'种类',cat:'类别',glyph:'表情',package:'表情包',packages:'包数',mood:'情绪',emoji:'Unicode 表情',sticker:'表情包',image:'图片',video:'视频通话',voice:'语音通话',audio:'语音',file:'文件',card:'卡片',forward:'转发',system:'系统消息',wallet:'红包',redPackets:'红包',transfers:'转账',live:'直播',solitaireTotal:'接龙条数',empty:'空消息',reply:'回复',domain:'域名',hosts:'域名',app:'应用',exts:'扩展名',verdict:'判定',verdicts:'判定分布',cohesion:'凝聚度',fixedness:'固定度',bursts:'爆发次数',burst_share:'爆发占比',burst_duration_h:'爆发时长（小时）',span_hours:'跨度（小时）',top_share:'最高成员占比',self_ratio:'独立使用率',end_ratio:'句尾占比',copypasta:'复制文本',contained_in:'所属短语',contains:'包含短语',left_slots:'左侧搭配',right_slots:'右侧搭配',persona:'类型',initiator:'首发成员',topSender:'主要发送者',topSenderName:'主要发送者',partner:'互动对象',partnerName:'互动对象',partnerTimes:'互动次数',target:'目标成员',targetName:'目标成员',from:'起点',to:'终点',left:'前侧',right:'后侧',leftCount:'左侧次数',rightCount:'右侧次数',forward:'正向',backward:'反向',balance:'对等程度',shared:'共同部分',sharedCount:'共同次数',fresh:'新增',removed:'消失',matching:'匹配',inDict:'词典收录',pmi:'互信息',pos:'词性',negative:'负面',positive:'正面',preferences:'偏好',nightShare:'深夜占比',nights:'夜晚数',longest:'最长连续',longestHours:'最长时长（小时）',maxDays:'最长天数',minDays:'最短天数',minimumMessages:'最低消息数',minimumWords:'最低词数',chances:'机会数',chance:'机会数',cold:'冷场数',gaps:'间隔',events:'事件数',event:'事件',asked:'提问',answered:'回答',bareRatio:'纯表情比例',cohort:'群体',group:'分组',groupNew:'全群新增',new:'新增',old:'已有',totalMessages:'消息总数',humanMessages:'真人消息数',users:'使用人数',wins:'胜出次数',verb:'动作',verbs:'动作种类',repeated:'重复数',followed:'跟随次数',back:'回归',spread:'传播',turning:'转折',transitions:'历次变化',times:'次数',amount:'数量',reference:'参考',samplesHours:'样本时长',member:'成员',members:'成员',segments:'片段',weeks:'周数',months:'月数',top:'最高',topCount:'最常次数',best:'最接近',worst:'最偏离',mine:'本人',with:'相关成员',like:'相似成员',ref:'引用',answered:'已回答',eligible:'达到样本门槛'};
  labels.numerator='时段内消息';labels.denominator='个人全部消息';
  function human(key) { if (key === 'face') return data.faceLabel || '自带表情'; return labels[key] || key; }
  function numeric(v) { return typeof v === 'number' && isFinite(v); }
  function name(row) { return S(row.name || row.label || row.word || row.text || row.key || '—'); }
  function text(v, key) {
    if (v === null || v === undefined) return '—';
    if (typeof v === 'boolean') return v ? '是' : '否';
    if (numeric(v)) {
      if (/_ts$|^ts$/.test(key || '') && v > 1000000000) return new Date(v < 1e12 ? v * 1000 : v).toLocaleString('zh-CN', {hour12:false});
      return v.toLocaleString('zh-CN', {maximumFractionDigits:4});
    }
    if (typeof v === 'string') { var who = /Pid$|^pid$|^partner$|^target$|^initiator$|^topSender$|^from$|^to$/.test(key || '') && data.roster.find(function (m) { return m.pid === v; }); return who ? who.name : v; }
    if (Array.isArray(v)) return v.map(function (item) { return text(item, key); }).join('、');
    return Object.keys(v).map(function (k) { return human(k) + '：' + text(v[k], k); }).join(' · ');
  }
  function options(instance) { return instance.options || {}; }
  function profile(instance) {
    var ref = instance.source || Object.values((manifest.modules[instance.module] || {}).inputs || {})[0];
    return profiles[ref] || {title:instance.name || '分析结果',description:'',view:'profile',fields:[]};
  }
  function pof(instance) { return instance.payload || Object.values(instance.inputs || {})[0] || {}; }
  function rows(p) { return p.rows || p.bins || p.points || p.words || p.pairs || p.cells || p.checks || []; }
  function small(textValue, cls) { return E('p', cls || 'muted', textValue); }
  function empty(parent, message) { A(parent, E('div','empty-state',message || '当前范围内没有可展示的记录')); }
  function heading(parent, title, subtitle) { var h=E('header','module-head'); A(h,E('h2','',title)); if(subtitle)A(h,small(subtitle)); A(parent,h); }
  function pill(value) { return E('span','pill',value); }
  function avatar(row) {
    var url = stage.avatarUrl(row.key), box=E('span','avatar',Array.from(name(row))[0] || '·');
    if (url) { var img=E('img'); img.alt='';img.loading='lazy';img.referrerPolicy='no-referrer'; img.src=url;img.onerror=function(){img.remove();}; A(box,img); }
    return box;
  }
  function stateLabel(row) {
    return row.state === 'insufficient' ? '样本不足 · ' + S(row.n) + ' / ' + S(row.minN) : row.state === 'not_applicable' ? '不适用' : '';
  }
  function value(row) { return S(row.display) || (numeric(row.value) ? text(row.value) : '—'); }
  function metric(parent, title, val) { var card=E('div','metric'); A(card,small(title),E('strong','',val));A(parent,card); }
  function barChart(items, parent, mode) {
    if(!items.length){empty(parent);return;}
    var values=items.map(function(r){return numeric(r.value)?r.value:null;}).filter(function(v){return v!==null;});
    var hi=Math.max.apply(null,[0].concat(values)),lo=Math.min.apply(null,[0].concat(values)),span=hi-lo || 1;
    var box=E('div',mode==='columns'?'columns':'bars');
    if(mode==='columns') box.style.setProperty('--count',items.length);
    items.forEach(function(r){
      var line=E('div','bar-item');line.title=name(r)+'：'+value(r);
      var track=E('div','bar-track'), fill=E('i','bar-fill');
      if(numeric(r.value)) {
        fill.style.setProperty('--size',Math.abs(r.value)/span*100+'%');
        fill.style.setProperty('--offset',(r.value<0?(r.value-lo)/span:(-lo)/span)*100+'%');
        fill.classList.toggle('negative',r.value<0);
      }
      A(track,fill);
      if(mode==='columns') {
        A(line,E('span','column-value',numeric(r.value)?text(r.value):'—'),track,E('span','bar-label',S(r.x || r.label || r.key)));
      } else { A(line,E('span','bar-label',name(r)),E('b','bar-value',value(r)),track); }
      if(stateLabel(r))A(line,small(stateLabel(r),'state'));
      A(box,line);
    });
    A(parent,box);
    A(parent,small('刻度范围 '+text(lo)+' — '+text(hi),'axis-note'));
  }
  function detail(parent, row, keys) {
    var available=keys.filter(function(k){return row[k]!==undefined && k!=='value' && k!=='label' && k!=='name' && !/Pid$|^pid$|^uin$|^md5$/.test(k);});
    if(!available.length)return;
    var dl=E('dl','details-grid');
    available.forEach(function(k){A(dl,E('dt','',human(k)),E('dd','',text(row[k],k)));});
    var more=E('details','row-details');A(more,E('summary','','更多信息'),dl); A(parent,more);
  }
  function vector(parent,row,view) {
    var v=row.vector || row.counts || row.bins || row.buckets || row.axes;
    if(!v)return false;
    var labelsList = row.labels || (view==='word.punctPersona'?['，','。','！','？','、','；','：','…','～','—','（','）','“','”','《','》','·']:[]);
    var entries=Array.isArray(v)?v.map(function(val,i){return typeof val==='object'?{key:val.label || val.key || String(i+1),value:val.value}:{key:labelsList[i] || String(i),value:val};}):Object.entries(v).map(function(pair){return {key:human(pair[0]),value:pair[1]};});
    if(!entries.some(function(r){return numeric(r.value);}))return false;
    barChart(entries,parent,entries.length>8?'columns':'bars');return true;
  }
  function ranking(p,parent,cfg,opt) {
    var items=rows(p); if(!items.length){empty(parent);return;}
    var max=Math.max.apply(null,[1].concat(items.map(function(r){return Math.abs(numeric(r.value)?r.value:0);})));var list=E('div','ranking');
    items.forEach(function(row){var item=E('article','rank-row'),head=E('div','rank-main');
      if(cfg.subject==='person')A(head,avatar(row));else A(head,E('span','rank-no',row.rank===undefined?'·':row.rank));
      var caption=E('div','rank-caption');A(caption,E('strong','rank-name',name(row)));
      var state=stateLabel(row);if(state)A(caption,small(state,'state'));A(head,caption,E('b','rank-value',value(row)));A(item,head);
      if(numeric(row.value) && ['ranking','glyphs','media','memes'].includes(cfg.view)) {var track=E('div','rank-track'),fill=E('i');fill.style.width=Math.abs(row.value)/max*100+'%';fill.classList.toggle('negative',row.value<0);A(track,fill);A(item,track);}
      if(cfg.view==='history' && row.names)A(item,small(row.names.join(' →︎ '),'history-line'));
      if(cfg.view==='types' && row.type)A(item,pill(row.type));
      if(cfg.view==='favorite')A(item,small(row.label || row.glyph || '无可识别图像；展示已有统计记录'));
      if(cfg.view==='vector' && opt.showDetails!==false)vector(item,row,cfg.itemId);
      if(cfg.view==='avatars' && !stage.avatarUrl(row.key))A(item,small('未提供头像资源；使用名字首字'));
      if(cfg.view==='memes') { var badges=E('div','badges');['verdict','senders','days'].forEach(function(k){if(row[k]!==undefined)A(badges,pill(human(k)+' '+text(row[k],k)));});A(item,badges); }
      if(opt.showDetails!==false)detail(item,row,cfg.fields || []);
      A(list,item);
    });A(parent,list);
    if(p.groupBins && opt.showDetails!==false){A(parent,small('全群长度分布'));barChart(p.groupBins,parent,'columns');}
    if(p.types && opt.showDetails!==false){A(parent,small('类型构成'));barChart(p.types,parent);}
  }
  function svg(tag,attrs){var node=document.createElementNS('http://www.w3.org/2000/svg',tag);Object.entries(attrs || {}).forEach(function(pair){node.setAttribute(pair[0],String(pair[1]));});return node;}
  function trend(p,parent){
    var points=rows(p);if(!points.length){empty(parent);return;}
    var vals=points.map(function(r){return r.state ? null : numeric(r.value)?r.value:null;});
    if(!vals.some(function(v){return v!==null;})){empty(parent,'各时间点暂无可比较的数值');return;}
    var low=Math.min.apply(null,[0].concat(vals.filter(function(v){return v!==null;}))),high=Math.max.apply(null,[0].concat(vals.filter(function(v){return v!==null;}))),span=high-low || 1;
    var plot=svg('svg',{viewBox:'0 0 320 200',role:'img','aria-label':'按原时间顺序展示的趋势图'}),path='';
    [0,1,2,3,4].forEach(function(i){var y=12+i*38;A(plot,svg('line',{x1:38,x2:310,y1:y,y2:y,'class':'grid-line'}));var label=svg('text',{x:32,y:y+3,'text-anchor':'end','class':'axis-label'});label.textContent=text(high-i*span/4);A(plot,label);});
    points.forEach(function(r,i){var x=40+(points.length===1?130:i/(points.length-1)*268),y=164-((vals[i]===null?0:vals[i])-low)/span*152;
      if(vals[i]===null){path+=' ';return;}
      path+=(i===0 || vals[i-1]===null?' M ':' L ')+x+' '+y;
      var dot=svg('circle',{cx:x,cy:y,r:3,'class':'line-dot'}),title=svg('title');title.textContent=S(r.x || r.key)+'：'+value(r);A(dot,title);A(plot,dot);
      if(i===0 || i===points.length-1 || points.length<7){var label=svg('text',{x:x,y:188,'text-anchor':i===0?'start':i===points.length-1?'end':'middle','class':'axis-label'});label.textContent=S(r.x || r.key);A(plot,label);}
    });A(plot,svg('path',{d:path,'class':'trend-line'}));A(parent,plot);
    var table=E('details','data-table'),summary=E('summary','','查看 '+points.length+' 个时间点');A(table,summary);points.forEach(function(r){A(table,small(S(r.x || r.key)+' · '+value(r),r.state?'state':'table-row'));});A(parent,table);
    if(points.some(function(r){return r.counts && typeof r.counts==='object';})){
      A(parent,small('各期消息类型构成'));points.forEach(function(r){var line=E('div','stack-row');A(line,E('span','',S(r.x || r.key)));var total=Object.values(r.counts || {}).reduce(function(a,b){return a+(numeric(b)?b:0);},0),track=E('div','stack-track');Object.entries(r.counts || {}).forEach(function(pair,i){var bit=E('i');bit.style.width=(total?pair[1]/total*100:0)+'%';bit.style.background='hsl('+(210+i*39)%360+' 42% 50%)';bit.title=human(pair[0])+' '+pair[1];A(track,bit);});A(line,track);A(parent,line);});
    }
  }
  function heatmap(p,parent){
    var cells=p.cells || [];if(!cells.length){empty(parent);return;}
    if(!cells.some(function(r){return r.y!==undefined;})){var list=E('div','champions');cells.forEach(function(r){var card=E('div','champion');A(card,small(S(r.x || r.date)),E('strong','',S(r.label || r.name)),E('b','',value(r)));A(list,card);});A(parent,list);return;}
    var xs=Array.from(new Set(cells.map(function(r){return S(r.x);}))),ys=Array.from(new Set(cells.map(function(r){return S(r.y);}))),max=Math.max.apply(null,[1].concat(cells.map(function(r){return r.value || 0;}))),grid=E('div','heatmap');grid.style.setProperty('--cols',xs.length);
    A(grid,E('span'));xs.forEach(function(x){A(grid,E('span','heat-axis',x));});ys.forEach(function(y){A(grid,E('span','heat-axis',y));xs.forEach(function(x){var r=cells.find(function(c){return S(c.x)===x && S(c.y)===y;}),cell=E('div','heat-cell');if(r && numeric(r.value)){cell.style.setProperty('--heat',r.value/max);cell.title=x+' '+y+'：'+value(r);cell.setAttribute('aria-label',cell.title);}else{cell.classList.add('missing');cell.title='无记录';}A(grid,cell);});});A(parent,grid,small('浅 →︎ 深：数值由低到高；灰纹表示没有记录','axis-note'));
  }
  function graph(p,parent,opt){
    var nodes=p.nodes || [],edges=p.edges || [];if(!nodes.length){empty(parent);return;}
    if(opt.layout==='matrix'){
      var grid=E('div','matrix');grid.style.setProperty('--cols',nodes.length+1);A(grid,E('span'));nodes.forEach(function(n){A(grid,E('span','matrix-name',name(n)));});nodes.forEach(function(n){A(grid,E('span','matrix-name',name(n)));nodes.forEach(function(to){var edge=edges.find(function(e){return e.source===n.key && e.target===to.key;}),cell=E('div','matrix-cell',edge?text(edge.value == null ? 1 : edge.value):'·');cell.title=name(n)+' →︎ '+name(to)+(edge?'：'+text(edge.value == null ? 1 : edge.value):'：无边');if(edge)cell.classList.add('linked');A(grid,cell);});});A(parent,grid);
    }else{
      var plot=svg('svg',{viewBox:'0 0 340 340',role:'img','aria-label':'有向互动网络；位置不代表距离或关系强弱'}),positions={};
      nodes.forEach(function(n,i){var angle=(i/nodes.length)*Math.PI*2-Math.PI/2;positions[n.key]={x:170+122*Math.cos(angle),y:170+122*Math.sin(angle)};});
      edges.forEach(function(edge){var a=positions[edge.source],b=positions[edge.target];if(!a || !b)return;var line=svg('line',{x1:a.x,y1:a.y,x2:b.x,y2:b.y,'class':'edge','stroke-width':Math.min(4,1+Math.log1p(edge.value || 0)/2)}),tip=svg('title');tip.textContent=(edge.source_name || edge.source)+' →︎ '+(edge.target_name || edge.target)+'：'+text(edge.value == null ? 1 : edge.value);A(line,tip);A(plot,line);var theta=Math.atan2(b.y-a.y,b.x-a.x),x=b.x-12*Math.cos(theta),y=b.y-12*Math.sin(theta);A(plot,svg('path',{d:'M '+(x-5*Math.cos(theta-.5))+' '+(y-5*Math.sin(theta-.5))+' L '+x+' '+y+' L '+(x-5*Math.cos(theta+.5))+' '+(y-5*Math.sin(theta+.5)),'class':'arrow'}));});
      nodes.forEach(function(n){var at=positions[n.key],circle=svg('circle',{cx:at.x,cy:at.y,r:8,'class':'network-node'}),tip=svg('title');tip.textContent=name(n)+' · '+value(n);A(circle,tip);A(plot,circle);var label=svg('text',{x:at.x,y:at.y+(at.y<170?-15:23),'text-anchor':'middle','class':'node-name'});label.textContent=Array.from(name(n)).slice(0,6).join('');A(plot,label);});A(parent,plot);
    }
    A(parent,small(nodes.length+' 个节点 · '+edges.length+' 条边。位置用于排版，边宽随权重变化。','axis-note'));
    var table=E('details','data-table');A(table,E('summary','','查看关系明细'));edges.forEach(function(e){A(table,small((e.source_name || text(e.source))+' →︎ '+(e.target_name || text(e.target))+' · '+text(e.value == null ? 1 : e.value),'table-row'));});A(parent,table);
  }
  function cloud(p,parent){var words=p.words || [];if(!words.length){empty(parent);return;}var max=Math.max.apply(null,[1].concat(words.map(function(w){return Math.max(0,w.value || 0);}))),box=E('div','word-cloud');words.forEach(function(w){var item=E('span','word',S(w.word || w.label || w.key));item.style.setProperty('--weight',Math.sqrt(Math.max(0,w.value || 0)/max));item.title=value(w);A(item,E('small','',value(w)));A(box,item);});A(parent,box,small('字号表示词频；词语次序沿用分析结果。','axis-note'));}
  function pairs(p,parent,cfg,opt){var values=p.pairs || p.transitions || [];if(!values.length){empty(parent);return;}var list=E('div','pair-list');values.forEach(function(r){var card=E('article','pair-card');if(r.before!==undefined && r.after!==undefined){A(card,small(r.metric || name(r)),E('div','pair-names',text(r.before)+' →︎ '+text(r.after)),E('b',r.value<0?'negative':'',value(r)));}else{A(card,E('div','pair-names',S(r.fromName || r.a_name || text(r.from || r.a,'from') || name(r))+' →︎ '+S(r.toName || r.b_name || text(r.to || r.b,'to') || '')),E('b','',value(r)));}if(opt.showDetails!==false)detail(card,r,cfg.fields || ['shared','fresh','removed']);A(list,card);});A(parent,list);}
  function checks(p,parent){var box=E('dl','check-list');(p.checks || p.detail || []).forEach(function(r){A(box,E('dt','',S(r.label || r.key)),E('dd',r.ok===false?'check-warning':'',value(r)));if(r.hint)A(box,E('p','check-hint',r.hint));});if(!box.children.length)empty(parent);else A(parent,box);}
  function scalar(p,parent,cfg,opt){
    if(p.state){empty(parent,stateLabel(p)+' · '+value(p));return;}
    var block=E('div','hero-metric');A(block,E('strong','',value(p)));if(p.who)A(block,small(p.who,'record-who'));if(p.text)A(block,E('blockquote','record-text',p.text));A(parent,block);
    if(p.detail)checks({checks:p.detail},parent);if(opt.showDetails!==false)detail(parent,p,cfg.fields || []);
  }
  function comparison(p,parent,cfg,opt){
    if(!p.left || !p.right){empty(parent);return;}var grid=E('div','compare-grid');['left','right'].forEach(function(side){var row=p[side],card=E('div','compare-side '+side);A(card,small(row.label || row.name || (side==='left'?'前侧':'后侧')),E('strong','',value(row)));if(row.state)A(card,small(stateLabel(row),'state'));if(opt.showDetails!==false)detail(card,row,cfg.fields);if(row.rows)row.rows.forEach(function(pair){A(card,small((pair.fromName || '')+' →︎ '+(pair.toName || '')+' '+value(pair)));});A(grid,card);});A(parent,grid);if(p.delta)A(parent,small(p.delta,'compare-delta'));if(p.transitions)pairs({transitions:p.transitions},parent,cfg,opt);
  }
  function renderData(p,parent,cfg,opt){
    var env={sticker:function(key){return ((data.media||{}).images||{})[key]||'';},avatar:avatar,avatarUrl:function(key){return stage.avatarUrl(key);},detail:function(node,row,keys){if(opt.showDetails!==false)detail(node,row,keys);},name:function(pid){var member=data.roster.find(function(m){return m.pid===pid;});return member?member.name:S(pid);}};
    if(window.STANDARD_CHARTS && window.STANDARD_CHARTS.render(p,parent,cfg,opt,env)){
      if(opt.showDetails!==false){
        var all=rows(p).filter(function(r){return !r.state;}),isRank=p.prim==='rank'||p.prim==='person',shown=Math.max(1,Math.round(Number(opt.visibleCount)||(parent.closest('.slot')?3:6)));
        var visible=['value','label','name','key','rank','display'];
        if(cfg.view==='change')visible=visible.concat(['from','to','before','after','metric','unit','change']);
        if(cfg.view==='memes')visible=visible.concat(['text','count','senders','days']);
        if(cfg.itemId==='social.balance')visible=visible.concat(['a','b','forward','backward','balance']);
        var extraFields=(cfg.fields || []).filter(function(k){return !visible.includes(k)&& !/Pid$|^pid$|^uin$|^md5$/.test(k);});
        var hasExtra=extraFields.some(function(k){return all.some(function(row){return row[k]!==undefined;});}),detailCfg=Object.assign({},cfg,{fields:extraFields});
        if((isRank&&all.length>shown)||p.prim==='pairs'&&all.length>6||hasExtra){
          var more=E('details','chart-data-details'),label=isRank?(all.some(function(row){return row.rank!=null;})?'展开前 '+all.length+' 名':'展开 '+all.length+' 位成员')+(hasExtra?'与详细数据':''):p.prim==='pairs'?'展开 '+all.length+' 组记录':'查看补充数据';A(more,E('summary','',label));var loaded=false;
          more.addEventListener('toggle',function(){if(!more.open||loaded)return;loaded=true;if(isRank)ranking(Object.assign({},p,{rows:all}),more,detailCfg,opt);else if(p.prim==='pairs')pairs(p,more,detailCfg,opt);else all.forEach(function(row){var supplement=E('article','supplemental-row');A(supplement,E('h3','',name(row)));detail(supplement,row,extraFields);A(more,supplement);});});A(parent,more);
        }
      }
      return;
    }

    if(p.prim==='stat' || p.prim==='record')scalar(p,parent,cfg,opt);
    else if(p.prim==='meta')checks(p,parent);
    else if(p.prim==='compare')comparison(p,parent,cfg,opt);
    else if(p.prim==='graph')graph(p,parent,opt);
    else if(p.prim==='cloud')cloud(p,parent);
    else if(p.prim==='calendar')heatmap(p,parent);
    else if(p.prim==='series')trend(p,parent);
    else if(p.prim==='pairs')pairs(p,parent,cfg,opt);
    else if(p.prim==='dist')barChart(p.bins || [],parent,cfg.view==='columns'?'columns':'bars');
    else ranking(Object.assign({},p,{rows:rows(p).slice(0,Math.max(1,Math.round(Number(opt.visibleCount)||(parent.closest('.slot')?3:6))))}),parent,cfg,opt);
  }
  function analysis(instance){var cfg=profile(instance),opt=options(instance),p=pof(instance),box=E('article','module analysis-module');box.dataset.view=cfg.view;box.dataset.output=instance.source || '';box.dataset.density=opt.density || 'comfortable';cfg.itemId=(instance.source || '').split('::')[0];heading(box,opt.title || cfg.title,opt.showDescription===false?'':cfg.description);if(opt.story)A(box,E('p','story-lead',opt.story));var content=E('div','module-body');renderData(p,content,cfg,opt);A(box,content);if(window.STANDARD_PERSONAL)window.STANDARD_PERSONAL.attach(box,instance.source || '');if(p.note)A(box,small(p.note,'module-note'));return box;}
  function special(instance){var opt=options(instance),kind=(manifest.modules[instance.module] || {}).renderer,box=E('article','module special '+kind);
    if(kind==='cover'){
      box.style.setProperty('--accent',opt.accent || '#2563eb');A(box,small(opt.edition,'eyebrow'),E('h1','',data.group.name || '群聊'),E('h2','cover-title',opt.title || '群聊报告'),small(opt.subtitle,'cover-subtitle'));
      var range=data.group.selectedRange || data.group.range || [];A(box,E('div','cover-line'),small(range.join(' — '),'range'));var faces=E('div','cover-faces');data.roster.slice().sort(function(a,b){return (b.messages||0)-(a.messages||0);}).slice(0,18).forEach(function(m){A(faces,avatar({key:m.pid,name:m.name}));});A(box,faces);var stats=E('div','metrics');metric(stats,'纳入分析',text(data.group.analyzedMessages)+' 条');metric(stats,'参与成员',text(data.roster.length)+' 人');A(box,stats,small('按实际导出记录统计 · 可在编辑器中调整范围与内容','cover-foot'));
    }else if(kind==='summary'){
      heading(box,opt.title,'基础数字与数据范围');var body=E('div','module-body');Object.entries(instance.inputs || {}).forEach(function(pair){var section=E('section','summary-block');A(section,small({volume:'消息',span:'时间',resources:'媒体资源'}[pair[0]],'eyebrow'));checks(pair[1],section);A(body,section);});A(box,body);
    }else if(kind==='section'){A(box,small(String(opt.number).padStart(2,'0'),'chapter-number'),E('h1','',opt.title),small(opt.subtitle));}
    else if(kind==='capabilities'){
      heading(box,opt.title,opt.note);var marker=E('div','shared-marker',opt.style==='solid'?'●':'○');marker.dataset.share='standard-marker';marker.dataset.animate=opt.animate===false?'false':'true';marker.dataset.duration=numeric(opt.duration)?String(opt.duration):'350';marker.style.color=opt.color;marker.style.marginTop=(Number(opt.strength)||0)*2+'px';A(box,marker);box.style.setProperty('--duration',(opt.animate===false?0:Number(opt.duration)||350)+'ms');A(box,small('此处是可编辑的演示刻度，不代表分析数据。','module-note'));
    }else{A(box,small('END / 阅读说明','eyebrow'),E('h1','',opt.title || '感谢阅读'),small(opt.note),E('div','closing-rule'));var badges=E('div','badges');A(badges,pill('数据与版式独立'),pill('离线可阅读'),pill('实例独立编辑'));A(box,badges);}
    return box;
  }
  function insertCopy(node,instance,owner){
    var copy=instance.copy;if(!copy)return;var texts=copy.texts[owner||'']||{};
    Object.keys(copy.slots).forEach(function(key){
      var value=texts[key];if(!value)return;
      var p=E('p','ai-copy',value);p.dataset.copySlot=key;
      var fallback=node.querySelector('.story-lead,.cover-subtitle,:scope > .muted:not(.eyebrow),.personal-chapter > .personal-copy');
      var head=node.querySelector('.module-head,.personal-chapter > h2,h1');
      if(fallback&&copy.slots[key].position==='after-heading')fallback.replaceWith(p);
      else if(head&&head.parentNode)head.parentNode.insertBefore(p,head.nextSibling);
      else A(node,p);
    });
  }
  function draw(instance){
    if((manifest.modules[instance.module]||{}).scope==='person')return window.STANDARD_PERSONAL.render(instance,stage.layout.scope==='person'?window.STANDARD_PERSONAL.previewMember:null);
    if((manifest.modules[instance.module]||{}).renderer==='recap')return window.QQ_RECAP.render(instance);
    var renderer=(manifest.modules[instance.module]||{}).renderer,node=renderer==='analysis'?analysis(instance):special(instance);
    insertCopy(node,instance,'');node.dataset.mod=instance.module;return node;
  }
  function sceneNode(scene, last){
    var page=drawScene(scene);
    if(last)A(page.querySelector('.pr-page-foot')||page,U.reportCredit(data.attribution));
    return page;
  }
  function drawScene(scene){if(scene.modules.length===1&&String((manifest.modules[scene.modules[0].module]||{}).renderer||'').indexOf('personal-recap.')===0)return window.QQ_PERSONAL_RECAP.scene(scene,draw);if(scene.modules.length===1&&(manifest.modules[scene.modules[0].module]||{}).renderer==='recap')return window.QQ_RECAP.scene(scene,draw);var page=E('section','sc');page.dataset.scene=scene.id;page.dataset.tier=scene.tier;page.dataset.m=scene.motion.css;page.dataset.gb=scene.groupBoundary;page.dataset.group=scene.group;
    var duration=(scene.motion.params || {}).duration;page.style.setProperty('--duration',(numeric(duration)?duration:300)+'ms');
    var head=E('div','page-head');A(head,E('span','',manifest.name),E('span','',((manifest.groups || {})[scene.group] || {}).name || ((manifest.modules[(scene.modules.find(function(m){return m.module;})||{}).module]||{}).scope==='person'?'个人故事':'群聊观察')));A(page,head);
    var main=E('div',scene.background?'scene-body row-slots':'scene-body');
    if(scene.background){main.dataset.bg=scene.background.module;main.style.setProperty('--slots',scene.modules.length);scene.modules.forEach(function(inst,i){var slot=E('div','slot');slot.dataset.slot=i;if(inst.module)A(slot,draw(inst));else slot.classList.add('empty-slot');A(main,slot);});}else scene.modules.forEach(function(inst){if(inst.module)A(main,draw(inst));});A(page,main);var foot=E('footer','page-foot');A(foot,E('span','',data.group.name || '群聊报告'),E('span','',scene.no));A(page,foot);return page;
  }
  function render(snapshot,theme,layout){destroy();data=snapshot;data.roster=data.roster || [];manifest=theme;stage=window.QQ_STAGE;if(window.QQ_RECAP)window.QQ_RECAP.init(data,manifest,stage);if(window.STANDARD_PERSONAL)window.STANDARD_PERSONAL.init(data,{avatar:avatar,sceneNode:sceneNode,observe:function(p){if(observer)observer.observe(p);},unobserve:function(p){if(observer)observer.unobserve(p);},copy:insertCopy,manifest:manifest,layout:layout.scope==='person'?layout:data.personalLayout});if(layout.scope==='person'){var pid=layout.member||(data.roster[0]||{}).pid;window.STANDARD_PERSONAL.previewMember=pid;}var deck=document.getElementById('deck');U.clear(deck);var pages=layout.scenes.map(function(scene,index,scenes){return sceneNode(scene,index===scenes.length-1);});pages.forEach(function(page){A(deck,page);});
    observer=new IntersectionObserver(function(entries){entries.forEach(function(entry){if(entry.isIntersecting)entry.target.classList.add('is-in');});},{threshold:.15});pages.forEach(function(page){observer.observe(page);});
    var nav=document.getElementById('navigation');if(nav){U.clear(nav);var details=E('details','contents'),summary=E('summary','','目录'),list=E('div','contents-list');A(details,summary);var groups=new Set();layout.scenes.forEach(function(scene,i){if(groups.has(scene.group))return;groups.add(scene.group);var button=E('button','',((manifest.groups || {})[scene.group] || {}).name || '报告内容');button.type='button';button.onclick=function(){stage.goTo(i);details.open=false;};A(list,button);});A(details,list);A(nav,details);}
    if(stage.onPageChange)stage.onPageChange(pageTransition);
    if(stage.onBeforePageChange)stage.onBeforePageChange(beforeTransition);
  }
  function beforeTransition(event){
    if(stage.layout.viewport==='flat'||document.body.classList.contains('personal-route'))return;
    if(Math.abs(event.to-event.from)===1)window.QQ_RECAP_MOTION.prepare(event.fromEl,event.toEl);
    else window.QQ_RECAP_MOTION.reset();
  }
  function pageTransition(event){
    if(document.body.classList.contains('personal-route'))return;
    if(event.toEl&&event.toEl.matches('.recap-sc,.pr-sc')){
      if(event.toEl.dataset.entrance!=='ready')window.QQ_RECAP_MOTION.enter(event.toEl);
      return;
    }
    sharedTransition(event);if(!event.toEl||window.matchMedia('(prefers-reduced-motion: reduce)').matches)return;
    var node=event.toEl.querySelector('.scene-body,.rc-story');if(node&&node.animate){var previous=node.getAnimations();previous.forEach(function(a){a.cancel();});node.animate([{opacity:.15,transform:'translateY('+(event.direction==='prev'?-22:22)+'px)'},{opacity:1,transform:'translateY(0)'}],{duration:420,easing:'cubic-bezier(.2,.7,.2,1)'});}
  }
  function sharedTransition(event){
    if(!event.toEl || event.toEl.dataset.m!=='shared' || event.from<0 || !event.fromEl.querySelector('[data-share]'))return;
    var shared=stage.measureShared('standard-marker',{from:event.from,to:event.to});
    if(!shared || window.matchMedia('(prefers-reduced-motion: reduce)').matches)return;
    var dx=shared.fromRect.left-shared.toRect.left,dy=shared.fromRect.top-shared.toRect.top;
    if(shared.toEl.dataset.animate==='false')return;
    if(shared.toEl.animate)shared.toEl.animate([{transform:'translate('+dx+'px,'+dy+'px)'},{transform:'translate(0,0)'}],{duration:Number(shared.toEl.dataset.duration) || 0});
  }
  function destroy(){if(window.QQ_RECAP)window.QQ_RECAP.destroy();if(window.STANDARD_PERSONAL)window.STANDARD_PERSONAL.destroy();if(window.STANDARD_CHARTS)window.STANDARD_CHARTS.dispose();if(observer){observer.disconnect();observer=null;}cleanup.forEach(function(fn){if(typeof fn==='function')fn();});cleanup=[];}
  window.QQ_THEME={render:render,destroy:destroy};
  if(window.__REPORT_BOOT_MANUAL__ && window.QQ_STAGE)window.QQ_STAGE.start();
})();
