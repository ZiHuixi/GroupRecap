/* Interactive presentation layer. Receives composed payloads; never reads raw messages. */
(function () {
  'use strict';
  var lib=window.QQ_CHARTS,U=window.QQ_UTIL,E=U.el,A=U.add,records=[],palette=['#4775df','#36a89a','#eeaa52','#a28ad6','#e07b90','#79a9c9'];
  var theme={fontFamily:'system-ui, -apple-system, Microsoft YaHei, sans-serif',color:'#53627b',fontSize:12};
  function number(v){return typeof v==='number' && isFinite(v);}
  function fmt(v){return number(v)?v.toLocaleString('zh-CN',{maximumFractionDigits:3}):U.s(v);}
  function title(row){return U.s(row.name || row.label || row.word || row.text || row.x || row.key);}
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
  function selectedHero(parent){var hero=E('div','selected-hero');A(parent,hero);return function(label,big,sub){U.clear(hero);A(hero,E('p','hero-kicker',label),E('strong','hero-number',big));if(sub)A(hero,E('p','hero-explanation',sub));};}
  function chips(parent,choices,action){var strip=E('div','chart-switches');choices.forEach(function(choice,i){var b=button(choice.label,function(){Array.from(strip.children).forEach(function(c){c.setAttribute('aria-pressed','false');});b.setAttribute('aria-pressed','true');action(choice.value);});b.setAttribute('aria-pressed',i===0?'true':'false');A(strip,b);});A(parent,strip);return strip;}
  function temporal(p,parent,cfg){
    var all=rows(p);if(!all.length)return false;
    var hour=/Hour|\.hour|\.byHour/.test(cfg.itemId),week=/weekday|byWeek/.test(cfg.itemId),peak=all.reduce(function(best,r){return number(r.value) && (!best || r.value>best.value)?r:best;},null);
    var hero=selectedHero(parent);hero(hour?'这个群的热闹时刻':'这一段最突出',peak?title(peak):'暂无数值',peak?metric(peak):'');
    var status=E('p','chart-selection','轻点图形，看看每个时段的故事');
    var ctl,view=hour?'clock':'line';
    function opts(){
      var categories=all.map(function(r){return svgText(r.x || r.label || r.key);}),vals=all.map(function(r){return r.state || !number(r.value)?null:r.value;});
      if(view==='clock')return {grid:[],xAxis:[],yAxis:[],polar:{radius:['22%','75%'],center:['50%','50%']},angleAxis:{type:'category',data:categories,startAngle:90,clockwise:true,axisLine:{show:false},axisTick:{show:false},axisLabel:{interval:0,fontSize:11,color:'#6d7c92',formatter:function(v,i){return i%6===0?String(i).padStart(2,'0')+':00':'';}}},radiusAxis:{show:false,min:0},series:[{type:'bar',coordinateSystem:'polar',name:cfg.title,roundCap:true,barWidth:'65%',data:vals.map(function(v,i){return {value:v,itemStyle:{color:i<6?'#a7a1d4':i<12?'#eab76b':i<18?'#5bb4a5':'#5b80d0'}};}),emphasis:{focus:'self',itemStyle:{color:'#294fba'}}}],tooltip:{trigger:'item',formatter:function(item){return categories[item.dataIndex]+'\n'+metric(all[item.dataIndex]);}},dataZoom:[]};
      return {polar:[],angleAxis:[],radiusAxis:[],grid:{left:42,right:15,top:24,bottom:all.length>10?64:38},xAxis:{type:'category',data:categories,boundaryGap:week,axisLine:{lineStyle:{color:'#d6dfec'}},axisTick:{show:false},axisLabel:{fontSize:11,interval:week?0:Math.max(0,Math.floor(all.length/6)-1)}},yAxis:{type:'value',min:vals.some(function(v){return number(v) && v<0;})?undefined:0,splitNumber:3,axisLabel:{fontSize:10,formatter:function(v){return Math.abs(v)>=10000?(v/10000).toFixed(1)+'万':fmt(v);}},splitLine:{lineStyle:{color:'#edf1f7'}}},dataZoom:all.length>10?[{type:'slider',bottom:10,height:18,start:0,end:100,showDetail:false,borderColor:'transparent',fillerColor:'#4775df20',moveHandleSize:6},{type:'inside',zoomOnMouseWheel:false,moveOnMouseMove:false}]:[],series:[{type:week?'bar':'line',name:cfg.title,data:vals,symbol:'circle',symbolSize:7,showSymbol:all.length<35,connectNulls:false,lineStyle:{width:3},areaStyle:week?undefined:{color:new lib.graphic.LinearGradient(0,0,0,1,[{offset:0,color:'#4775df45'},{offset:1,color:'#4775df02'}])},itemStyle:{color:'#5b80d0',borderRadius:week?[6,6,0,0]:undefined},emphasis:{focus:'series'},barMaxWidth:24}],tooltip:{trigger:'axis',formatter:function(items){var first=Array.isArray(items)?items[0]:items;return title(all[first.dataIndex])+'\n'+metric(all[first.dataIndex]);}}};
    }
    if(hour)chips(parent,[{label:'一天的节律',value:'clock'},{label:'时间曲线',value:'line'}],function(value){view=value;ctl.set(opts());});
    ctl=chart(parent,opts(),{kind:hour?'rhythm':'timeline',className:hour?'rhythm-chart':'trend-chart',label:cfg.title+'，点按查看各时段，时间曲线可拖动下方范围条'});
    ctl.on('click',function(event){var row=all[event.dataIndex];if(row){hero(hour?'这一小时的聊天':title(row),metric(row),title(row));status.textContent='已选 '+title(row)+' · '+metric(row);}});A(parent,status);hint(parent,hour?'点一格看时段 · 切换曲线可拖动范围条':'点按看详情'+(all.length>10?' · 拖动范围条放大一段时间':''));return true;
  }
  function ranking(p,parent,cfg,env){
    var entries=rows(p);if(!entries.length)return false;var usable=entries.filter(function(r){return number(r.value) && !r.state;});if(!usable.length)return false;
    var show=usable.slice(0,12),hero=selectedHero(parent);hero('这次的焦点',title(show[0]),metric(show[0]));
    var categories=show.map(function(r){return svgText(title(r));}),max=Math.max.apply(null,show.map(function(r){return Math.abs(r.value);}));
    var ctl=chart(parent,{grid:{left:88,right:18,top:12,bottom:20},tooltip:{trigger:'item',formatter:function(event){return title(show[event.dataIndex])+'\n'+metric(show[event.dataIndex]);}},xAxis:{type:'value',show:false},yAxis:{type:'category',data:categories,inverse:true,axisLine:{show:false},axisTick:{show:false},axisLabel:{color:'#40516c',fontSize:12,width:78,overflow:'truncate'}},series:[{type:'bar',data:show.map(function(row,i){return {value:row.value,itemStyle:{color:row.value<0?'#d58375':i===0?'#4775df':palette[i%palette.length]}};}),barMaxWidth:18,showBackground:true,backgroundStyle:{color:'#f2f5fa',borderRadius:9},itemStyle:{borderRadius:9},label:{show:false},emphasis:{focus:'self'}}]}, {kind:'ranking',className:'ranking-chart',label:cfg.title+'，点按横条选中成员或条目'});
    ctl.node.style.height=Math.min(370,Math.max(175,show.length*29+30))+'px';
    var details=E('div','selected-row-details');
    function choose(index){var row=show[index];hero(index===0?'这次的焦点':'你正在查看',title(row),metric(row));U.clear(details);if(env && env.detail)env.detail(details,row,cfg.fields || []);}
    ctl.on('click',function(e){choose(e.dataIndex);});A(parent,details);hint(parent,'点按横条切换焦点 · 长名字和精确数值会在上方完整显示');return true;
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
    var selected=E('p','network-selection','点一个成员，看看 TA 的互动连线'),ctl,mode=opt.layout || 'force';
    var degrees={};edges.forEach(function(e){degrees[e.source]=(degrees[e.source] || 0)+1;degrees[e.target]=(degrees[e.target] || 0)+1;});
    function graphOption(){
      if(mode==='matrix')return {grid:{left:70,right:15,top:25,bottom:65},xAxis:{type:'category',data:nodes.map(title),axisLabel:{rotate:50,fontSize:10,width:48,overflow:'truncate'}},yAxis:{type:'category',data:nodes.map(title),inverse:true,axisLabel:{fontSize:10,width:60,overflow:'truncate'}},visualMap:{show:false,min:0,max:Math.max.apply(null,[1].concat(edges.map(function(e){return e.value || 0;}))),inRange:{color:['#eaf0fc','#4775df']}},tooltip:{formatter:function(e){return e.data.fromName+' → '+e.data.toName+'\n'+fmt(e.data.value[2]);}},series:[{type:'heatmap',data:edges.map(function(e){return {value:[nodes.findIndex(function(n){return n.key===e.target;}),nodes.findIndex(function(n){return n.key===e.source;}),e.value || 0],fromName:e.source_name || env.name(e.source),toName:e.target_name || env.name(e.target)};}),itemStyle:{borderColor:'#fff',borderWidth:1}}]};
      return {xAxis:[],yAxis:[],visualMap:[],tooltip:{trigger:'item',formatter:function(e){return e.dataType==='edge'?(e.data.fromName+' → '+e.data.toName+'\n'+fmt(e.data.value)):title(nodes[e.dataIndex])+'\n关联 '+(degrees[nodes[e.dataIndex].key] || 0)+' 条';}},series:[{type:'graph',layout:mode==='circle'?'circular':'force',roam:true,draggable:true,force:{repulsion:125,edgeLength:[45,95],gravity:.08,layoutAnimation:false},edgeSymbol:['none','arrow'],edgeSymbolSize:6,label:{show:true,fontSize:11,color:'#34445c',formatter:function(e){return e.name.length>7?e.name.slice(0,6)+'…':e.name;},position:'right'},data:nodes.map(function(n,i){return {id:n.key,name:svgText(title(n)),value:n.value || 0,symbolSize:Math.min(38,18+Math.sqrt(degrees[n.key] || 0)*4),itemStyle:{color:palette[i%palette.length]},emphasis:{focus:'adjacency'}};}),links:edges.map(function(e){return {source:e.source,target:e.target,fromName:e.source_name || env.name(e.source),toName:e.target_name || env.name(e.target),value:e.value || 0,lineStyle:{width:Math.min(5,1+Math.log1p(e.value || 0)),curveness:.13,opacity:.32}};}),lineStyle:{color:'#91a4c5'},emphasis:{label:{show:true,fontWeight:'bold'},lineStyle:{opacity:1,width:3}},blur:{itemStyle:{opacity:.15},lineStyle:{opacity:.05}}}]};}
    var choices=[{label:'关系网',value:'force'},{label:'环形',value:'circle'},{label:'矩阵',value:'matrix'}];choices.sort(function(a,b){return (b.value===mode?1:0)-(a.value===mode?1:0);});chips(parent,choices,function(value){mode=value;ctl.set(graphOption());});
    ctl=chart(parent,graphOption(),{kind:'network',className:'network-chart',label:cfg.title+'，可拖动节点、缩放、点按高亮邻居'});ctl.on('click',function(e){if(e.dataType==='node'){selected.textContent=e.data.name+' · '+(degrees[e.data.id] || 0)+' 条关联';}else if(e.dataType==='edge' || mode==='matrix'){selected.textContent=e.data.fromName+' → '+e.data.toName+' · '+fmt(mode==='matrix'?e.data.value[2]:e.data.value);}});A(parent,selected);hint(parent,'拖动节点 · 双指缩放 · 点按成员高亮关联');return true;
  }
  function heatmap(p,parent,cfg){
    var cells=p.cells || [];if(!cells.length || !cells.some(function(r){return r.y!==undefined;}))return false;
    var xs=Array.from(new Set(cells.map(function(r){return U.s(r.x);}))).sort(function(a,b){var weekdays=['周一','周二','周三','周四','周五','周六','周日'];return weekdays.includes(a)&&weekdays.includes(b)?weekdays.indexOf(a)-weekdays.indexOf(b):a.localeCompare(b,'zh-CN',{numeric:true});}),ys=Array.from(new Set(cells.map(function(r){return U.s(r.y);}))).sort(function(a,b){var x=parseInt(a,10),y=parseInt(b,10);return number(x)&&number(y)?x-y:a.localeCompare(b,'zh-CN',{numeric:true});}),max=Math.max.apply(null,[1].concat(cells.map(function(r){return r.value || 0;}))),selected=E('p','chart-selection','点按色块，看看这个时间的表情出场次数');
    var hours=ys.every(function(y){return /^\d{1,2}\s*点$/.test(y);});if(hours)ys=Array.from({length:24},function(_,i){return String(i).padStart(2,'0')+' 点';});var weekdays=['周一','周二','周三','周四','周五','周六','周日'];if(xs.every(function(x){return weekdays.includes(x);}))xs=weekdays;
    var ctl=chart(parent,{grid:{left:42,right:12,top:12,bottom:55},tooltip:{formatter:function(e){var r=cells[e.dataIndex];return r.x+' '+r.y+'\n'+metric(r);}},xAxis:{type:'category',data:xs,splitArea:{show:true},axisLine:{show:false},axisTick:{show:false},axisLabel:{fontSize:10}},yAxis:{type:'category',data:ys,inverse:true,axisLine:{show:false},axisTick:{show:false},axisLabel:{interval:hours?5:2,fontSize:10}},visualMap:{min:0,max:max,show:true,orient:'horizontal',left:'center',bottom:0,itemWidth:10,itemHeight:90,text:['多','少'],textStyle:{fontSize:10},inRange:{color:['#eef4fc','#a4bcf3','#4775df']}},series:[{type:'heatmap',data:cells.map(function(r){return [xs.indexOf(U.s(r.x)),ys.indexOf(U.s(r.y)),r.value || 0];}),itemStyle:{borderColor:'#fff',borderWidth:2,borderRadius:3},emphasis:{itemStyle:{borderColor:'#172033',borderWidth:2}}}]},{kind:'heatmap',className:'heat-chart'});ctl.on('click',function(e){var r=cells[e.dataIndex];if(r)selected.textContent=r.x+' '+r.y+' · '+metric(r);});A(parent,selected);hint(parent,'点按格子看明细 · 色阶表示同一图内的高低');return true;
  }
  function cloud(p,parent,cfg){
    var entries=p.words || [];if(!entries.length)return false;var hero=selectedHero(parent);hero('群里常出现的词',title(entries[0]),metric(entries[0]));
    var ctl=chart(parent,{tooltip:{formatter:function(e){return e.name+'\n'+metric(entries[e.data.index]);}},series:[{type:'treemap',roam:false,nodeClick:false,breadcrumb:{show:false},leafDepth:1,upperLabel:{show:false},label:{show:true,fontSize:14,overflow:'truncate'},itemStyle:{gapWidth:4,borderWidth:2,borderColor:'#fff',borderRadius:6},color:palette,data:entries.map(function(r,i){return {name:svgText(title(r)),value:Math.max(r.value || 0,0),index:i};}),emphasis:{itemStyle:{borderColor:'#253650',borderWidth:2}}}]},{kind:'vocabulary',className:'vocabulary-chart'});ctl.on('click',function(e){if(e.data.index!==undefined){var row=entries[e.data.index];hero('你点到的词',title(row),metric(row));}});hint(parent,'方块面积表示词频 · 点词查看完整内容');return true;
  }
  function vector(p,parent,cfg,env){
    var list=p.rows || [];if(!list.length)return false;
    var first=list.find(function(r){return r.vector || r.counts || r.bins || r.buckets || r.axes;});if(!first)return false;
    var hero=selectedHero(parent),selector=E('select','member-select');selector.setAttribute('aria-label','选择成员');list.forEach(function(r,i){var option=E('option','',title(r));option.value=i;A(selector,option);});A(parent,selector);var ctl;
    function payload(row){var value=row.vector || row.counts || row.bins || row.buckets || row.axes;var category=cfg.itemId==='word.punctPersona'?['，','。','！','？','、','；','：','…','～','—','（','）','“','”','《','》','·']:null;var series=Array.isArray(value)?value.map(function(v,i){return typeof v==='object'?{name:svgText(v.label || v.key || i),value:v.value}:{name:category?category[i]:String(i),value:v};}):Object.entries(value || {}).map(function(pair){return {name:pair[0],value:pair[1]};});return series.filter(function(r){return number(r.value);});}
    function opts(row){var values=payload(row);if(values.length<=8 && values.length>=3 && values.every(function(v){return v.value>=0;}))return {xAxis:[],yAxis:[],radar:{indicator:values.map(function(v){return {name:v.name,max:Math.max.apply(null,[1].concat(values.map(function(r){return r.value;})))*1.1};}),radius:'65%',axisName:{fontSize:11},splitArea:{areaStyle:{color:['#f7f9fd','#fff']}},splitLine:{lineStyle:{color:'#e2e9f3'}}},series:[{type:'radar',data:[{value:values.map(function(v){return v.value;}),name:svgText(title(row))}],areaStyle:{opacity:.2},symbolSize:6,lineStyle:{width:2}}]};return {radar:[],grid:{left:42,right:15,top:20,bottom:35},xAxis:{type:'category',data:values.map(function(v){return v.name;}),axisLabel:{fontSize:10,interval:Math.max(0,Math.floor(values.length/8)-1)}},yAxis:{type:'value',splitNumber:3,axisLabel:{fontSize:10},splitLine:{lineStyle:{color:'#edf1f7'}}},series:[{type:'line',data:values.map(function(v){return v.value;}),areaStyle:{opacity:.12},showSymbol:false,lineStyle:{width:2}}]};}
    hero('你正在查看',title(first),metric(first));ctl=chart(parent,opts(first),{kind:'profile',className:'profile-chart'});selector.value=String(list.indexOf(first));selector.onchange=function(){var row=list[Number(selector.value)];hero('你正在查看',title(row),metric(row));ctl.set(opts(row));};hint(parent,'切换成员比较形态 · 点按图形查看特征值');return true;
  }
  function changes(p,parent,cfg){
    var list=(p.pairs || []).filter(function(r){return number(r.before) && number(r.after);});if(!list.length)return false;
    var monthly=cfg.itemId==='cmp.monthOverMonth',hero=selectedHero(parent),selector=E('select','member-select'),ctl;
    selector.setAttribute('aria-label',monthly?'选择相邻月份':'选择比较指标');list.forEach(function(r,i){var option=E('option','',r.metric || r.from+' → '+r.to);option.value=i;A(selector,option);});A(parent,selector);
    function opts(row){var labels=monthly?[row.from,row.to]:['前半段','后半段'];return {grid:{left:48,right:20,top:30,bottom:35},xAxis:{type:'category',data:labels,axisLabel:{fontSize:12},axisTick:{show:false},axisLine:{show:false}},yAxis:{type:'value',name:row.unit || (monthly?'条':''),splitNumber:3,axisLabel:{fontSize:10},splitLine:{lineStyle:{color:'#edf1f7'}}},tooltip:{trigger:'item'},series:[{type:'bar',barMaxWidth:64,data:[{value:row.before,itemStyle:{color:'#afc1ea'}},{value:row.after,itemStyle:{color:'#4775df'}}],itemStyle:{borderRadius:[10,10,0,0]},label:{show:true,position:'top',fontSize:13}}]};}
    function select(index){var row=list[index];hero(row.metric || row.from+' → '+row.to,number(row.value)?(row.value>0?'+':'')+fmt(row.value)+'%':'不适用',fmt(row.before)+(row.unit || (monthly?'条':''))+' → '+fmt(row.after)+(row.unit || (monthly?'条':'')));if(ctl)ctl.set(opts(row));}
    select(0);ctl=chart(parent,opts(list[0]),{kind:'changes',className:'changes-chart'});selector.onchange=function(){select(Number(selector.value));};hint(parent,'切换'+(monthly?'相邻月份':'指标')+'看变化 · 每次只比较同一口径的两个数值');return true;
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
    var list=rows(p);if(!list.length)return false;var current=0,panel=E('article','meme-story'),counter=E('span'),pager=E('div','pair-pager');
    function paint(index){current=index;var row=list[index];U.clear(panel);A(panel,E('p','hero-kicker','群聊原话 · '+(row.rank?'第 '+row.rank+' 位':'本次记录')),E('blockquote','meme-quote',title(row)),E('strong','meme-value',metric(row)));var badges=E('div','meme-facts');[['senders','人用过'],['days','天出现']].forEach(function(pair){if(number(row[pair[0]])){var card=E('div');A(card,E('b','',fmt(row[pair[0]])),E('span','',pair[1]));A(badges,card);}});A(panel,badges);env.detail(panel,row,cfg.fields || []);counter.textContent=(index+1)+' / '+list.length;}
    paint(0);A(parent,panel);A(pager,button('上一句',function(){paint((current+list.length-1)%list.length);}),counter,button('下一句',function(){paint((current+1)%list.length);}));A(parent,pager);hint(parent,'翻一翻这些熟悉的话 · 仅展示分析识别出的候选表达');return true;
  }
  function render(p,parent,cfg,opt,env){
    if(!lib)return false;
    if(opt && opt.density==='compact')parent.classList.add('compact-charts');
    if(p.prim==='rank' && cfg.view==='memes')return memeCards(p,parent,cfg,env);
    if(p.prim==='pairs' && cfg.itemId==='social.balance')return balance(p,parent,cfg,env);
    if(p.prim==='graph')return network(p,parent,cfg,opt,env);
    if(p.prim==='calendar')return heatmap(p,parent,cfg);
    if(p.prim==='cloud')return cloud(p,parent,cfg);
    if(p.prim==='compare')return comparison(p,parent,cfg);
    if(p.prim==='series' || p.prim==='dist' && (cfg.view==='columns'))return temporal(p,parent,cfg);
    if(p.prim==='dist')return distribution(p,parent,cfg);
    if(p.prim==='pairs' && cfg.view==='change')return changes(p,parent,cfg);
    if(p.prim==='pairs')return connections(p,parent,cfg,env);
    if((p.prim==='rank' || p.prim==='person') && vector(p,parent,cfg,env))return true;
    if(p.prim==='rank' && !['memes','glyphs','media'].includes(cfg.view))return ranking(p,parent,cfg,env);
    return false;
  }
  window.STANDARD_CHARTS={render:render,dispose:dispose,charts:function(){return records;}};
})();
