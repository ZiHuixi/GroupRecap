/* Interactive presentation layer. Receives composed payloads; never reads raw messages. */
(function () {
  'use strict';
  var lib=window.QQ_CHARTS,U=window.QQ_UTIL,E=U.el,A=U.add,records=[],palette=['#4775df','#36a89a','#eeaa52','#a28ad6','#e07b90','#79a9c9'];
  var theme={fontFamily:'system-ui, -apple-system, Microsoft YaHei, sans-serif',color:'#53627b',fontSize:12};
  function number(v){return typeof v==='number' && isFinite(v);}
  function fmt(v){return number(v)?v.toLocaleString('zh-CN',{maximumFractionDigits:3}):U.s(v);}
  function title(row){return U.s(row.name || row.x || (typeof row.label==='string'?row.label:'') || row.word || row.text || row.key);}
  function metric(row){return U.s(row.display) || fmt(row.value);}
  function svgText(v){return String(v).replace(/[{}]/g,'');}
  function hint(parent,message){A(parent,E('p','interaction-hint',message));}
  function note(parent,message){A(parent,E('p','chart-selection',message));}
  function button(label,action){var el=E('button','chart-button',label);el.type='button';el.onclick=action;return el;}
  function rows(p){return p.rows || p.bins || p.points || p.words || p.pairs || p.cells || [];}
  function base(){return {animation:!window.matchMedia('(prefers-reduced-motion: reduce)').matches,color:palette,textStyle:theme,animationDuration:450,animationDurationUpdate:280,aria:{enabled:true},tooltip:{triggerOn:'click|mousemove',confine:true,renderMode:'richText',backgroundColor:'#fff',borderColor:'#dce4ef',textStyle:{color:'#263651',fontSize:12},extraCssText:''}};}
  function chart(parent,option,config){
    config=config || {};var node=E('div','interactive-chart '+(config.className || ''));node.setAttribute('role','img');node.setAttribute('aria-label',config.label || '可点按查看详情的交互图表');node.dataset.chart=config.kind || 'chart';A(parent,node);
    var record={node:node,option:Object.assign(base(),option),chart:null,listeners:[],onReady:config.onReady};records.push(record);
    function ensure(){if(record.chart || !node.isConnected || node.clientWidth<2)return;record.chart=lib.init(node,null,{renderer:'svg',useCoarsePointer:true,pointerSize:44});record.chart.setOption(record.option);record.listeners.forEach(function(pair){record.chart.on(pair[0],pair[1]);});if(record.onReady)record.onReady(record.chart);}
    var visible=new IntersectionObserver(function(entries){entries.forEach(function(entry){if(entry.isIntersecting)ensure();else if(record.chart){record.option=record.chart.getOption();record.chart.dispose();record.chart=null;}});},{rootMargin:'700px'});visible.observe(node);record.visible=visible;
    var resize=new ResizeObserver(function(){if(record.chart)record.chart.resize();});resize.observe(node);record.resize=resize;
    return {on:function(name,fn){record.listeners.push([name,fn]);if(record.chart)record.chart.on(name,fn);},set:function(next){record.option=Object.assign({},record.option,next);if(record.chart)record.chart.setOption(record.option,{notMerge:true});},action:function(action){ensure();if(record.chart)record.chart.dispatchAction(action);},ready:ensure,node:node};
  }
  function dispose(){records.forEach(function(r){r.visible.disconnect();r.resize.disconnect();if(r.chart)r.chart.dispose();});records=[];}
  function disposeWithin(root){records=records.filter(function(r){if(!root.contains(r.node))return true;r.visible.disconnect();r.resize.disconnect();if(r.chart)r.chart.dispose();return false;});}
  function selectedHero(parent){var hero=E('div','selected-hero');A(parent,hero);return function(label,big,sub){U.clear(hero);A(hero,E('p','hero-kicker',label),E('strong','hero-number',big));if(sub)A(hero,E('p','hero-explanation',sub));};}
  function chips(parent,choices,action){var strip=E('div','chart-switches');choices.forEach(function(choice,i){var b=button(choice.label,function(){Array.from(strip.children).forEach(function(c){c.setAttribute('aria-pressed','false');});b.setAttribute('aria-pressed','true');action(choice.value);});b.setAttribute('aria-pressed',i===0?'true':'false');A(strip,b);});A(parent,strip);return strip;}
  function temporal(p,parent,cfg){
    var all=rows(p);if(!all.length)return false;
    var hour=/Hour|\.hour|\.byHour/.test(cfg.itemId),week=/weekday|byWeek/.test(cfg.itemId),peak=all.reduce(function(best,r){return number(r.value) && (!best || r.value>best.value)?r:best;},null);
    var hero=selectedHero(parent);hero(hour?(cfg.personal?'你的时钟，最常亮在这里':'这个群的热闹时刻'):'这一段最突出',peak?title(peak):'暂无数值',peak?metric(peak):'');
    var status=E('p','chart-selection','轻点图形，看看每个时段的故事');
    var ctl,view=hour?'clock':cfg.itemId==='time.month'?'bar':'line';
    function opts(){
      var categories=all.map(function(r){return svgText(r.x || r.key || r.label);}),vals=all.map(function(r){return r.state || !number(r.value)?null:r.value;});
      if(view==='clock')return {grid:[],xAxis:[],yAxis:[],polar:{radius:['22%','75%'],center:['50%','50%']},angleAxis:{type:'category',data:categories,startAngle:90,clockwise:true,axisLine:{show:false},axisTick:{show:false},axisLabel:{interval:0,fontSize:11,color:'#6d7c92',formatter:function(v,i){return i%6===0?String(i).padStart(2,'0')+':00':'';}}},radiusAxis:{show:false,min:0},series:[{type:'bar',coordinateSystem:'polar',name:cfg.title,roundCap:true,barWidth:'65%',data:vals.map(function(v,i){return {value:v,itemStyle:{color:i<6?'#a7a1d4':i<12?'#eab76b':i<18?'#5bb4a5':'#5b80d0'}};}),emphasis:{focus:'self',itemStyle:{color:'#294fba'}}}],tooltip:{trigger:'item',formatter:function(item){return categories[item.dataIndex]+'\n'+metric(all[item.dataIndex]);}},dataZoom:[]};
      return {polar:[],angleAxis:[],radiusAxis:[],grid:{left:42,right:15,top:24,bottom:all.length>10?64:38},xAxis:{type:'category',data:categories,boundaryGap:week,axisLine:{lineStyle:{color:'#d6dfec'}},axisTick:{show:false},axisLabel:{fontSize:11,interval:week?0:Math.max(0,Math.floor(all.length/6)-1)}},yAxis:{type:'value',min:vals.some(function(v){return number(v) && v<0;})?undefined:0,splitNumber:3,axisLabel:{fontSize:10,formatter:function(v){return Math.abs(v)>=10000?(v/10000).toFixed(1)+'万':fmt(v);}},splitLine:{lineStyle:{color:'#edf1f7'}}},dataZoom:all.length>10?[{type:'slider',bottom:10,height:18,start:0,end:100,showDetail:false,borderColor:'transparent',fillerColor:'#4775df20',moveHandleSize:6},{type:'inside',zoomOnMouseWheel:false,moveOnMouseMove:false}]:[],series:[{type:week||view==='bar'?'bar':'line',name:cfg.title,data:vals,symbol:'circle',symbolSize:7,showSymbol:all.length<35,connectNulls:false,lineStyle:{width:3},areaStyle:week||view==='bar'?undefined:{color:new lib.graphic.LinearGradient(0,0,0,1,[{offset:0,color:'#4775df45'},{offset:1,color:'#4775df02'}])},itemStyle:{color:'#5b80d0',borderRadius:week||view==='bar'?[6,6,0,0]:undefined},emphasis:{focus:'series'},barMaxWidth:24}],tooltip:{trigger:'axis',formatter:function(items){var first=Array.isArray(items)?items[0]:items;return title(all[first.dataIndex])+'\n'+metric(all[first.dataIndex]);}}};
    }
    if(hour)chips(parent,[{label:'一天的节律',value:'clock'},{label:'时间曲线',value:'line'}],function(value){view=value;ctl.set(opts());});
    ctl=chart(parent,opts(),{kind:hour?'rhythm':'timeline',className:hour?'rhythm-chart':'trend-chart',label:cfg.title+'，点按查看各时段，时间曲线可拖动下方范围条'});
    ctl.on('click',function(event){var row=all[event.dataIndex];if(row){var total=all.reduce(function(n,r){return n+(number(r.value)?r.value:0);},0),share=total?row.value/total:0;hero(hour?'这一小时的聊天':title(row),metric(row),title(row));status.textContent='已选 '+title(row)+' · '+metric(row)+(hour?' · 占全部时段 '+fmt(share*100)+'% · 约为各小时均量的 '+fmt(share*all.length)+' 倍':'');}});A(parent,status);hint(parent,hour?'点一格看时段 · 切换曲线可拖动范围条':'点按看详情'+(all.length>10?' · 拖动范围条放大一段时间':''));return true;
  }
  function ranking(p,parent,cfg,env){
    var all=rows(p),usable=all.filter(function(r){return number(r.value) && !r.state;});if(!usable.length)return false;
    var compact=!!parent.closest('.slot'),show=usable.slice(0,cfg.visibleCount || (compact?3:6)),kind=cfg.itemId==='msg.count'?'podium':/avgChars|average/.test(cfg.itemId)?'voices':/night|early/.test(cfg.itemId)?'night':cfg.subject==='person'?'lollipop':'ordinary';
    var board=E('div','avatar-ranking '+kind);board.dataset.rankStyle=kind;
    var max=Math.max.apply(null,show.map(function(r){return Math.abs(r.value);}));
    function person(row,index){var line=E('div','portrait-rank'),head=E('div','portrait-head');
      if(env && cfg.subject==='person')A(head,env.avatar(row));else A(head,E('span','rank-medal',row.rank || index+1));
      var caption=E('div','portrait-caption');A(caption,E('strong','',title(row)),E('span','portrait-place','第 '+(row.rank || index+1)+' 名'));A(head,caption,E('b','portrait-number',metric(row)));A(line,head);
      var track=E('div','portrait-track'),fill=E('i'),ascending=cfg.rule&&cfg.rule.rank==='asc';fill.style.width=(max?(ascending?Math.max(.03,1-Math.abs(row.value)/max):Math.abs(row.value)/max)*100:0)+'%';if(row.value<0)fill.className='negative';A(track,fill);A(line,track);
      if(ascending)A(line,E('p','interaction-hint','数值越小越靠前；轨道表示相对较短程度'));
      if(row.target)A(line,E('p','interaction-hint','主要对象：'+env.name(row.target)+(row.targetTimes!==undefined?' · '+fmt(row.targetTimes)+' 次':'')));
      if(cfg.itemId==='social.replySent'&&row.share!==undefined)A(line,E('p','interaction-hint','占自己的发言 '+fmt(row.share*100)+'%；本榜按回复条数排序。'));
      if(cfg.itemId==='rel.replyTendency'&&row.count!==undefined)A(line,E('p','interaction-hint','实际发出 '+fmt(row.count)+' 条引用回复；本榜按占比排序，非熟人偏好。'));
      if(row.quietHours!==undefined)A(line,E('p','interaction-hint','发言之后的独立沉默区间：'+fmt(row.quietHours)+' 小时 · '+fmt(row.quietSegments)+' 段；不表示由 TA 造成。'));
      if(row.text&&window.STANDARD_STORIES)window.STANDARD_STORIES.excerpt(line,row.text,row.truncated);
      return line;
    }
    if(kind==='podium' && !compact){var podium=E('div','podium-portraits');show.slice(0,3).forEach(function(row,i){var card=E('div','podium-person place-'+(i+1));A(card,E('span','podium-medal',String(row.rank || i+1).padStart(2,'0')),env.avatar(row),E('strong','',title(row)),E('b','',metric(row)));A(podium,card);});A(board,podium);show.slice(3).forEach(function(row,i){A(board,person(row,i+3));});}
    else show.forEach(function(row,i){A(board,person(row,i));});
    A(parent,board);if(!compact)hint(parent,'展示前 '+show.length+' 名 · 名次与数值沿用本项统计口径');return true;
  }
  function distribution(p,parent,cfg){
    var entries=rows(p);if(!entries.length)return false;var valid=entries.filter(function(r){return number(r.value);});if(!valid.length)return false;
    if(cfg.view==='composition')return composition(p,parent,cfg);
    var hero=selectedHero(parent),top=valid.reduce(function(a,b){return b.value>a.value?b:a;});hero('最常出现的是',title(top),metric(top));
    var ctl=chart(parent,{grid:{left:100,right:22,top:20,bottom:22},xAxis:{type:'value',splitNumber:3,axisLabel:{fontSize:10},splitLine:{lineStyle:{color:'#edf1f7'}}},yAxis:{type:'category',data:entries.map(function(r){return svgText(r.x || r.label || r.key);}),inverse:true,axisLine:{show:false},axisTick:{show:false},axisLabel:{fontSize:11,width:88,overflow:'truncate'}},series:[{type:'bar',data:entries.map(function(r,i){return {value:number(r.value)?r.value:null,itemStyle:{color:palette[i%palette.length],borderRadius:[0,7,7,0]}};}),barMaxWidth:22,emphasis:{focus:'self'}}],tooltip:{trigger:'item',formatter:function(e){return title(entries[e.dataIndex])+'\n'+metric(entries[e.dataIndex]);}}},{kind:'distribution',className:'distribution-chart'});
    ctl.node.style.height=Math.min(395,Math.max(180,entries.length*30+40))+'px';ctl.on('click',function(e){var row=entries[e.dataIndex];if(row)hero('你选中的分组',title(row),metric(row));});hint(parent,'点按分组查看精确值；分桶顺序保持分析口径');return true;
  }
  function composition(p,parent,cfg){
    var entries=rows(p).filter(function(r){return number(r.value) && r.value>=0;});if(!entries.length)return false;var total=entries.reduce(function(sum,r){return sum+r.value;},0),top=entries.reduce(function(a,b){return b.value>a.value?b:a;}),hero=selectedHero(parent);hero('这一部分的主角',title(top),metric(top));
    var ctl=chart(parent,{tooltip:{trigger:'item',formatter:function(e){return title(entries[e.dataIndex])+'\n'+metric(entries[e.dataIndex])+'\n图中占比 '+e.percent+'%';}},legend:{show:false},series:[{type:'pie',stillShowZeroSum:false,selectedMode:'single',radius:['48%','78%'],center:['50%','48%'],padAngle:3,minAngle:0,itemStyle:{borderRadius:6,borderColor:'#fff',borderWidth:2},label:{show:false},emphasis:{scaleSize:8},data:entries.map(function(r){return {name:svgText(title(r)),value:r.value};})}]},{kind:'composition',className:'donut-chart'});
    var legend=E('div','chart-legend');entries.forEach(function(r,i){var item=button('',function(){ctl.action({type:'select',seriesIndex:0,dataIndex:i});hero('你选中的部分',title(r),metric(r));});var swatch=E('i');swatch.style.background=palette[i%palette.length];A(item,swatch,E('span','',title(r)),E('b','',total?(r.value/total*100).toFixed(1)+'%':'—'));A(legend,item);});A(parent,legend);ctl.on('click',function(e){var row=entries[e.dataIndex];if(row)hero('你选中的部分',title(row),metric(row));});hint(parent,'点按扇区或图例，看看每一部分');return true;
  }
  function pairNames(row,env){return [row.a_name || row.fromName || (env?env.name(row.a || row.from):row.a || row.from),row.b_name || row.toName || (env?env.name(row.b || row.to):row.b || row.to)];}
  function balance(p,parent,cfg,env){
    var list=p.pairs || [];if(!list.length)return false;var panel=E('div','balance-story');A(parent,panel);var current=0,ctl;
    function paint(index){current=index;var row=list[index],names=pairNames(row,env),max=Math.max(row.forward || 0,row.backward || 0,1);U.clear(panel);
      var people=E('div','balance-people');names.forEach(function(who,i){var person=E('div','balance-person'),avatar=env.avatar({key:i===0?row.a:row.b,name:who});A(person,avatar,E('strong','',who));A(people,person);});A(panel,people);
      var score=E('div','balance-score');A(score,E('strong','',Math.round(row.balance*100)+'%'),E('span','','有来有回'));A(panel,score);
      var flow=E('div','balance-flows');[[row.forward,names[0]+' → '+names[1],'forward'],[row.backward,names[1]+' → '+names[0],'backward']].forEach(function(item){var line=E('div','flow '+item[2]),label=E('div','flow-label');A(label,E('span','',item[1]),E('b','',fmt(item[0])+' 次'));var track=E('div','flow-track'),fill=E('i');fill.style.width=item[0]/max*100+'%';A(track,fill);A(line,label,track);A(flow,line);});A(panel,flow,E('p','balance-explanation','对等度取双向数量的较小值 ÷ 较大值；它描述互动方向，不代表关系好坏。'));
    }
    paint(0);var pager=E('div','pair-pager'),counter=E('span','', '1 / '+list.length);A(pager,button('上一组',function(){paint((current+list.length-1)%list.length);counter.textContent=current+1+' / '+list.length;}),counter,button('下一组',function(){paint((current+1)%list.length);counter.textContent=current+1+' / '+list.length;}));A(parent,pager);
    var values=list.map(function(r,i){return {value:[r.balance*100,r.forward+r.backward],symbolSize:Math.min(32,10+Math.sqrt(r.forward+r.backward)),name:svgText(pairNames(r,env).join(' ↔ ')),pairIndex:i};});
    ctl=chart(parent,{grid:{left:48,right:18,top:12,bottom:28},xAxis:{type:'value',min:80,max:100,name:'对等度（80%以上）',nameLocation:'middle',nameGap:24,axisLabel:{fontSize:10,formatter:'{value}%'},splitLine:{lineStyle:{color:'#edf1f7'}}},yAxis:{type:'value',name:'双向互动',axisLabel:{fontSize:10},splitNumber:2,splitLine:{lineStyle:{color:'#edf1f7'}}},tooltip:{trigger:'item',formatter:function(e){var r=list[e.data.pairIndex];return pairNames(r,env).join(' ↔ ')+'\n'+fmt(r.forward)+' ↔ '+fmt(r.backward)+' 次\n对等 '+Math.round(r.balance*100)+'%';}},series:[{type:'scatter',data:values,itemStyle:{color:'#5b80d0',opacity:.75},emphasis:{scale:1.25,itemStyle:{color:'#2aa79a'}}}]},{kind:'balance',className:'balance-scatter',label:'每个圆点是一对成员；横向越靠右越对等，纵向越高互动越多'});
    ctl.on('click',function(e){paint(e.data.pairIndex);counter.textContent=current+1+' / '+list.length;});hint(parent,'展示当前结果的 '+list.length+' 组 · 点按圆点或左右切换看故事');return true;
  }
  function network(p,parent,cfg,opt,env){
    var nodes=p.nodes || [],edges=p.edges || [];if(!nodes.length)return false;
    var byId=new Map(nodes.map(function(n){return [n.key,n];})),neighbors=new Map(),weight=new Map();
    edges.forEach(function(e){if(!byId.has(e.source)||!byId.has(e.target))return;[e.source,e.target].forEach(function(key){if(!neighbors.has(key))neighbors.set(key,[]);neighbors.get(key).push(e);weight.set(key,(weight.get(key)||0)+Math.abs(e.value || 0));});});
    var order=nodes.slice().sort(function(a,b){return (weight.get(b.key)||0)-(weight.get(a.key)||0);}),focus=order[0].key,mode=opt.layout || 'ego',ctl;
    var search=E('input','network-search');search.type='search';search.placeholder='找一个成员，看看 TA 的关系';search.setAttribute('aria-label','查找关系成员');var matches=E('div','network-matches'),status=E('p','network-selection');A(parent,search,matches);
    function choose(key){focus=key;search.value=title(byId.get(key));U.clear(matches);ctl.set(option());}
    search.oninput=function(){U.clear(matches);var query=search.value.trim().toLocaleLowerCase();if(!query)return;order.filter(function(n){return title(n).toLocaleLowerCase().includes(query);}).slice(0,8).forEach(function(n){A(matches,button(title(n),function(){choose(n.key);}));});};
    function subset(){
      var incident=(neighbors.get(focus)||[]).slice().sort(function(a,b){return Math.abs(b.value || 0)-Math.abs(a.value || 0);});
      var ids=new Set([focus]);if(mode==='ego')incident.forEach(function(e){if(ids.size<13){ids.add(e.source);ids.add(e.target);}});else order.forEach(function(n){if(ids.size<20)ids.add(n.key);});
      var visible=Array.from(ids).map(function(key){return byId.get(key);}),links=(mode==='ego'?incident:edges).filter(function(e){return ids.has(e.source)&&ids.has(e.target);}).slice().sort(function(a,b){return Math.abs(b.value || 0)-Math.abs(a.value || 0);}).slice(0,60);
      return {nodes:visible,edges:links};
    }
    function option(){var part=subset(),visible=part.nodes,links=part.edges,index=new Map(visible.map(function(n,i){return [n.key,i];}));status.textContent='全图 '+nodes.length+' 人、'+edges.length+' 条关系 · 当前 '+visible.length+' 人、'+links.length+' 条。'+(mode==='ego'?'只看 '+title(byId.get(focus))+' 的主要关系。':'仅呈现主要成员，避免拥挤。');
      if(mode==='matrix')return {xAxis:{type:'category',data:visible.map(title),axisLabel:{rotate:50,fontSize:10,width:45,overflow:'truncate'}},yAxis:{type:'category',data:visible.map(title),inverse:true,axisLabel:{fontSize:10,width:50,overflow:'truncate'}},grid:{left:58,right:12,top:20,bottom:65},visualMap:{show:false,min:0,max:Math.max.apply(null,[1].concat(links.map(function(e){return e.value||0;}))),inRange:{color:['#edf3fc','#4775df']}},tooltip:{formatter:function(e){return e.data.fromName+' → '+e.data.toName+'\n'+fmt(e.data.value[2]);}},series:[{type:'heatmap',data:links.map(function(e){return {value:[index.get(e.target),index.get(e.source),e.value || 0],fromName:title(byId.get(e.source)),toName:title(byId.get(e.target))};}),itemStyle:{borderWidth:1,borderColor:'#fff'}}]};
      return {xAxis:[],yAxis:[],visualMap:[],tooltip:{formatter:function(e){return e.dataType==='edge'?e.data.fromName+' → '+e.data.toName+'\n'+fmt(e.data.value):e.data.name;}},series:[{type:'graph',layout:'none',roam:true,animation:false,edgeSymbol:['none','arrow'],edgeSymbolSize:5,data:visible.map(function(n,i){var center=mode==='ego'&&n.key===focus,angle=(mode==='ego'?i-1:i)/Math.max(visible.length-(mode==='ego'?1:0),1)*Math.PI*2-Math.PI/2,who=env.avatarUrl(n.key);return {id:n.key,name:svgText(title(n)),x:center?170:170+122*Math.cos(angle),y:center?170:170+122*Math.sin(angle),symbol:who?'image://'+who:'circle',symbolSize:center?44:28,itemStyle:{color:palette[i%palette.length]},label:{show:true,fontSize:11,position:'bottom',formatter:function(e){return Array.from(e.name).slice(0,6).join('');}},emphasis:{focus:'adjacency'}};}),links:links.map(function(e){return {source:e.source,target:e.target,value:e.value || 0,fromName:title(byId.get(e.source)),toName:title(byId.get(e.target)),lineStyle:{width:Math.min(4,1+Math.log1p(Math.abs(e.value||0))),opacity:.35,curveness:.12}};}),lineStyle:{color:'#91a4c5'},emphasis:{lineStyle:{opacity:1}}}]};
    }
    var switches=chips(parent,[{label:'成员关系',value:'ego'},{label:'关系概览',value:'overview'},{label:'局部矩阵',value:'matrix'}],function(value){mode=value;ctl.set(option());});Array.from(switches.children).forEach(function(b,i){b.setAttribute('aria-pressed',['ego','overview','matrix'][i]===mode?'true':'false');});
    ctl=chart(parent,option(),{kind:'network',className:'network-chart',label:cfg.title+'，显示有限成员的局部关系，可查找成员'});ctl.on('click',function(e){if(e.dataType==='node')choose(e.data.id);});A(parent,status);hint(parent,'找成员或点头像切换中心 · 局部看关系，拖动可移动视图');return true;
  }
  function heatmap(p,parent,cfg){
    var cells=p.cells || [];if(!cells.length || !cells.some(function(r){return r.y!==undefined;}))return false;
    var xs=Array.from(new Set(cells.map(function(r){return U.s(r.x);}))).sort(function(a,b){var weekdays=['周一','周二','周三','周四','周五','周六','周日'];return weekdays.includes(a)&&weekdays.includes(b)?weekdays.indexOf(a)-weekdays.indexOf(b):a.localeCompare(b,'zh-CN',{numeric:true});}),ys=Array.from(new Set(cells.map(function(r){return U.s(r.y);}))).sort(function(a,b){var x=parseInt(a,10),y=parseInt(b,10);return number(x)&&number(y)?x-y:a.localeCompare(b,'zh-CN',{numeric:true});}),max=Math.max.apply(null,[1].concat(cells.map(function(r){return r.value || 0;}))),selected=E('p','chart-selection','点按色块，看看这个时间的表情出场次数');
    var hours=ys.every(function(y){return /^\d{1,2}\s*点$/.test(y);});if(hours)ys=Array.from({length:24},function(_,i){return String(i).padStart(2,'0')+' 点';});var weekdays=['周一','周二','周三','周四','周五','周六','周日'];if(xs.every(function(x){return weekdays.includes(x);}))xs=weekdays;
    var ctl=chart(parent,{grid:{left:42,right:12,top:12,bottom:55},tooltip:{formatter:function(e){var r=cells[e.dataIndex];return r.x+' '+r.y+'\n'+metric(r);}},xAxis:{type:'category',data:xs,splitArea:{show:true},axisLine:{show:false},axisTick:{show:false},axisLabel:{fontSize:10}},yAxis:{type:'category',data:ys,inverse:true,axisLine:{show:false},axisTick:{show:false},axisLabel:{interval:hours?5:2,fontSize:10}},visualMap:{min:0,max:max,show:true,orient:'horizontal',left:'center',bottom:0,itemWidth:10,itemHeight:90,text:['多','少'],textStyle:{fontSize:10},inRange:{color:['#eef4fc','#a4bcf3','#4775df']}},series:[{type:'heatmap',data:cells.map(function(r){return [xs.indexOf(U.s(r.x)),ys.indexOf(U.s(r.y)),r.value || 0];}),itemStyle:{borderColor:'#fff',borderWidth:2,borderRadius:3},emphasis:{itemStyle:{borderColor:'#172033',borderWidth:2}}}]},{kind:'heatmap',className:'heat-chart'});ctl.on('click',function(e){var r=cells[e.dataIndex];if(r)selected.textContent=r.x+' '+r.y+' · '+metric(r);});A(parent,selected);hint(parent,'点按格子看明细 · 色阶表示同一图内的高低');return true;
  }
  function cloud(p,parent,cfg,env){
    var entries=(p.words || []).filter(function(r){return number(r.value)&&r.value>0;}).slice(0,150);if(!entries.length)return false;
    var hero=selectedHero(parent);hero('那些反复出现的词',title(entries[0]),metric(entries[0]));
    var node=document.createElementNS('http://www.w3.org/2000/svg','svg');node.setAttribute('viewBox','0 0 640 720');node.setAttribute('class','expressive-cloud');node.setAttribute('role','group');node.setAttribute('aria-label','词云，字号表示词频，点词查看次数');
    var context=document.createElement('canvas').getContext('2d'),occupied=[],top=Math.max.apply(null,entries.map(function(r){return r.value;}));
    entries.forEach(function(row,index){var label=title(row),size=10+Math.pow(row.value/top,.7)*48,w,h,x,y,placed=false;
      for(var shrink=0;shrink<5&&!placed;shrink++){context.font='600 '+size+'px system-ui, Microsoft YaHei, sans-serif';w=context.measureText(label).width+7;h=size*1.25+4;if(w>620){size*=.8;continue;}
        for(var step=0;step<1800;step++){var angle=step*.39+index*.7,radius=1.9*Math.sqrt(step)*2.4;x=320+Math.cos(angle)*radius*1.8-w/2;y=360+Math.sin(angle)*radius*1.6-h/2;
          if(x<4||x+w>636||y<4||y+h>716)continue;if(occupied.some(function(r){return x<r.x+r.w&&x+w>r.x&&y<r.y+r.h&&y+h>r.y;}))continue;placed=true;break;}if(!placed)size*=.82;}
      if(!placed)return;occupied.push({x:x,y:y,w:w,h:h});var word=document.createElementNS(node.namespaceURI,'text');word.textContent=label;word.setAttribute('x',x+w/2);word.setAttribute('y',y+h*.77);word.setAttribute('text-anchor','middle');word.setAttribute('font-size',size);word.setAttribute('font-weight','600');word.setAttribute('fill',palette[index%palette.length]);word.setAttribute('role','button');word.setAttribute('tabindex','0');word.setAttribute('aria-label',label+' '+metric(row));word.onclick=function(){hero('我们常说的这一个词',label,metric(row));var old=parent.querySelector('.story-evidence');if(old)old.remove();var evidence=E('div','story-evidence');(row.samples||[row.sample]).filter(Boolean).forEach(function(text){A(evidence,E('blockquote','',text));});if(row.topSenderPid)A(evidence,E('p','','最常使用者：'+env.name(row.topSenderPid)));if(!evidence.children.length)A(evidence,E('p','','当前导出没有可展示的原文样本。'));A(parent,evidence);};word.onkeydown=function(e){if(e.key==='Enter'||e.key===' '){e.preventDefault();word.onclick();}};node.appendChild(word);
    });var viewport=E('div','cloud-viewport');A(viewport,node);var drag=null;viewport.onpointerdown=function(e){if(e.pointerType==='mouse'&&e.button===0){drag={x:e.clientX,y:e.clientY,left:viewport.scrollLeft,top:viewport.scrollTop,moved:false};}};viewport.onpointermove=function(e){if(!drag||!(e.buttons&1))return;var dx=e.clientX-drag.x,dy=e.clientY-drag.y;if(Math.abs(dx)+Math.abs(dy)>5)drag.moved=true;if(drag.moved){viewport.scrollLeft=drag.left-dx;viewport.scrollTop=drag.top-dy;e.preventDefault();}};viewport.onpointerup=function(){if(drag&&drag.moved){viewport.addEventListener('click',function(e){e.stopImmediatePropagation();},{capture:true,once:true});}drag=null;};viewport.onpointerleave=function(){drag=null;};var zoom=button('放大拖动',function(){var enlarged=viewport.classList.toggle('zoomed');zoom.textContent=enlarged?'看全词云':'放大拖动';viewport.scrollLeft=enlarged?(viewport.scrollWidth-viewport.clientWidth)/2:0;viewport.scrollTop=enlarged?(viewport.scrollHeight-viewport.clientHeight)/2:0;});A(parent,zoom,viewport);hint(parent,'字号随词频变化 · 放大后可拖动 · 点词查看例句');return true;
  }
  function vector(p,parent,cfg,env){
    var list=p.rows || [];if(!list.length)return false;
    var first=list.find(function(r){return r.vector || r.counts || r.bins || r.buckets || r.axes;});if(!first)return false;
    var hero=selectedHero(parent),selector=E('select','member-select');selector.setAttribute('aria-label','选择成员');list.forEach(function(r,i){var option=E('option','',title(r));option.value=i;A(selector,option);});A(parent,selector);var ctl;
    function payload(row){var value=row.vector || row.counts || row.bins || row.buckets || row.axes;var category=row.labels || (cfg.itemId==='word.punctPersona'?['，','。','！','？','、','；','：','…','～','—','（','）','“','”','《','》','·']:null);var series=Array.isArray(value)?value.map(function(v,i){return typeof v==='object'?{name:svgText(v.label || v.key || i),value:v.value}:{name:category?category[i]:String(i),value:v};}):Object.entries(value || {}).map(function(pair){return {name:pair[0],value:pair[1]};});return series.filter(function(r){return number(r.value);});}
    function opts(row){var values=payload(row);if(values.length<=8 && values.length>=3 && values.every(function(v){return v.value>=0;}))return {xAxis:[],yAxis:[],radar:{indicator:values.map(function(v){return {name:v.name,max:Math.max.apply(null,[1].concat(values.map(function(r){return r.value;})))*1.1};}),radius:'65%',axisName:{fontSize:11},splitArea:{areaStyle:{color:['#f7f9fd','#fff']}},splitLine:{lineStyle:{color:'#e2e9f3'}}},series:[{type:'radar',data:[{value:values.map(function(v){return v.value;}),name:svgText(title(row))}],areaStyle:{opacity:.2},symbolSize:6,lineStyle:{width:2}}]};return {radar:[],grid:{left:42,right:15,top:20,bottom:35},xAxis:{type:'category',data:values.map(function(v){return v.name;}),axisLabel:{fontSize:10,interval:Math.max(0,Math.floor(values.length/8)-1)}},yAxis:{type:'value',splitNumber:3,axisLabel:{fontSize:10},splitLine:{lineStyle:{color:'#edf1f7'}}},series:[{type:'line',data:values.map(function(v){return v.value;}),areaStyle:{opacity:.12},showSymbol:false,lineStyle:{width:2}}]};}
    hero('你正在查看',title(first),metric(first));ctl=chart(parent,opts(first),{kind:'profile',className:'profile-chart'});selector.value=String(list.indexOf(first));selector.onchange=function(){var row=list[Number(selector.value)];hero('你正在查看',title(row),metric(row));ctl.set(opts(row));};hint(parent,'切换成员比较形态 · 点按图形查看特征值');return true;
  }
  function changes(p,parent,cfg){
    var list=(p.pairs || []).filter(function(r){return number(r.before)&&number(r.after);});if(!list.length)return false;
    var monthly=cfg.itemId==='cmp.monthOverMonth',hero=selectedHero(parent),ctl;
    var timeline=list;if(monthly){var lookup=new Map(list.map(function(r){return [r.to,r];})),ends=list.map(function(r){return r.to;}).sort(),cursor=ends[0];timeline=[];while(cursor<=ends[ends.length-1]){timeline.push(lookup.get(cursor)||{to:cursor,value:null});var parts=cursor.split('-').map(Number);parts[1]++;if(parts[1]>12){parts[0]++;parts[1]=1;}cursor=parts[0]+'-'+String(parts[1]).padStart(2,'0');}}
    function select(i){var row=list[i];hero(row.metric || row.from+' → '+row.to,number(row.value)?(row.value>0?'+':'')+fmt(row.value)+'%':'不适用',fmt(row.before)+(row.unit || (monthly?'条':''))+' → '+fmt(row.after)+(row.unit || (monthly?'条':'')));if(!monthly&&ctl)ctl.set(option(row));}
    function option(row){return {grid:{left:42,right:18,top:25,bottom:38},xAxis:{type:'category',data:monthly?timeline.map(function(r){return r.to;}):['前半段','后半段'],axisLabel:{fontSize:11}},yAxis:{type:'value',name:monthly?'变化 %':row.unit || '',splitNumber:3,axisLabel:{fontSize:10},splitLine:{lineStyle:{color:'#edf1f7'}}},tooltip:{trigger:'axis'},series:[{type:monthly?'line':'bar',data:monthly?timeline.map(function(r){return r.state||!number(r.value)?null:r.value;}):[row.before,row.after],connectNulls:false,symbolSize:9,barMaxWidth:58,itemStyle:{color:'#4775df',borderRadius:[9,9,0,0]},lineStyle:{width:3},areaStyle:monthly?{opacity:.1}:undefined}]};}
    select(0);ctl=chart(parent,option(list[0]),{kind:'changes',className:'changes-chart'});var buttons=E('div','month-timeline');list.forEach(function(row,i){var b=button(monthly?row.to:(row.metric || title(row)),function(){select(i);Array.from(buttons.children).forEach(function(c){c.setAttribute('aria-pressed','false');});b.setAttribute('aria-pressed','true');});b.setAttribute('aria-pressed',i===0?'true':'false');A(buttons,b);});A(parent,buttons);ctl.on('click',function(e){if(monthly){var index=list.indexOf(timeline[e.dataIndex]);if(index<0)return;select(index);Array.from(buttons.children).forEach(function(b,i){b.setAttribute('aria-pressed',i===index?'true':'false');});}});hint(parent,monthly?'月份沿时间向前排 · 点一个月查看它与上个月的差别':'点指标比较前后半程 · 不同单位分别展示');return true;
  }
  function connections(p,parent,cfg,env){
    var list=p.pairs || [];if(!list.length || !list.some(function(r){return r.a || r.from;}))return false;
    var panel=E('div','connection-story'),selector=E('select','member-select'),directed=['social.arrow','rel.oneArrow','pack.spread','cmp.qaRole'].includes(cfg.itemId),words=['word.pairs','topic.cooccur'].includes(cfg.itemId);
    selector.setAttribute('aria-label','选择组合');list.forEach(function(r,i){var option=E('option','',pairNames(r,words?null:env).join(directed?' → ':' · '));option.value=i;A(selector,option);});A(parent,selector,panel);
    function paint(index){var row=list[index],names=pairNames(row,words?null:env);U.clear(panel);var people=E('div','balance-people');names.forEach(function(who,i){var person=E('div','balance-person');if(!words)A(person,env.avatar({key:i===0?row.a || row.from:row.b || row.to,name:who}));else A(person,E('span','word-orb',who));A(person,E('strong','',who));A(people,person);});A(panel,people,E('div','connection-symbol',words && cfg.itemId==='word.pairs'?'+':directed?'→':'↔'),E('strong','connection-value',metric(row)));if(row.ab)A(panel,E('p','connection-result','合在一起：'+row.ab));if(row.shared)A(panel,E('p','connection-result','共同对象：'+row.shared.join('、')));env.detail(panel,row,cfg.fields || []);}
    paint(0);selector.onchange=function(){paint(Number(selector.value));};hint(parent,'切换组合看故事 · 连线仅表示本项统计口径');return true;
  }
  function comparison(p,parent,cfg){
    if(!p.left || !p.right)return false;var entries=[p.left,p.right];if(!entries.some(function(r){return number(r.value);} ))return false;
    var ctl=chart(parent,{grid:{left:30,right:20,top:20,bottom:35},xAxis:{type:'category',data:entries.map(function(r,i){return svgText(r.label || r.name || (i?'后侧':'前侧'));}),axisLabel:{fontSize:12,width:120,overflow:'truncate'},axisTick:{show:false},axisLine:{show:false}},yAxis:{type:'value',splitNumber:3,axisLabel:{fontSize:10},splitLine:{lineStyle:{color:'#edf1f7'}}},tooltip:{trigger:'item',formatter:function(e){return title(entries[e.dataIndex])+'\n'+metric(entries[e.dataIndex]);}},series:[{type:'bar',barMaxWidth:56,data:entries.map(function(r,i){return {value:r.state?null:r.value,itemStyle:{color:palette[i],borderRadius:[10,10,0,0]},label:{show:true,position:'top',formatter:svgText(metric(r)),fontSize:13}};})}]},{kind:'comparison',className:'comparison-chart'});hint(parent,'点按两组查看数值；样本不足的组不绘制数值');return true;
  }
  function memeCards(p,parent,cfg,env){
    var list=rows(p);if(!list.length)return false;var wall=E('div','quote-wall');list.forEach(function(row,i){var card=E('article','quote-tile quote-'+i%3);A(card,E('span','quote-number',String(row.rank || i+1).padStart(2,'0')),E('blockquote','meme-quote',title(row)),E('strong','meme-value',fmt(row.value)+' 次被提起'));var facts=E('p','quote-facts');if(number(row.senders))facts.textContent=row.senders+' 人用过'+(number(row.days)?' · '+row.days+' 天出现':'');A(card,facts);if(row.samples&&window.STANDARD_STORIES)window.STANDARD_STORIES.excerpt(card,row.samples.join('\n\n'));env.detail(card,row,(cfg.fields || []).filter(function(k){return !['text','count','senders','days'].includes(k);}));A(wall,card);});A(parent,wall);return true;
  }
  function glyphGallery(p,parent,env){
    var list=rows(p);if(!list.length)return false;var hero=selectedHero(parent),wall=E('div','glyph-gallery');
    function pick(row){hero('这个表情，大家发过',title(row),metric(row));}pick(list[0]);
    list.forEach(function(row){var b=button('',function(){pick(row);});var glyph=E('span','glyph-symbol',title(row)),path=(window.STANDARD_FACE_ASSETS||{})[title(row).replace(/^\//,'')],url=path&&(window.__REPORT_ASSETS__||{})[path];if(url){glyph.textContent='';var img=E('img','qq-face-illustration');img.src=url;img.alt=title(row);A(glyph,img);}A(b,glyph,E('strong','',fmt(row.value)+' 次'));if(row.members&&env)A(b,E('small','',row.members.slice(0,3).map(env.name).join('、')));if(number(row.users))A(b,E('small','',row.users+' 人用过'));A(wall,b);});A(parent,wall);hint(parent,'点一个表情，把它的使用记录放大看看');return true;
  }
  function nameHistory(p,parent,env){
    var list=rows(p).filter(function(r){return !r.state&&r.names&&r.names.length;});if(!list.length)return false;var board=E('div','name-passports');
    list.forEach(function(row){var card=E('article','name-passport'),head=E('div','passport-head');A(head,env.avatar(row),E('strong','',title(row)),E('span','',row.names.length+' 个名字'));A(card,head);var tags=E('div','name-tags');row.names.forEach(function(n){A(tags,E('span','',n));});A(card,tags);A(board,card);});A(parent,board);hint(parent,'名字来自导出中记录的昵称、名片与备注；排列不代表改名时间');return true;
  }
  function habitPortraits(p,parent,env){
    var list=rows(p).filter(function(r){return !r.state&&r.words&&r.words.length;});if(!list.length)return false;var wall=E('div','habit-portraits');
    list.forEach(function(row){var card=E('article','habit-portrait'),who=E('div','habit-who');A(who,env.avatar(row),E('strong','',title(row)));A(card,who);var words=E('div','habit-words');row.words.forEach(function(word){A(words,E('span','',word));});A(card,words);A(wall,card);});A(parent,wall);hint(parent,'用词来自本项的个人常用词结果；这里的字号只用于排版');return true;
  }
  function typeCards(p,parent,env){
    if(!p.types||!p.types.length)return false;var hero=selectedHero(parent),grid=E('div','type-card-grid'),people=E('div','type-card-members');
    function pick(row){hero('这张字母卡里，有这些成员',row.label,metric(row));U.clear(people);var group=(p.typeGroups||[]).find(function(g){return g.label===row.label;}),members=group?group.examples.map(function(pid){return {key:pid,name:env.name(pid)};}):rows(p).filter(function(r){return !r.state&&r.type===row.label;});members.slice(0,6).forEach(function(m){var person=E('div','');A(person,env.avatar(m),E('span','',title(m)));A(people,person);});if(!members.length)A(people,E('p','interaction-hint','当前展示范围内没有这一类的成员记录。'));}
    p.types.forEach(function(row,i){var b=button('',function(){Array.from(grid.children).forEach(function(c){c.setAttribute('aria-pressed','false');});b.setAttribute('aria-pressed','true');pick(row);});A(b,E('strong','',row.label),E('span','',metric(row)));b.setAttribute('aria-pressed',i===0?'true':'false');A(grid,b);});pick(p.types[0]);A(parent,grid,people);hint(parent,'四轴以群内中位数切分：主动 @/回复高为 E、长文多为 S、视觉资源多为 T、活跃日多为 J；低者 I/N/F/P。仅是行为字母卡，不是心理测验。每类最多举 6 人。');return true;
  }
  function championGallery(p,parent,env){
    if(!p.cells||!p.cells.length||p.cells.some(function(r){return r.y!==undefined;}))return false;var wall=E('div','champion-calendar');
    p.cells.forEach(function(row){var card=E('article','month-champion');A(card,E('span','champion-month',row.x||row.date),env.avatar({key:row.pid,name:row.label||row.name}),E('strong','',row.label||row.name),E('b','',metric(row)));A(wall,card);});A(parent,wall);hint(parent,'月份沿时间排列 · 点头像看看 TA 的个人故事');return true;
  }
  function momentRecord(p,parent,cfg,env){
    if(p.state||!number(p.value))return false;var card=E('div','moment-card');A(card,E('p','moment-kicker',cfg.itemId==='time.golden'?'把这一刻，夹进回顾里':'群聊时间胶囊'),E('strong','moment-value',metric(p)));if(p.text)A(card,E('p','moment-time',p.text));
    var faces=E('div','moment-faces');(p.members||[]).slice(0,8).forEach(function(pid){A(faces,env.avatar({key:pid,name:env.name(pid)}));});A(card,faces);if(p.who)A(card,E('p','moment-who',p.who));A(parent,card);return true;
  }
  function streakTickets(p,parent,env){
    var list=rows(p).filter(function(r){return number(r.value)&&!r.state;});if(!list.length)return false;var tickets=E('div','streak-tickets');
    list.forEach(function(row){var card=E('article','streak-ticket'),head=E('div','passport-head');A(head,env.avatar(row),E('strong','',title(row)),E('b','',metric(row)));A(card,head);if(number(row.messages))A(card,E('p','interaction-hint','连发消息 '+fmt(row.messages)+' 条 · '+fmt(row.segments)+' 段'));if(row.text&&window.STANDARD_STORIES)window.STANDARD_STORIES.excerpt(card,row.text,true);if(number(row.longest)){var blocks=E('div','streak-blocks');blocks.setAttribute('aria-hidden','true');for(var i=0;i<Math.min(24,row.longest);i++)A(blocks,E('i'));A(card,blocks,E('p','interaction-hint','最长连续 '+row.longest+' 条'+(row.longest>24?' · 图中最多显示 24 格':'')));}A(tickets,card);});A(parent,tickets);return true;
  }
  function stickerGallery(p,parent,cfg,env){
    if(!rows(p).some(function(r){return /^https?:\/\//i.test(String(r.imageUrl||''));})){A(parent,E('div','empty-state','导出没有可用图片地址，这一屏暂不具备图片展示条件。仍保留 '+rows(p).length+' 条热度记录供核对；不能仅凭 MD5 找回原图。'));return true;}
    var gallery=E('div','sticker-gallery');
    rows(p).forEach(function(row,index){
      var card=E('button','sticker-card'),frame=E('span','sticker-frame'),url=String(row.imageUrl || '');card.type='button';
      function picture(target){var img=E('img');img.alt='表情包 '+(index+1);img.loading='lazy';img.referrerPolicy='no-referrer';img.src=url;img.onerror=function(){target.textContent='图片链接已失效';};A(target,img);}
      if(/^https?:\/\//i.test(url))picture(frame);else frame.textContent='导出中没有图片链接';
      A(card,frame,E('strong','','#'+(row.rank || index+1)+' · '+String(row.display || row.value || 0)),E('span','muted',row.users===undefined?'你的常用表情包':row.users+' 人用过'));
      if(/^https?:\/\//i.test(url)){card.setAttribute('aria-label','放大表情包 '+(index+1));card.onclick=function(){var dialog=E('dialog','sticker-dialog'),close=E('button','','关闭'),large=E('div','sticker-large');close.type='button';close.onclick=function(){dialog.close();dialog.remove();};picture(large);A(dialog,close,large);A(parent,dialog);dialog.oncancel=function(){dialog.remove();};dialog.showModal();};}else card.disabled=true;
      if(cfg&&cfg.itemId==='pack.favorite'&&env){var who=E('div','story-person');A(who,env.avatar(row),E('span','',title(row)));A(card,who);}A(gallery,card);
    });A(parent,gallery);return true;
  }
  function render(p,parent,cfg,opt,env){
    if(window.STANDARD_STORIES&&window.STANDARD_STORIES.render(p,parent,cfg,opt,env))return true;
    if(['pack.top','pack.favorite','media.hotImage'].includes(cfg.itemId))return stickerGallery(Object.assign({},p,{rows:rows(p).slice(0,Math.min(30,Math.max(1,Number(opt.visibleCount)||6)))}),parent,cfg,env);
    if(!lib)return false;
    if(cfg.itemId==='emote.overview'&&p.detail)return composition({bins:p.detail.filter(function(r){return r.key!=='total';})},parent,cfg);
    if(p.prim==='rank' || p.prim==='person'){var count=Math.min(30,Math.max(1,Math.round(Number(opt.visibleCount)||(parent.closest('.slot')?3:6))));cfg=Object.assign({},cfg,{visibleCount:count});if(cfg.itemId!=='play.mbti')p=Object.assign({},p,{rows:rows(p).filter(function(r){return !r.state;}).slice(0,count)});}
    if(opt && opt.density==='compact')parent.classList.add('compact-charts');
    if(['emoji.top','face.top'].includes(cfg.itemId)&&p.prim==='rank')return glyphGallery(p,parent,env);
    if(cfg.itemId==='person.rename')return nameHistory(p,parent,env);
    if(cfg.itemId==='word.habit')return habitPortraits(p,parent,env);
    if(cfg.itemId==='play.mbti')return typeCards(p,parent,env);
    if(cfg.itemId==='cmp.monthlyChampion'&&p.prim==='calendar')return championGallery(p,parent,env);
    if(['time.golden','rec.sameSecond','rec.busiestMinute'].includes(cfg.itemId)&&p.prim==='record')return momentRecord(p,parent,cfg,env);
    if(cfg.itemId==='msg.flood'&&p.prim==='rank')return streakTickets(p,parent,env);
    if(cfg.itemId==='msg.longPost'&&p.prim==='rank'){ranking(p,parent,cfg,env);if(p.records&&window.STANDARD_STORIES){A(parent,E('h3','','长文里的字数纪录'));window.STANDARD_STORIES.records(p,parent,cfg,{visibleCount:3},env);}return true;}
    if(p.prim==='rank' && cfg.view==='memes')return memeCards(p,parent,cfg,env);
    if(p.prim==='pairs' && cfg.itemId==='social.balance')return balance(p,parent,cfg,env);
    if(p.prim==='graph')return network(p,parent,cfg,opt,env);
    if(p.prim==='calendar')return heatmap(p,parent,cfg);
    if(p.prim==='cloud')return cloud(p,parent,cfg,env);
    if(p.prim==='compare')return comparison(p,parent,cfg);
    if(p.prim==='series' || p.prim==='dist' && (cfg.view==='columns'))return temporal(p,parent,cfg);
    if(p.prim==='dist')return distribution(p,parent,cfg);
    if(p.prim==='pairs' && cfg.view==='change')return changes(p,parent,cfg);
    if(p.prim==='pairs')return connections(p,parent,cfg,env);
    if((p.prim==='rank' || p.prim==='person') && vector(p,parent,cfg,env))return true;
    if(p.prim==='rank' && !['memes','glyphs','media'].includes(cfg.view))return ranking(p,parent,cfg,env);
    return false;
  }
  window.STANDARD_CHARTS={render:render,dispose:dispose,disposeWithin:disposeWithin,charts:function(){return records;}};
})();
