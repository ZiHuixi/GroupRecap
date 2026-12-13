/* Personal Recap scenes. Facts come exclusively from declared reader inputs. */
(function(){
  'use strict';
  var signatureObservers=[];
  var U=window.QQ_UTIL,E=U.el,A=U.add,data,env,observer;
  var reduced=function(){return matchMedia('(prefers-reduced-motion: reduce)').matches;};
  function num(v){return typeof v==='number'&&isFinite(v)?v.toLocaleString('zh-CN',{maximumFractionDigits:1}):'—';}
  function statNumber(row,width){
    var text=valid(row)?num(row.value):'—',node=E('strong','',text);
    node.style.setProperty('--pr-number-fit',(width/Math.max(1,text.length))+'cqw');
    return node;
  }
  function count(value,min,max){return Number.isFinite(value)?Math.max(min,Math.min(max,Math.trunc(value))):max;}
  function btn(text,fn,cls){var b=E('button',cls||'pr-button',text);b.type='button';b.onclick=fn;return b;}
  function row(instance,source,pid){var refs=Object.values(instance.inputs||{}).map(function(p){return p.personalSource;});if(!refs.includes(source))return null;var spec=((data.reader||{}).outputs||{})[source];return spec&&(spec.rows[pid]||{state:spec.status==='ok'?'no_result':spec.status});}
  function valid(r){return r&&!r.state;}
  function rank(inst,r){if(inst.options.showRanks===false||!valid(r)||!Number.isFinite(r.rank)||!Number.isFinite(r.of))return null;var n=E('span','pr-rank','全群第 '+num(r.rank)+' 名');n.title='该项有有效结果的 '+num(r.of)+' 位成员；并列保留相同名次';n.setAttribute('aria-label',n.textContent+'，共 '+num(r.of)+' 位有效成员');return n;}
  function member(pid){return data.roster.find(function(m){return m.pid===pid;})||{pid:pid,name:'成员'};}
  function face(pid,cls,open){var m=member(pid),n=env.avatar({key:pid,name:m.name});n.className='pr-avatar '+(cls||'');n.dataset.prPerson=pid;n.removeAttribute('tabindex');n.removeAttribute('role');n.onclick=null;n.onkeydown=null;if(open){var b=btn('',function(){window.STANDARD_PERSONAL.open(pid);},'pr-face-button');b.setAttribute('aria-label','浏览 '+m.name+' 的 Recap');A(b,n);return b;}return n;}
  function dialog(title,content){var d=E('dialog','pr-dialog'),head=E('div','pr-dialog-head');A(head,E('h2','',title),btn('关闭',function(){d.close();}));A(d,head,content);document.body.appendChild(d);d.addEventListener('close',function(){d.remove();});d.addEventListener('click',function(e){if(e.target===d)d.close();});d.showModal();return d;}
  function commentary(inst,pid){
    var copy=(((inst.copy||{}).texts||{})[pid]||{}).commentary;
    var defaultIntro=env.manifest.modules[inst.module].options.intro.default;
    var useCopy=inst.options.intro===defaultIntro && !!copy;
    var text=useCopy?copy:inst.options.intro;
    if(!text)return null;
    var node=E('p','pr-copy',text);
    if(useCopy)node.dataset.copySlot='commentary';
    return node;
  }
  function heading(kicker,title){var h=E('header','pr-heading');A(h,E('p','pr-kicker',kicker),E('h1','',title));return h;}
  function mbtiContext(){return (((data.reader||{}).outputs||{})['play.mbti::main']||{}).context||{};}
  function identity(inst,pid,box){
    var who=member(pid),mbti=row(inst,'play.mbti::main',pid),count=row(inst,'msg.count::main',pid),days=row(inst,'life.activePeople::personal',pid),chars=row(inst,'msg.chars::main',pid),names=row(inst,'person.rename::main',pid);
    var front=E('div','pr-identity-front'),back=E('div','pr-identity-back');back.hidden=true;
    var ident=E('div','pr-ident pr-reveal'),label=E('div');
    var hasHistory=valid(names)&&Array.isArray(names.names)&&names.names.length>1;
    A(label,E('p','pr-kicker','PERSONAL RECAP'),hasHistory?btn(U.iconText(who.name,'up-right'),function(){var list=E('div','pr-names');names.names.forEach(function(n){A(list,E('p','',n));});A(list,E('small','','记录中出现过的名字，排列不代表时间顺序。'));dialog('这些名字，都是这位',list);},'pr-name-button'):E('p','pr-name-static',who.name));
    A(ident,face(pid,'pr-self'),label);A(front,ident);
    var letters=E('div','pr-letter-block pr-reveal');
    if(valid(mbti)&&mbti.type){var type=btn('',function(){flip(true);},'pr-type');type.setAttribute('aria-label',mbti.type+'，查看行为坐标');A(type,E('h1','',mbti.type),E('span','pr-type-hint',U.iconText('群聊行为字母卡','up-right')));A(letters,type);}
    else{A(letters,E('h1','pr-no-type','这次，\n你说了'),E('p','pr-no-type-note',mbti&&mbti.state==='insufficient'?'字母卡样本还不够，先看实际记录。':'从这段群聊里的实际记录开始。'));}
    A(front,letters);var hero=E('div','pr-message-count pr-reveal');A(hero,statNumber(count,112),E('span','','条消息'),rank(inst,count));A(front,hero);
    var stats=E('div','pr-identity-stats pr-reveal');[[days,'实际发言天数','天'],[chars,'写下的字数','字']].forEach(function(s){var n=E('div');A(n,E('span','',s[1]),statNumber(s[0],55),E('small','',s[2]),rank(inst,s[0]));A(stats,n);});A(front,stats,commentary(inst,pid));
    var tools=E('div','pr-identity-tools pr-reveal');A(tools,btn(window.STANDARD_PERSONAL.selected()===pid?'已设为我':'这是我',function(){window.STANDARD_PERSONAL.selectSelf(pid);}));if(valid(mbti)&&mbti.type)A(tools,btn('字母是什么意思？',function(){dialog(mbti.type+' · 字母说明',window.QQ_RECAP.mbtiLegend(mbti.type,mbtiContext().longMessageChars));},'pr-letter-help'));A(front,tools);
    function flip(on){front.hidden=on;back.hidden=!on;box.classList.toggle('pr-is-map',on);if(on)drawMap();if(!reduced()){var visible=on?back:front;visible.animate([{opacity:0,transform:'translateY(10px)'},{opacity:1,transform:'translateY(0)'}],{duration:300});}}
    var plane=0,batch=0,mapBody=E('div','pr-map-body');A(back,heading('BEHAVIOR MAP','你在这儿。'),E('p','pr-map-intro','同一群聊里的行为坐标，头像位置来自真实读数。'),mapBody);
    var controls=E('div','pr-map-controls'),planeButton=btn('换一组行为轴',function(){plane=1-plane;batch=0;drawMap();});A(controls,btn('换一批',function(){batch++;drawMap();}),planeButton,btn('回到名片',function(){flip(false);}));A(back,controls);
    function drawMap(){U.clear(mapBody);var map=(mbtiContext().behaviorMaps||[])[plane];if(!map){A(mapBody,E('p','','当前没有可用的行为坐标。'));return;}
      var others=map.points.filter(function(p){return p.key!==pid;}),picked=others.slice(batch*8%Math.max(1,others.length),batch*8%Math.max(1,others.length)+8),self=map.points.find(function(p){return p.key===pid;});if(picked.length<8)picked=picked.concat(others.slice(0,8-picked.length));
      var plot=E('div','pr-map'),x=E('div','pr-map-x'),y=E('div','pr-map-y');x.style.bottom=(7+map.ySplit*86)+'%';y.style.left=(7+map.xSplit*86)+'%';A(plot,x,y,E('span','pr-quadrant q1','较少 / 较多'),E('span','pr-quadrant q2','较多 / 较多'),E('span','pr-quadrant q3','较少 / 较少'),E('span','pr-quadrant q4','较多 / 较少'));
      var points=(self?[self]:[]).concat(picked),groups=[];points.forEach(function(p){var g=groups.find(function(g){return Math.abs(g.x-p.x)<.055&&Math.abs(g.y-p.y)<.055;});if(g)g.items.push(p);else groups.push({x:p.x,y:p.y,items:[p]});});
      groups.forEach(function(g){var cluster=E('div','pr-map-cluster');cluster.style.left=(7+g.x*86)+'%';cluster.style.bottom=(7+g.y*86)+'%';g.items.sort(function(a,b){return (a.key===pid?1:0)-(b.key===pid?1:0);}).forEach(function(p,i){var node=btn('',function(){var list=E('div','pr-map-people');g.items.forEach(function(p){var m=member(p.key),person=E('div','pr-map-person');A(person,face(p.key,'',p.key!==pid),E('span','',m.name+(p.key===pid?' · 当前成员':'')));A(list,person);});dialog('这个位置的成员',list);},'pr-map-point'+(p.key===pid?' is-self':''));node.style.setProperty('--pile',g.x>.5?-i:i);node.title=member(p.key).name;node.setAttribute('aria-label',member(p.key).name+'，查看同位置成员');A(node,face(p.key));if(p.key===pid)A(node,E('span','pr-map-you','当前成员'));A(cluster,node);});A(plot,cluster);});
      A(mapBody,E('p','pr-map-y-label',map.yLabel+' ↑︎'),plot,E('p','pr-map-x-label',map.xLabel+' →︎'),E('p','pr-map-scale','分界线为本群分类阈值；两侧分段缩放。同位置头像可点开。'));var readings=E('div','pr-map-readings');if(valid(mbti))[[map.xAxis,map.xLabel],[map.yAxis,map.yLabel]].forEach(function(a){A(readings,E('p','',a[1]+' '+num(mbti.axes[a[0]]*100)+'%'));});A(mapBody,readings);
    }
    A(box,front,back);
  }
  function gallery(inst,pid,box){
    var top=row(inst,'pack.top::personal',pid),total=row(inst,'pack.count::main',pid),emoji=row(inst,'emoji.top::personal',pid),faceTop=row(inst,'face.top::personal',pid),media=data.media||{},images=media.images||{},selected=(media.personal||{})[pid]||[],published=valid(top)?top.top||[]:[],items=published.filter(function(r){return images[r.md5]&&selected.some(function(s){return s.md5===r.md5;});}),batch=0;
    var head=heading('THE REACTION FOLDER',inst.options.title);head.classList.add('pr-reveal');A(box,head);var metrics=E('div','pr-gallery-metrics pr-reveal');A(metrics,E('strong','',valid(total)?num(total.value):'—'),E('span','','次表情包'),rank(inst,total),E('span','pr-inventory',valid(top)&&top.distinct!=null?num(top.distinct)+' 种用过的图':''));A(box,metrics);
    var wall=E('div','pr-sticker-wall pr-reveal');wall.classList.toggle('pr-six-images',items.length===6);A(box,wall);var bar=E('div','pr-gallery-bar pr-reveal');A(bar,face(pid,'pr-gallery-self'),E('span','pr-gallery-caption','常用原图 '+Math.min(8,items.length)+' / '+selected.length+' · 保留实际次数'));if(items.length>8)A(bar,btn('换一组',function(){batch++;paint();}));A(box,bar,commentary(inst,pid));
    function paint(){U.clear(wall);wall.classList.toggle('pr-few-images',items.length<4);if(!items.length){
      var fallback=E('div','pr-gallery-fallback');
      var faceCollection=data.faceCollection||'qq-faces';
      var faceKey=valid(faceTop)?(faceTop.faceId||String(faceTop.label||'').replace(/^\/|^\[|\]$/g,'')):'';
      if(!faceKey&&valid(faceTop)&&Array.isArray(faceTop.top)&&faceTop.top[0])faceKey=faceTop.top[0].faceId||String(faceTop.top[0].label||'').replace(/^\/|^\[|\]$/g,'');
      var faceUrl=faceKey&&window.REPORT_SHARED_ASSETS?window.REPORT_SHARED_ASSETS.image(faceCollection,faceKey):'';
      var preferFace=valid(faceTop)&&faceUrl&&(!valid(emoji)||!emoji.glyph||(Number(faceTop.value)||0)>=(Number(emoji.value)||0));
      if(preferFace){var faceImg=E('img','pr-gallery-face');faceImg.src=faceUrl;faceImg.alt=faceTop.label||data.faceLabel||'自带表情';A(fallback,faceImg,E('p','',faceTop.display));}
      else if(valid(emoji)&&emoji.glyph)A(fallback,E('strong','',emoji.glyph),E('p','','常用 Emoji · '+num(emoji.value)+' 次'));
      else if(valid(faceTop)){if(faceUrl){var fImg=E('img','pr-gallery-face');fImg.src=faceUrl;fImg.alt=faceTop.label||data.faceLabel||'自带表情';A(fallback,fImg);}else A(fallback,E('span','pr-gallery-face-tag',String(faceTop.label||faceKey||data.faceLabel||'自带表情').replace(/^\//,'')));A(fallback,E('p','',faceTop.display));}
      else A(fallback,E('strong','','…'));
      A(fallback,E('p','pr-note',valid(total)&&total.value===0?'这段记录里，没有发送表情包。':'这次没有可展示的个人原图，已有次数仍保留。'));A(wall,fallback);return;
    }
      var start=batch*8%items.length,show=items.slice(start,start+8);if(show.length<Math.min(8,items.length))show=show.concat(items.slice(0,Math.min(8,items.length)-show.length));show.forEach(function(r,i){var tile=E('figure','pr-sticker tile-'+i),source=images[r.md5];if(source){var b=btn('',function(){var content=E('div','pr-lightbox'),img=E('img');img.src=source;img.alt='个人常用表情包';A(content,img,E('p','','实际发送 '+num(r.count)+' 次'));dialog('常用的这一张',content);},'pr-sticker-image');b.setAttribute('aria-label','放大表情包，发送 '+r.count+' 次');var image=E('img');image.src=source;image.alt='';image.loading='lazy';image.onerror=function(){image.remove();b.textContent='原图未加载';};A(b,image);A(tile,b);}else A(tile,E('span','pr-image-missing','原图未收录'));A(tile,E('figcaption','',num(r.count)+' 次'));A(wall,tile);});}
    paint();
  }
  function connections(inst,pid,box){
    var batchSize=count(inst.options.contactsPerBatch,1,6);
    var modes=[['rel.closest::personal','互动次数','引用回复与 @ 合计，包含单向互动','showPartners'],['social.replySent::main','你回复谁','当前成员 →︎ 对方 · 回复次数','showReplySent'],['social.replyRecv::main','谁回复你','对方 →︎ 当前成员 · 回复次数','showReplyReceived'],['rel.interact::personal','小动作','双方小动作合计 · 不表示方向','showActions']].filter(function(m){var r=row(inst,m[0],pid);return inst.options[m[3]]!==false&&valid(r)&&r.partners&&r.partners.length;});
    var h=heading('IN GOOD COMPANY',inst.options.title);h.classList.add('pr-reveal');A(box,h);var tabs=E('div','pr-tabs pr-reveal'),body=E('div','pr-connection-body pr-reveal'),note=E('p','pr-connection-note');A(box,tabs,body,note,commentary(inst,pid));var mode=0,batch=0;
    function paint(){U.clear(body);Array.from(tabs.children).forEach(function(b,i){b.setAttribute('aria-pressed',i===mode);});if(!modes.length){A(body,E('div','pr-rel-empty','没有开启且有记录的互动组。'),face(pid,'pr-rel-self'));return;}
      var spec=modes[mode],r=row(inst,spec[0],pid),all=r.partners,start=batch*batchSize%all.length,people=all.slice(start,start+batchSize);if(people.length<Math.min(batchSize,all.length))people=people.concat(all.slice(0,Math.min(batchSize,all.length)-people.length));var field=E('div','pr-constellation'),svg=document.createElementNS('http://www.w3.org/2000/svg','svg');svg.setAttribute('viewBox','0 0 100 100');svg.setAttribute('preserveAspectRatio','none');svg.classList.add('pr-links');A(field,svg);
      var positions=[[17,16],[83,16],[17,49],[83,49],[17,82],[83,82]];
      people.forEach(function(p,i){var at=positions[i],line=document.createElementNS(svg.namespaceURI,'path');line.setAttribute('d','M 50 50 Q '+at[0]+' 50 '+at[0]+' '+at[1]);line.setAttribute('stroke-width',.35+.65*(p.value/people[0].value));A(svg,line);var node=btn('',function(){window.STANDARD_PERSONAL.open(p.pid);},'pr-contact');node.style.left=at[0]+'%';node.style.top=at[1]+'%';node.setAttribute('aria-label','浏览 '+p.name+' 的 Recap，'+p.display);A(node,face(p.pid),E('strong','pr-contact-count',num(p.value)));
        if(Number.isInteger(p.sent)&&Number.isInteger(p.received)){
          node.classList.add('pr-directed');
          A(node,E('span','pr-contact-direction','发 '+num(p.sent)+' · 收 '+num(p.received)));
        }
        A(node,E('span','pr-contact-name',p.name));A(field,node);});
      var self=E('div','pr-center');A(self,face(pid,'pr-rel-self'),E('span','','当前成员'));A(field,self);A(body,field);note.textContent=spec[2];if(all.length>batchSize)A(body,btn('再看几位',function(){batch++;paint();},'pr-more-contacts'));}
    modes.forEach(function(m,i){A(tabs,btn(m[1],function(){mode=i;batch=0;paint();},'pr-tab'));});paint();
  }
  function stamp(pid){var n=E('div','pr-stamp pr-reveal');A(n,face(pid),E('span','',member(pid).name));return n;}
  function title(inst,kicker){var n=heading(kicker,inst.options.title);n.classList.add('pr-reveal');return n;}
  function note(text){return E('p','pr-note',text);}
  function display(r){if(valid(r))return r.display||num(r.value);return {insufficient:'样本不足',not_applicable:'不适用',not_computed:'尚未计算',no_result:'暂无记录',failed:'计算失败',skipped:'已跳过',disabled:'未启用'}[(r||{}).state]||'暂无记录';}
  function date(ts){var opts={timeZone:'Asia/Shanghai',year:'numeric',month:'2-digit',day:'2-digit'};if(!((data.privacy||{}).hide||[]).includes('precise_time'))Object.assign(opts,{hour:'2-digit',minute:'2-digit',hour12:false});return ts?new Date(ts).toLocaleString('zh-CN',opts):'时间未公开';}
  function tabs(parent,modes,paint){var bar=E('div','pr-tabs pr-reveal');modes.forEach(function(m,i){var b=btn(m.label,function(){Array.from(bar.children).forEach(function(n,j){n.setAttribute('aria-pressed',i===j);});paint(m);},'pr-tab');b.setAttribute('aria-pressed',i===0);A(bar,b);});A(parent,bar);if(modes.length)paint(modes[0]);return bar;}
  function empty(parent,text){A(parent,E('p','pr-empty',text));}
  function expressions(inst,pid,box){
    var habit=row(inst,'word.habit::main',pid),meme=row(inst,'meme.hot::personal',pid),quote=row(inst,'rec.topText::personal',pid),modes=[],limit=count(inst.options.wordCount,1,5);
    if(valid(habit)&&habit.wordDetails&&habit.wordDetails.length)modes.push({label:'常用特色词',type:'word',items:habit.wordDetails.map(function(r){return {text:r.word,count:r.count};})});
    if(valid(meme)&&(meme.top||[]).length)modes.push({label:'群内常用语',type:'meme',items:meme.top});
    if(modes.length>1){var combined=[],seen=new Set();modes.forEach(function(m){m.items.filter(function(r){return m.type!=='meme'||Array.from(r.text).length>1;}).forEach(function(r){if(!seen.has(r.text)){seen.add(r.text);combined.push(Object.assign({},r,{kind:m.type}));}});});modes.unshift({label:'精选',type:'mixed',items:combined.slice(0,limit)});}
    A(box,title(inst,'A FEW FAMILIAR WORDS'));var content=E('div','pr-expression-body pr-reveal');
    tabs(box,modes,function(mode){U.clear(content);var words=E('div','pr-expression-words');mode.items.slice(0,limit).forEach(function(r,i){var kind=r.kind||mode.type,b=btn('',function(){var detail=E('div','pr-expression-detail');A(detail,E('strong','',r.text),E('p','',num(r.count)+' 次'),note(kind==='meme'?'你发过的消息里，有 '+num(r.count)+' 条用到了这个表达。每条消息最多计一次。':'这个词在你发的消息里跨天出现。次数按个人词语分析结果统计，顺序不只看次数。'));dialog(kind==='meme'?'群内常用语':'常用特色词',detail);},'pr-expression-word word-'+i);b.dataset.prWord=r.text;A(b,E('strong','',r.text),E('span','',(mode.type==='mixed'?(kind==='meme'?'常用语 · ':'特色词 · '):'')+num(r.count)+' 次'));A(words,b);});A(content,words,note(mode.type==='meme'?'群里常说的话，你也发过。次数按命中消息计。':mode.type==='mixed'?'特色词按词频计，群内常用语按消息计。':'跨天出现的词，结合你的使用次数和全群词频排序。'));});
    if(modes.length)A(box,content);else if(inst.options.showRepeatedText===false||!valid(quote)||!quote.text)empty(box,'这段记录里，还没凑出足够稳定的词语。');
    if(inst.options.showRepeatedText!==false&&valid(quote)&&quote.text&&!modes.some(function(m){return m.items.some(function(r){return r.text===quote.text;});})){var q=E('div','pr-familiar-quote pr-reveal');var hits='你发了 '+num(quote.value)+' 次'+(Number.isFinite(quote.groupCount)?' · 全群共 '+num(quote.groupCount)+' 次':'');
      A(q,E('span','',quote.value===1?'群里重复过，你也说过':'你重复发过的话'),E('blockquote','',quote.text+(quote.truncated?'…':'')),E('span','',hits));A(box,q);}
    A(box,stamp(pid),commentary(inst,pid));
  }
  function svg(tag,attrs){var n=document.createElementNS('http://www.w3.org/2000/svg',tag);Object.entries(attrs||{}).forEach(function(p){n.setAttribute(p[0],p[1]);});return n;}
  function rhythm(inst,pid,box){
    var hour=row(inst,'time.hour::personal',pid),month=row(inst,'time.month::personal',pid),week=row(inst,'time.weekday::personal',pid),days=row(inst,'life.activePeople::personal',pid),content=E('div','pr-rhythm-body pr-reveal'),modes=[];
    if(valid(hour)&&hour.bins)modes.push({label:'一天里的时间',kind:'hour'});if(valid(month)&&month.bins)modes.push({label:'这几个月',kind:'month'});
    A(box,title(inst,'WHEN YOU SHOW UP'));tabs(box,modes,paint);A(box,content);
    var strip=E('div','pr-week-strip pr-reveal');if(valid(week)&&week.bins){var max=Math.max.apply(null,[1].concat(week.bins));week.bins.forEach(function(v,i){var item=E('div');item.title='星期'+'一二三四五六日'[i]+' · '+num(v)+' 条';item.setAttribute('aria-label',item.title);var mark=E('i');mark.style.setProperty('--heat',v/max);A(item,E('span','','一二三四五六日'[i]),mark,E('small','',num(v)));A(strip,item);});}A(box,strip);
    if(valid(days)){var streak=E('div','pr-streak pr-reveal');A(streak,E('span','','最长连续发言'),E('strong','',num(days.streakDays)),E('span','','天'));A(box,streak);}
    A(box,stamp(pid),commentary(inst,pid));
    function paint(mode){U.clear(content);if(mode.kind==='hour'){
      var selected=Number.isInteger(hour.hour)?hour.hour:0,plot=svg('svg',{viewBox:'0 0 320 320',role:'group','aria-label':'一天24小时发言分布'}),readout=E('div','pr-clock-readout'),clock=E('div','pr-clock'),maximum=Math.max.apply(null,[1].concat(hour.bins));
      A(plot,svg('circle',{cx:160,cy:160,r:106,fill:'none',stroke:'#eeeeF4','stroke-width':1}));
      hour.bins.forEach(function(v,i){var angle=(i/24*360-90)*Math.PI/180,inner=85,outer=inner+52*v/maximum,line=svg('line',{x1:160+inner*Math.cos(angle),y1:160+inner*Math.sin(angle),x2:160+outer*Math.cos(angle),y2:160+outer*Math.sin(angle),'stroke-width':8,'stroke-linecap':'round',class:'pr-hour-spoke'}),hit=svg('line',{x1:160+78*Math.cos(angle),y1:160+78*Math.sin(angle),x2:160+141*Math.cos(angle),y2:160+141*Math.sin(angle),'stroke-width':17,stroke:'transparent',class:'pr-hour-hit',tabindex:0,role:'button','aria-label':i+'点，'+v+'条'});var label=svg('title');label.textContent=i+'点 · '+num(v)+' 条';A(line,label);A(plot,line,hit);function choose(){selected=i;update();}hit.onclick=choose;hit.onkeydown=function(e){if(e.key==='Enter'||e.key===' '){e.preventDefault();choose();}};});
      [[0,160,16],[6,307,165],[12,160,312],[18,12,165]].forEach(function(r){var label=svg('text',{x:r[1],y:r[2],'text-anchor':'middle',class:'pr-clock-label'});label.textContent=String(r[0]).padStart(2,'0');A(plot,label);});
      var slider=E('input','pr-hour-slider');slider.type='range';slider.min=0;slider.max=23;slider.value=selected;slider.setAttribute('aria-label','选择小时');slider.oninput=function(){selected=Number(slider.value);update();};A(clock,plot,readout);A(content,clock,slider,note('点刻度或拖动，看看每个小时。'));
      function update(){U.clear(readout);A(readout,E('strong','',String(selected).padStart(2,'0')),E('span','',selected+'点 — '+(selected+1)+'点'),E('b','',num(hour.bins[selected])+' 条'));slider.value=selected;Array.from(plot.querySelectorAll('.pr-hour-spoke')).forEach(function(n,i){n.classList.toggle('is-chosen',i===selected);});}update();
    }else{
      var selected=month.labels.indexOf(month.month);if(selected<0)selected=0;var detail=E('div','pr-month-reading'),bars=E('div','pr-month-bars'),maximum=Math.max.apply(null,[1].concat(month.bins));month.bins.forEach(function(v,i){var b=btn('',function(){selected=i;update();},'pr-month-bar');b.setAttribute('aria-label',month.labels[i]+'，'+num(v)+' 条');var track=E('div'),fill=E('i');fill.style.height=v/maximum*100+'%';A(track,fill);A(b,track,E('span','',month.labels[i].slice(5)));A(bars,b);});A(content,detail,bars,note('自然月消息数 · 首尾月份按实际导出范围统计'));
      function update(){U.clear(detail);A(detail,E('span','',month.labels[selected].replace('-',' / ')),E('strong','',num(month.bins[selected])),E('span','','条消息'));Array.from(bars.children).forEach(function(n,i){n.setAttribute('aria-pressed',i===selected);});}update();
    }}
  }
  function lengths(inst,pid,box){
    var avg=row(inst,'msg.avgChars::main',pid),short=row(inst,'msg.short::main',pid),long=row(inst,'msg.longPost::main',pid);A(box,title(inst,'HOW LONG IS A MESSAGE'));
    if(inst.options.showAverage!==false){
      var metric=E('div','pr-length-average pr-reveal');A(metric,E('strong','',valid(avg)?num(avg.value):'—'),E('span','','字 / 条，平均'),rank(inst,avg));A(box,metric);
      var bubbles=E('div','pr-length-bubbles pr-reveal');(valid(avg)&&avg.lengthBins||[]).forEach(function(r,i){var line=E('div','pr-length-row length-'+i),bubble=btn('',function(){var detail=E('div');A(detail,E('p','',label(r)+' · '+num(r.count)+' 条'),note(r.min===0?'0 字表示没有正文，不等于没有图片或其他内容。':'字数按分析项的正文长度口径统计。'));dialog('这一档的消息',detail);},'pr-length-bubble');A(bubble,E('span','',label(r)),E('strong','',num(r.count)),E('small','','条'));A(line,bubble);A(bubbles,line);});if(!bubbles.children.length)empty(bubbles,'消息样本还不足以展示句长分布。');A(box,bubbles);
    }
    var small=E('div','pr-length-notes pr-reveal');
    if(inst.options.showShort!==false&&valid(short))A(small,E('p','','极短回复率 '+display(short)));
    if(inst.options.showLong!==false&&valid(long))A(small,E('p','','长文消息 '+display(long)));
    if(small.children.length)A(box,small);
    else if(inst.options.showAverage===false)empty(box,'没有开启且有记录的句长数据组。');
    A(box,stamp(pid),commentary(inst,pid));
    function label(r){return r.max===0?'0 字正文':r.max==null?r.min+' 字以上':r.min+'–'+r.max+' 字';}
  }
  function repetition(inst,pid,box){
    var repeat=row(inst,'meme.repeat::personal',pid),started=row(inst,'meme.repeatInitiators::main',pid),followed=row(inst,'meme.repeatFollowers::main',pid),mode=0,batch=0,batchSize=count(inst.options.examplesPerBatch,1,4);
    var modes=[{key:'showStarted',kind:'started',label:'起头 / 段',value:valid(repeat)?repeat.segments:null,rank:started,items:valid(repeat)?repeat.startedExamples||[]:[],description:'你起头的复读片段 · 起头不代表原创'},
      {key:'showFollowed',kind:'followed',label:'接着复读 / 次',value:valid(repeat)?repeat.followed:null,rank:followed,items:valid(repeat)?repeat.followedExamples||[]:[],description:'你接过别人话的片段 · 次数还包含两条跟随及同人重复'}].filter(function(group){return inst.options[group.key]!==false;});
    A(box,title(inst,'THE ECHO, WITH YOU IN IT'));
    if(!modes.length){empty(box,'本屏没有开启复读数据组。');return;}
    if(modes.length>1&&!modes[0].items.length&&modes[1].items.length)mode=1;
    var counts=E('div','pr-repeat-counts pr-reveal');counts.setAttribute('role','group');counts.setAttribute('aria-label','点击数字切换复读片段');modes.forEach(function(r,i){var n=btn('',function(){mode=i;batch=0;paint();},'pr-repeat-mode');n.setAttribute('aria-label',r.kind==='started'?'查看你起头的复读片段':'查看你接过的复读片段');A(n,E('strong','',num(r.value)),E('span','',r.label),rank(inst,r.rank));A(counts,n);});A(box,counts);
    var hint=E('p','pr-repeat-hint pr-note'),wall=E('div','pr-echoes pr-reveal'),next=btn('再听几句',function(){batch++;paint();},'pr-echo-next pr-button');wall.setAttribute('aria-live','polite');A(box,hint,wall,next,stamp(pid),commentary(inst,pid));paint();
    function paint(){var selected=modes[mode],items=selected.items;U.clear(wall);box.dataset.repeatMode=selected.kind;Array.from(counts.children).forEach(function(n,i){n.setAttribute('aria-pressed',i===mode);});hint.textContent=selected.description;next.hidden=items.length<=batchSize;var start=batch*batchSize%Math.max(1,items.length),show=items.slice(start,start+batchSize);if(show.length<Math.min(batchSize,items.length))show=show.concat(items.slice(0,Math.min(batchSize,items.length)-show.length));show.forEach(function(r,i){var card=btn('',function(){var detail=E('div','pr-echo-detail');A(detail,E('blockquote','',r.text),E('p','','这一段 '+num(r.count)+' 条 · '+date(r.ts)),note(selected.kind==='started'?'当前成员起头的片段，不表示原创。':'当前成员接过别人话的片段。'));var people=E('div','pr-echo-people');r.members.forEach(function(p){A(people,face(p,'',p!==pid));});A(detail,people);dialog('这段复读',detail);},'pr-echo echo-'+i);card.dataset.repeatInitiator=r.initiator;A(card,E('blockquote','',r.text));var foot=E('div','pr-echo-foot'),people=E('div','pr-echo-faces');var ordered=[pid].concat(r.members.filter(function(p){return p!==pid;}));ordered.slice(0,4).forEach(function(p){A(people,face(p));});A(foot,people,E('span','',(selected.kind==='started'?'你起的头 · ':'接过别人的 · ')+num(r.count)+' 条'));A(card,foot);A(wall,card);});if(!wall.children.length)empty(wall,selected.value===0?(selected.kind==='started'?'这段记录里，还没有你起头的复读段。':'这段记录里，还没有接着复读的记录。'):'有统计次数，但没有符合当前分类的公开片段。');}
  }
  function records(inst,pid,box){
    var longest=row(inst,'rec.longest::personal',pid),flood=row(inst,'msg.flood::main',pid),surge=row(inst,'topic.surge::personal',pid),modes=[],paper=E('div','pr-record-body pr-reveal');
    if(inst.options.showLongest!==false&&valid(longest)&&longest.text)modes.push({label:'最长一条',kind:'long',data:longest});if(inst.options.showFlood!==false&&valid(flood)&&flood.value>0)modes.push({label:'最长连发',kind:'flood',data:flood});if(inst.options.showSurge!==false&&valid(surge)&&surge.word)modes.push({label:'那天高频词',kind:'surge',data:surge});A(box,title(inst,'A MOMENT FROM THE CHAT'));tabs(box,modes,paint);if(!modes.length)empty(paper,'没有开启且有记录的数据组。');A(box,paper,stamp(pid),commentary(inst,pid));
    function paint(mode){U.clear(paper);var r=mode.data,head=E('div','pr-record-number');A(head,E('strong','',num(r.value)),E('span','',mode.kind==='long'?'字，一条消息':mode.kind==='flood'?'条，连续发送':'次，那天你提到'),rank(inst,r));A(paper,head);
      if(mode.kind==='surge'){A(paper,E('div','pr-surge-word',r.word),E('p','pr-record-time',r.day||'日期未公开'),note('按当天出现次数计，同一条消息里重复提到也算。'),btn('这个词怎么选出来的？',function(){var detail=E('div','pr-stat-detail');A(detail,E('strong','',r.word),E('p','',r.day+' · 你当天提到 '+num(r.value)+' 次'),note('同一条消息里重复出现也逐次计数。比较每个词的单日峰值和你活跃期间的日均次数，选出达到门槛后偏离最明显的词。'),note('偏离程度 z = '+num(r.z)+'。名次比较的是每位成员各自选中词的单日次数，不是这个词的全群使用榜。'));dialog('那天高频词',detail);},'pr-record-open'));return;}
      A(paper,E('p','pr-record-time',date(r.ts)));var sheet=E('div','pr-record-sheet');A(sheet,E('p','pr-sheet-label',mode.kind==='long'?'消息原文':'连发片段摘录'),E('blockquote','',r.text||'这段连发没有可展示的文本。'));A(paper,sheet);if(r.text)A(paper,btn(U.iconText(mode.kind==='long'?'展开原文':'展开片段','up-right'),function(){var content=E('div','pr-record-full');A(content,E('p','',date(r.ts)),E('blockquote','',r.text));if(r.truncated)A(content,note('原文超过展示上限，此处保留前 12,000 字符。'));if(mode.kind==='flood')A(content,note('这是分析输出保留的片段摘录，不代表全部连发内容。'));dialog(mode.label,content);},'pr-record-open'));
    }
  }
  function extras(inst,pid,box){
    A(box,title(inst,'AND A FEW MORE NUMBERS'));
    var emoteLabel=(data.capabilities&&!data.capabilities.includes('emote.market_face'))?'表情总计':'四类表情';
    var picks=[['emote.count::main',emoteLabel],['social.replySent::main','发出回复'],['social.replyRecv::main','收到回复'],['msg.recall::main','撤回次数'],['word.punctOnly::main','纯标点消息'],['rec.copyPaste::main','重复粘贴'],['social.forward::main','合并消息搬运工'],['time.night::main','深夜份额']];
    var extrasPool=[['media.voiceLength::main','语音总时长'],['share.miniApp::personal','常发小程序'],['share.videoFeed::personal','常发视频号'],['share.article::personal','常发公众号'],['play.wallet::main','红包与转账'],['play.solitaire::main','群接龙'],['media.call::main','音视频通话']];
    var activeExtras=extrasPool.filter(function(item){var r=row(inst,item[0],pid);return valid(r)&&Number(r.value)>0;});
    if(activeExtras.length){
      var replaceable=[4,5,6].filter(function(idx){var cur=row(inst,picks[idx][0],pid);return !(valid(cur)&&Number(cur.value)>0);});
      activeExtras.slice(0,Math.min(3,replaceable.length)).forEach(function(item,i){picks[replaceable[i]]=item;});
    }
    var grid=E('div','pr-extra-grid pr-reveal');
    picks.forEach(function(p){var r=row(inst,p[0],pid),tile=btn('',function(){var content=E('div','pr-stat-detail'),spec=(data.reader.outputs||{})[p[0]];A(content,E('strong','',display(r)),E('p','',spec?spec.description:''));if(valid(r)&&r.rank!=null)A(content,note('全群第 '+r.rank+' / '+r.of+' 名'));if(r&&r.state==='insufficient')A(content,note('已有 '+num(r.n)+' 个样本，需要 '+num(r.minN)+' 个。'));dialog(p[1],content);},'pr-extra');A(tile,E('span','',p[1]),E('strong','',display(r)),rank(inst,r));A(grid,tile);});A(box,grid);var newcomer=row(inst,'life.newcomers::people',pid);if(valid(newcomer)&&newcomer.joined)A(box,note('这段时间加入群聊 · 入群后发言 '+num(newcomer.value)+' 条 · '+num(newcomer.days)+' 天活跃'));
    A(box,btn(U.iconText('查看全部个人数据','up-right'),function(){var content=E('div','pr-all-data'),groups=new Map();Object.entries(inst.inputs||{}).forEach(function(p){var source=p[1].personalSource,spec=data.reader.outputs[source];if(!spec)return;if(!groups.has(spec.domain))groups.set(spec.domain,[]);groups.get(spec.domain).push([source,spec]);});groups.forEach(function(items,domain){var d=E('details');A(d,E('summary','',domain+' · '+items.length+' 项'));d.addEventListener('toggle',function(){if(!d.open||d.dataset.loaded)return;d.dataset.loaded='true';items.forEach(function(p){var r=row(inst,p[0],pid),line=E('div','pr-data-line');A(line,E('span','',p[1].name),E('strong','',display(r)),rank(inst,r));if(r&&r.state==='insufficient')A(line,note('样本 '+num(r.n)+' / '+num(r.minN)));A(d,line);});});A(content,d);});dialog('个人数据明细',content);},'pr-all-data-open pr-button'),stamp(pid),commentary(inst,pid));
  }
  function closing(inst,pid,box){
    var who=member(pid),mbti=row(inst,'play.mbti::main',pid),count=row(inst,'msg.count::main',pid),days=row(inst,'life.activePeople::personal',pid),chars=row(inst,'msg.chars::main',pid),followed=row(inst,'meme.repeatFollowers::main',pid),habit=row(inst,'word.habit::main',pid),top=row(inst,'pack.top::personal',pid),partners=row(inst,'rel.closest::personal',pid);
    A(box,title(inst,'MY GROUP CHAT / RECAP'));var range=data.group.selectedRange||data.group.range;if(Array.isArray(range)&&range.length===2)A(box,E('p','pr-share-period pr-reveal',range.join(' — ')));
    var portrait=E('div','pr-closing-portrait pr-reveal');A(portrait,face(pid,'pr-closing-self'),E('span','pr-closing-type',valid(mbti)&&mbti.type||'RECAP'));var candidates=valid(top)?top.top||[]:[],chosen=((data.media||{}).personal||{})[pid]||[],image=candidates.find(function(r){return chosen.some(function(s){return s.md5===r.md5;})&&((data.media||{}).images||{})[r.md5];});if(image){var sticker=E('img','pr-closing-sticker');sticker.src=data.media.images[image.md5];sticker.alt='这位成员的常用图';A(portrait,sticker);}A(box,portrait,E('h2','pr-closing-name pr-reveal',who.name));if(valid(mbti)&&mbti.type)A(box,btn(U.iconText('读懂 '+mbti.type,'up-right'),function(){dialog(mbti.type+' · 字母说明',window.QQ_RECAP.mbtiLegend(mbti.type,mbtiContext().longMessageChars));},'pr-letter-help'));
    var hero=E('div','pr-share-message pr-reveal'),value=E('div');A(value,statNumber(count,112),E('span','','条消息'));A(hero,value,rank(inst,count));A(box,hero);
    var stats=E('div','pr-closing-stats pr-reveal'),columns=0;
    [[days,'天发言'],[chars,'字正文'],[followed,'次接着复读']].forEach(function(r){
      var n=E('div'),number=E('strong','',valid(r[0])?num(r[0].value):'—'),width=Math.max(5,number.textContent.length);
      columns+=width;n.style.flexGrow=width;A(n,number,E('span','',r[1]),rank(inst,r[0]));A(stats,n);
    });
    stats.style.setProperty('--pr-number-fit',(126/columns)+'cqw');A(box,stats);
    if(valid(habit)&&habit.wordDetails&&habit.wordDetails.length){var signature=E('div','pr-share-word pr-reveal');var words=habit.wordDetails.map(function(w){return w.word;}).filter(Boolean),readout=E('strong','',words[0]);
      A(signature,E('span','','常挂在嘴边'),readout);A(box,signature);
      var probe=document.createElement('canvas').getContext('2d');
      function fitSignature(){if(!probe||!readout.isConnected||!readout.clientWidth)return;var css=getComputedStyle(readout);probe.font=[css.fontWeight,css.fontSize,css.fontFamily].join(' ');readout.textContent=U.fitPhrases(words,readout.clientWidth,function(value){return probe.measureText(value).width;});}
      var resize=new ResizeObserver(fitSignature);resize.observe(readout);signatureObservers.push(resize);document.fonts?.ready.then(fitSignature);}
    if(valid(partners)&&partners.partners&&partners.partners.length){var together=E('div','pr-share-together pr-reveal'),people=E('div','pr-closing-people');partners.partners.slice(0,6).forEach(function(p){var avatar=face(p.pid);avatar.title=p.name;A(people,avatar);});A(together,note('互动次数靠前的群友（含单向）'),people);A(box,together);}
    var actions=E('div','pr-share-actions');A(actions,note(valid(mbti)&&mbti.type?'按群聊行为分类 · 仅供娱乐。':'统计仅限这段导出范围。'));A(box,actions,commentary(inst,pid));
  }
  function render(inst,pid){var box=E('article','module pr-story');box.dataset.mod=inst.module;box.dataset.prMember=pid;var kind=env.manifest.modules[inst.module].renderer.split('.')[1];box.classList.add('pr-page-'+kind);({identity:identity,gallery:gallery,expressions:expressions,rhythm:rhythm,connections:connections,lengths:lengths,repetition:repetition,records:records,extras:extras,closing:closing}[kind]||function(){})(inst,pid,box);return box;}
  function scene(s,draw){var page=E('section','sc pr-sc');page.dataset.scene=s.id;page.dataset.tier=s.tier;page.dataset.entrance='pending';var top=E('div','pr-page-top');A(top,E('span','','GROUP CHAT / PERSONAL RECAP'),E('span','',String(s.no).padStart(2,'0')));A(page,top);s.modules.forEach(function(inst){if(inst.module)A(page,draw(inst));});var sharing=!!page.querySelector('.pr-page-closing');if(sharing)page.classList.add('pr-share-sc');var footer=E('footer','pr-page-foot');A(footer,E('span','',data.group.name||'群聊 Recap'));if(sharing&&!((data.privacy||{}).hide||[]).includes('personal_entry')){var pid=page.querySelector('.pr-story').dataset.prMember;var poster=btn(U.iconText('生成个人海报','up-right'),function(event){window.QQ_RECAP_POSTER.open(data,window.QQ_STAGE,pid,event.currentTarget);},'pr-poster-open');poster.dataset.poster='open';A(page.querySelector('.pr-share-actions'),poster);}else A(footer,E('span','',U.iconText('往下，接着看','down')));A(page,footer);return page;}
  function enter(page){if(!page||page.dataset.entrance==='ready')return;if(document.documentElement.dataset.editorMotion==='static'){page.dataset.entrance='ready';return;}var story=page.querySelector('.pr-story');if(!story)return;page.querySelectorAll('.pr-reveal').forEach(function(n,i){n.getAnimations().forEach(function(a){a.cancel();});if(!reduced()&&!n.matches('[data-recap-flight]')&&!n.querySelector('[data-recap-flight]'))n.animate([{opacity:0,transform:'translateY('+(16+i*2)+'px)'},{opacity:1,transform:'translateY(0)'}],{duration:600,delay:i*65,easing:'cubic-bezier(.2,.75,.2,1)',fill:'backwards'});});page.dataset.entrance='ready';}
  function observe(page){if(!observer)observer=new IntersectionObserver(function(entries){entries.forEach(function(e){if(e.intersectionRatio>=.2)enter(e.target);else if(!e.isIntersecting){e.target.dataset.entrance='pending';e.target.querySelectorAll('.pr-reveal').forEach(function(n){n.getAnimations().forEach(function(a){a.cancel();});});}});},{threshold:[0,.2]});observer.observe(page);}
  function reset(){signatureObservers.forEach(function(resize){resize.disconnect();});signatureObservers=[];if(observer){observer.disconnect();observer=null;}if(window.QQ_RECAP_MOTION)window.QQ_RECAP_MOTION.reset();document.querySelectorAll('.pr-dialog').forEach(function(d){d.remove();});}
  window.QQ_PERSONAL_RECAP={init:function(snapshot,tools){reset();data=snapshot;env=tools;},render:render,scene:scene,observe:observe,enter:enter,reset:reset};
})();
