/* A separate offline reading route, with curated chapters over published personal facts. */
(function () {
  'use strict';
  var U=window.QQ_UTIL,E=U.el,A=U.add,data,env,selected='',viewing='',page,body,searchBox,notice,matches;
  var current=null,mount=null,personalLayout=null,bindings=[],restoreFocus,returnY=0,returnTitle='',active=false,pushed=false,picker,browseButton,searchY=0,findDialog=null;
  function personalEnabled(){return !((data.privacy||{}).hide||[]).includes('personal_entry');}
  function numeric(v){return typeof v==='number'&&isFinite(v);}
  function fmt(v){return numeric(v)?v.toLocaleString('zh-CN',{maximumFractionDigits:1}):String(v||'');}
  function state(row){return {insufficient:'样本还不够',not_applicable:'这一项暂不适用',not_computed:'这一项尚未计算',no_result:'这次没有留下记录',failed:'这一项未能算出结果',disabled:'这一项未启用'}[row.state]||row.display||'暂无结果';}
  function projection(source){var outputs=(data.reader||{}).outputs||{};return outputs[source]||null;}
  function cell(source){var spec=projection(source);if(current){var refs=Object.values(current.inputs||{}).map(function(p){return p.personalSource;});if(current.source)refs.push(current.source);if(!refs.includes(source))return null;}return spec&&(spec.rows[viewing]||{state:spec.status==='ok'?'no_result':spec.status})||null;}
  function valid(row){return !!row&&!row.state;}
  function cellText(row){return row.state?state(row):row.display||(row.value===undefined?'暂无结果':fmt(row.value));}
  function member(pid){return data.roster.find(function(m){return m.pid===pid;});}
  function button(label,action,cls){var b=E('button',cls||'',label);b.type='button';b.onclick=action;return b;}
  function memberPicker(self,onPick){
    var root=E('section','personal-finder'),heading=E('div','personal-finder-heading'),form=E('form','personal-search'),input=E('input'),list=E('div','personal-matches'),status=E('p','personal-search-note'),more=button('再显示一些',function(){limit+=12;paint();},'personal-finder-more'),limit=12,busy=false;
    A(heading,E('p','personal-finder-eyebrow',self?'FIND YOURSELF':'MEMBERS / PERSONAL RECAP'),E('h1','',self?'找到你，\n数据就对上了。':'看看谁的\n群聊 Recap？'),E('p','personal-finder-intro',self?'选中自己后，每一屏都会带上你的数据。':'点一位成员，打开 TA 的个人回顾。'));
    input.type='search';input.autocomplete='off';input.spellcheck=false;input.placeholder=data.addressing==='uin'?'搜名字 / QQ 号':'搜报告里的名字';input.setAttribute('aria-label',self?'输入昵称查找自己':input.placeholder);
    var submit=E('button','','查找'),icon=E('span','personal-search-icon','⌕');icon.setAttribute('aria-hidden','true');submit.type='submit';A(form,icon,input,submit);status.setAttribute('role','status');status.setAttribute('aria-live','polite');list.setAttribute('aria-label',self?'选择自己':'选择要查看的成员');
    function found(){var q=input.value.trim().toLocaleLowerCase();return data.roster.filter(function(m){return !q||m.name.toLocaleLowerCase().includes(q)||data.addressing==='uin'&&(m.address===q||m.pid===q);});}
    async function pick(m,b){if(busy)return;busy=true;root.setAttribute('aria-busy','true');b.disabled=true;status.textContent='正在读取 '+m.name+' 的数据…';try{await onPick(m.pid); }catch(error){status.textContent=error.message||'暂时没能读取，请再试一次。';}finally{busy=false;root.removeAttribute('aria-busy');b.disabled=false;}}
    function paint(){U.clear(list);var all=found(),q=input.value.trim();status.textContent=q?'找到 '+all.length+' 位成员':'共 '+data.roster.length+' 位成员 · 可以直接点选，也可以搜索';all.slice(0,limit).forEach(function(m){var row=button('',function(){pick(m,row);},'personal-member rc-member-choice'),face=E('span','personal-member-face'),url=window.QQ_STAGE.avatarUrl(m.pid);face.textContent=(m.name||'群').slice(0,1);if(url){var img=E('img');img.src=url;img.alt='';img.loading='lazy';img.referrerPolicy='no-referrer';img.onerror=function(){img.remove();};A(face,img);}var label=E('span','personal-member-label');A(label,E('span','personal-member-name',m.name));if(m.pid===selected)A(label,E('small','','已标记为我'));else if(!self&&m.pid===viewing)A(label,E('small','','当前查看'));A(row,face,label,E('span','personal-member-action',self?(m.pid===selected?'已选中':'这是我'):'查看 ↗'));row.setAttribute('aria-label',m.name+'，'+(self?'标记为我':'查看 Recap'));A(list,row);});more.hidden=all.length<=limit;more.textContent='再显示 '+Math.min(12,Math.max(0,all.length-limit))+' 位';if(!all.length){var empty=E('div','personal-finder-empty');A(empty,E('strong','','没有找到这个名字'),E('p','','试试名字中的几个字，或检查输入。'));A(list,empty);}}
    input.oninput=function(){limit=12;paint();};form.onsubmit=function(e){e.preventDefault();if(busy)return;var all=found(),q=input.value.trim().toLocaleLowerCase(),exact=all.filter(function(m){return m.name.toLocaleLowerCase()===q||data.addressing==='uin'&&(m.address===q||m.pid===q);});if(q&&(exact.length===1||all.length===1)){var m=exact.length===1?exact[0]:all[0],index=all.indexOf(m);if(index>=limit){limit=index+1;paint();}pick(m,list.children[index]);}else{paint();var first=list.querySelector('button');if(first&&q)first.focus();}};
    A(root,heading,form,status,list,more);paint();return {node:root,input:input,status:status,matches:list,refresh:paint,reset:function(){input.value='';limit=12;paint();}};
  }
  function browse(force){var open=force===undefined?!page.classList.contains('pr-searching'):force;if(!viewing)open=true;if(open){if(!page.classList.contains('pr-searching'))searchY=scrollY;picker.reset();page.classList.add('pr-searching');browseButton.textContent=viewing?'继续阅读':'浏览成员';browseButton.setAttribute('aria-expanded','true');window.scrollTo({top:0,behavior:'instant'});searchBox.focus({preventScroll:true});}else{page.classList.remove('pr-searching');browseButton.textContent='浏览成员';browseButton.setAttribute('aria-expanded','false');window.scrollTo({top:searchY,behavior:'instant'});browseButton.focus({preventScroll:true});}}
  function findSelf(afterSelect){if(!personalEnabled())return;if(findDialog&&findDialog.open)return;var d=E('dialog','personal-find-dialog'),close=button('关闭',function(){d.close();},'personal-finder-close'),p=memberPicker(true,async function(pid){await selectSelf(pid);d.close();if(typeof afterSelect==='function')requestAnimationFrame(function(){afterSelect(pid);});});d.setAttribute('aria-label','找到自己');A(d,close,p.node);document.body.appendChild(d);findDialog=d;d.addEventListener('close',function(){d.remove();if(findDialog===d)findDialog=null;});d.addEventListener('click',function(e){if(e.target===d)d.close();});d.showModal();p.input.focus({preventScroll:true});}
  function openSelf(){if(!personalEnabled())return;if(member(selected))open(selected);else findSelf(function(pid){open(pid);});}
  function paragraph(parent,text,cls){A(parent,E('p',cls||'personal-copy',text));}
  function rank(parent,row){if((!current||current.options.showRanks!==false)&&valid(row)&&row.rank!=null)A(parent,E('p','personal-rank','全群第 '+row.rank+' 名 / '+row.of+' 人'));}
  function fact(parent,ref,label,copy){var row=cell(ref),box=E('article','personal-stat');A(box,E('h3','',label));if(valid(row)){A(box,E('strong','',cellText(row)));rank(box,row);if(copy)paragraph(box,copy);}else paragraph(box,row?state(row):'这一项尚未计算','personal-state');A(parent,box);return box;}
  function chapter(id,no,title,intro){var s=E('article','module personal-chapter');s.id='personal-'+id;s.dataset.chapter=id;A(s,E('p','personal-eyebrow',no+' / YOUR CHAT STORY'),E('h2','',title));paragraph(s,intro);A(mount||body,s);return s;}
  function unavailable(parent,row){paragraph(parent,row?state(row):'这次没有可展示的个人记录','personal-state');if(row&&row.state==='insufficient')paragraph(parent,'已有 '+(row.n||0)+' 个样本，需要 '+(row.minN||0)+' 个。','personal-state');}
  function chart(parent,payload,cfg,options){return window.STANDARD_CHARTS.render(payload,parent,cfg,Object.assign({showDetails:false},options||{}),{sticker:function(key){return ((data.media||{}).images||{})[key]||'';},avatar:env.avatar,avatarUrl:function(pid){return window.QQ_STAGE.avatarUrl(pid);},name:function(pid){return (member(pid)||{}).name||pid;},detail:function(){}});}
  function markSelf(){selected=viewing;bindings.forEach(paintBinding);drawReport();}
  function paintBinding(binding){
    U.clear(binding.node);var spec=projection(binding.source),row=spec&&spec.rows[selected],who=member(selected);
    if(!who){A(binding.node,button(binding.options.prompt || '这一项，你的表现是？ →',binding.options.find || function(){open();},'your-result-enter'));return;}
    A(binding.node,env.avatar({key:who.pid,name:who.name}),E('span','your-result-name',binding.options.showName ? (binding.options.label || '你的这一项')+' · '+who.name : binding.options.label || '你的这一项'));
    var text=E('div','your-result-value');A(text,E('strong','',row?cellText(row):state({state:spec?spec.status:'not_computed'})));if(valid(row)&&row.rank!=null)A(text,E('span','','全群第 '+row.rank+' 名 / '+row.of+' 人'));A(binding.node,text);
  }
  function attach(parent,source,options){if(!personalEnabled())return;if(!projection(source))return;var node=E('aside','your-result');bindings.push({node:node,source:source,options:options || {}});A(parent,node);paintBinding(bindings[bindings.length-1]);}
  function cover(who){
    var s=chapter('opening','00','这份群聊里，也有你的故事','同一段群聊，从你的视角再看一次。这里的每个片段，都来自报告所选范围内的实际记录。');s.classList.add('personal-opening');
    var head=E('header','personal-hero');A(head,env.avatar({key:who.pid,name:who.name}),E('h1','',who.name),E('p','',data.group.name||'群聊回顾'));A(s,head);
    if(viewing!==selected)A(s,button('这是我，标记我的数据',markSelf,'personal-set-self'));
    var count=cell('msg.count::main'),chars=cell('msg.chars::main'),lead=E('div','personal-big-number');A(lead,E('strong','',valid(count)?fmt(count.value):fmt(who.messages)),E('span','','次发言，留下你的声音'));A(s,lead);rank(s,count);
    paragraph(s,valid(chars)?'这些消息里，文字一共留下了 '+cellText(chars)+'。长长短短，都是这段群聊的一部分。':'有些话很短，有些话很长。往下翻，看看你的聊天节奏。');
    var highlights=E('div','personal-highlights');fact(highlights,'msg.avgChars::main','一句话的分量','短句干脆，长句铺开。这里记下你平均每次写了多长。');fact(highlights,'life.span::personal','从初见到最近','记录里的首末发言跨度，陪这份回顾走过一段时间。');A(s,highlights);
    var links=E('nav','personal-chapter-links');links.setAttribute('aria-label','个人报告章节');(window.QQ_STAGE.personalScenes?window.QQ_STAGE.personalScenes(viewing):personalLayout.scenes||[]).forEach(function(scene){var inst=scene.modules.find(function(m){return m.module;}),label=inst&&inst.options.title;if(!label)return;A(links,button(label,function(){var target=body.querySelector('[data-scene="'+CSS.escape(scene.id)+'"]');if(target)target.scrollIntoView({behavior:window.matchMedia('(prefers-reduced-motion: reduce)').matches?'instant':'smooth'});}));});A(s,links);
  }
  function rhythm(){
    var s=chapter('rhythm','01','你的聊天时钟，几点亮起','一天有二十四格，有些时刻更容易遇到你。点按图形，可以查看每一格的消息数。'),row=cell('time.hour::personal');
    if(valid(row)&&Array.isArray(row.bins)){var bins=row.bins.map(function(v,i){return {key:String(i),label:String(i).padStart(2,'0')+' 点',value:v,display:fmt(v)+' 条'};});chart(s,{prim:'dist',bins:bins},{itemId:'time.hour',title:'你的 24 小时',view:'columns',personal:true});}else unavailable(s,row);
    var pair=E('div','personal-highlights');fact(pair,'time.night::main','深夜的那部分','夜间区间沿用本项设置，只描述消息出现的时间。');fact(pair,'time.early::main','清晨的那部分','有人带着困意道晚安，也有人在这里开始一天。');A(s,pair);
    var week=cell('time.weekday::personal');if(valid(week)&&Array.isArray(week.bins)){var strip=E('div','personal-week');week.bins.forEach(function(v,i){var item=E('div','');A(item,E('span','',['一','二','三','四','五','六','日'][i]),E('strong','',fmt(v)),E('small','','条'));A(strip,item);});A(s,E('h3','personal-subtitle','一周里，哪天最常见到你'),strip);}
  }
  function voice(){
    var s=chapter('voice','02','有时一句，有时一大段','字数、短回复和连续发言，拼出你的表达节拍。一句点头，也能让对话往前走。'),avg=cell('msg.avgChars::main');
    var bubble=E('div','personal-speech');A(bubble,E('span','','你的一条消息，平均写下'),E('strong','',valid(avg)?cellText(avg):'等待足够的样本'));rank(bubble,avg);A(s,bubble);
    var grid=E('div','personal-highlights');fact(grid,'msg.short::main','轻轻接一句','极短回复也可能是点头、应和，或话题之间的一次接力。');var flood=cell('msg.flood::main');fact(grid,'msg.flood::main','连着说的时刻',valid(flood)&&numeric(flood.longest)?'记录中最长的一段连发有 '+fmt(flood.longest)+' 条消息。':'一条接一条，是聊天中的另一种节拍。');fact(grid,'social.replySent::main','接住别人的话','按明确回复消息统计，和自然相邻的接话并不完全相同。');fact(grid,'social.replyRecv::main','你的话被接住','有人把回复指向了你的消息，留下了可识别的接话记录。');A(s,grid);
  }
  function words(){
    var s=chapter('words','03','把你的语言，摊在这一页','常用词是聊天的熟悉感，标点则给句子添上语气。跟着这些小线索，听听熟悉的聊天声音。'),habit=cell('word.habit::main');
    if(!(valid(habit)&&habit.words&&habit.words.length)&&!valid(cell('word.punctPersona::main'))){unavailable(s,habit);paragraph(s,'再多聊一阵，这一页就能留下更清楚的语言轮廓。');return;}
    if(valid(habit)&&habit.words&&habit.words.length){var wall=E('div','personal-word-wall');habit.words.forEach(function(word,i){A(wall,E('span','word-'+i%3,word));});A(s,wall);paragraph(s,'这些是本项挑出的个人常用词。字号只用于排版，不表示词频。');}else unavailable(s,habit);
    var punct=cell('word.punctPersona::main');if(valid(punct)&&punct.vector){A(s,E('h3','personal-subtitle','标点里的语气轮廓'));chart(s,{prim:'person',rows:[punct]},{itemId:'word.punctPersona',title:'你的标点分布',view:'vector'});}else unavailable(s,punct);
    var grid=E('div','personal-highlights');fact(grid,'topic.question::main','把问题抛出来','这里按本项的问句识别规则，数一数你留下的提问。');fact(grid,'meme.repeatFollowers::main','你的话，被大家复读','同一句话被接力，也是一种群聊里的回声。');A(s,grid);
  }
  function people(){
    var s=chapter('people','04','有些话，常常接向同一个人','看看记录里，你最常和谁来回接话。');
    var partnerRefs=['rel.closest::personal'];if(!partnerRefs.some(function(ref){var r=cell(ref);return valid(r)&&member(r.partner||r.with||r.target);})){paragraph(s,'这次还没有留下可识别的搭档记录。已有的互动统计仍收在页尾，可以继续查看。','personal-state');return;}
    [['rel.closest::personal','最常来回接话','按本项的双向互动记录']].forEach(function(spec){var row=cell(spec[0]),card=E('article','personal-partner');A(card,E('h3','',spec[1]));var pid=valid(row)&&(row.partner||row.with||row.target),who=member(pid);if(who){var pair=E('div','personal-partner-faces');A(pair,env.avatar({key:viewing,name:member(viewing).name}),E('span','','↔'),env.avatar({key:pid,name:who.name}));A(card,pair,E('strong','',who.name));paragraph(card,cellText(row));paragraph(card,spec[2]+'。','personal-state');}else unavailable(card,row);A(s,card);});
  }
  function expressions(){
    var s=chapter('expressions','05','不打字的时候，你这样接话','有时一个表情就能接上整段对话。四类表情分别计数，下面的组成只比较这些记录。'),emoji=cell('emoji.top::personal');
    if(valid(emoji)&&emoji.glyph){var sticker=E('div','personal-favorite-emoji');A(sticker,E('span','',emoji.glyph),E('div',''));var caption=sticker.lastChild;A(caption,E('h3','','你常用的这一个'),E('strong','',fmt(emoji.value)+' 次'));paragraph(caption,'在可识别的 Unicode emoji 中，它最常出现。');A(s,sticker);}
    var refs=[['emoji.count::main','Unicode emoji'],['face.count::main','QQ 自带表情'],['market.count::main','商城表情'],['pack.count::main','表情包']],bins=refs.map(function(ref){var row=cell(ref[0]);return valid(row)&&numeric(row.value)?{key:ref[1],label:ref[1],value:row.value,display:cellText(row)}:null;}).filter(Boolean);
    if(bins.some(function(r){return r.value>0;}))chart(s,{prim:'dist',bins:bins},{itemId:'emote.overview',title:'你的四类表情',view:'composition'});else{paragraph(s,'这次还没有足够的表情记录来画出组成。','personal-state');return;}
    var favorites=((data.media||{}).personal||{})[viewing]||[];if(favorites.length&&cell('pack.top::personal')){A(s,E('h3','','你的常用表情包'));chart(s,{prim:'dist',rows:favorites.map(function(r){return {key:r.md5,md5:r.md5,value:r.count};})},{itemId:'pack.top'},{visibleCount:favorites.length});}
    var grid=E('div','personal-highlights');fact(grid,'pack.density::main','表情包的戏份','使用分析项给出的密度，和单纯的发送张数分开看。');A(s,grid);
  }
  function footprints(){
    var s=chapter('footprints','06','再留几枚，属于你的脚印','把名次放回具体的事情里：拿过的月冠、打破的沉默、留下过的名字。'),grid=E('div','personal-highlights');fact(grid,'cmp.monthlyChampion::personal','月度麦克风','月冠来自各自然月的统计，具体月份保留在结果中。');fact(grid,'life.revival::personal','让安静结束','这次先开口的记录，也算一种特别的存在感。');A(s,grid);
    var renamed=cell('person.rename::main');A(s,E('h3','personal-subtitle','名字变过，故事还在'));if(valid(renamed)&&renamed.names&&renamed.names.length){var names=E('div','personal-name-trail');renamed.names.forEach(function(name){A(names,E('span','',name));});A(s,names);paragraph(s,'这些名字曾出现在导出记录中，排列不代表精确的改名时间。');}else unavailable(s,renamed);
  }
  function play(){
    var s=chapter('play','07','最后，抽一张聊天字母卡','按群聊行为生成的小实验，适合当作彩蛋阅读。四个字母，记录算法眼中的这一段聊天方式。'),mbti=cell('play.mbti::main');
    if(valid(mbti)){var letters=E('div','personal-type');Array.from(mbti.type||cellText(mbti)).slice(0,4).forEach(function(letter){A(letters,E('span','',letter));});A(s,letters);A(s,window.QQ_RECAP.mbtiLegend(mbti.type));paragraph(s,'这张卡只描述当前数据和算法下的分类。'+(mbti.edge?'你的结果靠近部分分类边界，换一段数据可能会变。':'群聊内容和参与方式改变时，结果也可能改变。'));paragraph(s,'这张卡用到的四种聊天行为，在你的记录里各占多少？');if(mbti.axes){var axes=E('div','personal-axes'),labels={EI:'回复与 @ 的主动率',SN:'长文消息比例',TF:'视觉消息比例',JP:'活跃日比例'};Object.entries(mbti.axes).forEach(function(pair){if(!numeric(pair[1]))return;var line=E('div','personal-axis'),caption=E('div','');A(caption,E('span','',labels[pair[0]]||pair[0]),E('strong','',(pair[1]*100).toFixed(1)+'%'));var track=E('div','personal-axis-track'),fill=E('i');fill.style.width=Math.max(0,Math.min(100,pair[1]*100))+'%';A(track,fill);A(line,caption,track);A(axes,line);});A(s,axes);}}else unavailable(s,mbti);
  }
  function appendix(){
    var showRanks=!current||current.options.showRanks!==false;
    var section=chapter('appendix','08','想再多看一点？','重点故事到这里告一段落。其余结果按领域收在下面，供你核对数值、样本和名次。'),grouped=new Map();
    Object.values((data.reader||{}).outputs||{}).forEach(function(spec){if(!grouped.has(spec.domain))grouped.set(spec.domain,[]);grouped.get(spec.domain).push(spec);});
    grouped.forEach(function(specs,label){var d=E('details','personal-domain');A(d,E('summary','',label+' · '+specs.length+' 项'));var loaded=false;d.ontoggle=function(){if(!d.open||loaded)return;loaded=true;var grid=E('div','personal-facts');specs.forEach(function(spec){var row=spec.rows[viewing],a=E('article','personal-stat');A(a,E('h3','',spec.name),E('strong','',row?cellText(row):state({state:spec?spec.status:'not_computed'})));if(showRanks)rank(a,row);if(spec.description)paragraph(a,spec.description);if(row&&row.state==='insufficient')paragraph(a,'已有 '+(row.n||0)+' 个样本，需要 '+(row.minN||0)+' 个。');A(grid,a);});A(d,grid);};A(section,d);});
    A(section,button('回到群聊，看看大家的故事',close,'personal-return-end'));
  }
  function drawReport(){
    if(window.QQ_PERSONAL_RECAP)window.QQ_PERSONAL_RECAP.reset();window.STANDARD_CHARTS.disposeWithin(body);if(env.unobserve)body.querySelectorAll('[data-scene]').forEach(env.unobserve);U.clear(body);var who=member(viewing);
    if(!who){page.classList.add('pr-searching');browseButton.setAttribute('aria-expanded','true');picker.refresh();return;}
    (window.QQ_STAGE.personalScenes?window.QQ_STAGE.personalScenes(viewing):personalLayout.scenes||[]).forEach(function(scene){var page=env.sceneNode(scene);A(body,page);if(page.classList.contains('pr-sc'))window.QQ_PERSONAL_RECAP.observe(page);else if(env.observe)env.observe(page);else page.classList.add('is-in');});
    document.title=who.name+'的群聊故事 · '+(data.group.name||'群聊报告');
  }
  var readerRequests=new Map(),showRequest=0;
  function loadReader(pid){
    if(!data.readerUrl || Object.values((data.reader||{}).outputs||{}).some(function(o){return o.rows && o.rows[pid];}))return Promise.resolve();
    if(!readerRequests.has(pid))readerRequests.set(pid,fetch(data.readerUrl+encodeURIComponent(pid)).then(function(r){if(!r.ok)throw new Error('个人预览数据读取失败');return r.json();}).then(function(next){Object.entries(next.outputs).forEach(function(entry){var source=entry[0],spec=entry[1];if(!data.reader.outputs[source])data.reader.outputs[source]=spec;else Object.assign(data.reader.outputs[source].rows,spec.rows);});}).catch(function(error){readerRequests.delete(pid);throw error;}));
    return readerRequests.get(pid);
  }
  async function show(pid,asSelf){if(!member(pid))return;var request=++showRequest;try{await loadReader(pid);}catch(error){notice.textContent=error.message;return;}if(request!==showRequest || !page)return;viewing=pid;if(active)history.replaceState(history.state,'',location.href.split('#')[0]+'#personal/'+encodeURIComponent(pid));page.classList.remove('pr-searching');browseButton.textContent='浏览成员';browseButton.setAttribute('aria-expanded','false');if(asSelf){selected=pid;bindings.forEach(paintBinding);}drawReport();searchBox.blur();window.scrollTo({top:0,behavior:'instant'});var title=body.querySelector('h1');if(title){title.tabIndex=-1;title.focus({preventScroll:true});}}
  function enter(){if(active)return;active=true;returnY=window.scrollY;returnTitle=document.title;document.body.classList.add('personal-route');page.hidden=false;if(member(viewing))document.title=member(viewing).name+'的群聊故事 · '+(data.group.name||'群聊报告');window.scrollTo({top:0,behavior:'instant'});}
  function leave(){if(!active)return;active=false;page.hidden=true;document.body.classList.remove('personal-route');document.title=returnTitle;window.scrollTo({top:returnY,behavior:'instant'});if(restoreFocus&&restoreFocus.isConnected)restoreFocus.focus({preventScroll:true});}
  function personalHash(){return location.hash==='#personal'||location.hash.indexOf('#personal/')===0;}
  function route(){if(!personalEnabled())return;if(personalHash()){pushed=!!(history.state&&history.state.standardPersonal);var pid='';try{pid=decodeURIComponent(location.hash.slice(10));}catch(error){}if(member(pid))viewing=pid;enter();if(member(pid))show(pid,false);}else{pushed=false;leave();}}
  function open(pid){if(!personalEnabled())return;restoreFocus=document.activeElement;var target=pid||selected;if(!active){viewing=target;history.pushState({standardPersonal:true},'',location.href.split('#')[0]+(viewing?'#personal/'+encodeURIComponent(viewing):'#personal'));pushed=true;enter();if(viewing)show(viewing,false);else drawReport();}else if(pid){history.replaceState(history.state,'',location.href.split('#')[0]+'#personal/'+encodeURIComponent(pid));show(pid,false);}if(!viewing)searchBox.focus();}
  function close(){if(pushed&&personalHash()){pushed=false;history.back();}else{history.replaceState(null,'',location.href.split('#')[0]);leave();}}
  function init(snapshot,tools){
    destroy();data=snapshot;env=tools;personalLayout=tools.layout||data.personalLayout||{scenes:[]};if(window.QQ_PERSONAL_RECAP)window.QQ_PERSONAL_RECAP.init(data,tools);selected='';viewing='';bindings=[];readerRequests=new Map();showRequest++;page=E('main','personal-page personal-recap-page');page.hidden=true;page.setAttribute('aria-label','个人群聊报告');if(!personalEnabled())return;
    var top=E('header','personal-toolbar');browseButton=button('浏览成员',function(){browse();});browseButton.setAttribute('aria-expanded','false');A(top,button('← 返回群聊 Recap',close),E('strong','','PERSONAL RECAP'),browseButton);A(page,top);
    picker=memberPicker(false,function(pid){return show(pid,false);});searchBox=picker.input;notice=picker.status;matches=picker.matches;body=E('div','personal-reading');A(page,picker.node,body);document.body.appendChild(page);drawReport();
    var entry=button('看自己的 Recap ↗',openSelf,'personal-entry');document.body.appendChild(entry);window.addEventListener('popstate',route);window.addEventListener('hashchange',route);if(personalHash())route();
  }
  function destroy(){if(findDialog){findDialog.close();findDialog.remove();findDialog=null;}if(window.QQ_PERSONAL_RECAP)window.QQ_PERSONAL_RECAP.reset();window.removeEventListener('popstate',route);window.removeEventListener('hashchange',route);if(page){if(body&&window.STANDARD_CHARTS)window.STANDARD_CHARTS.disposeWithin(body);page.remove();page=null;}document.body.classList.remove('personal-route');active=false;pushed=false;var entry=document.querySelector('.personal-entry');if(entry)entry.remove();bindings=[];}
  function render(instance,pid){
    if(pid)viewing=pid;if(env.manifest.modules[instance.module].renderer.indexOf('personal-recap.')===0)return window.QQ_PERSONAL_RECAP.render(instance,viewing);var previous=current;current=instance;mount=E('div');
    var kind=env.manifest.modules[instance.module].renderer.split('.')[1];
    var renderers={cover:function(){cover(member(viewing));},rhythm:rhythm,voice:voice,words:words,people:people,expressions:expressions,footprints:footprints,play:play,appendix:appendix};
    try{
      if(kind==='fact'){
        var cfg=window.STANDARD_ADAPTATIONS[instance.source]||{},s=chapter('fact','','',''),row=cell(instance.source);
        fact(s,instance.source,instance.options.title,'');
        if(instance.source==='pack.top::personal'){var favorites=((data.media||{}).personal||{})[viewing]||[];chart(s,{prim:'dist',rows:favorites.map(function(r){return {key:r.md5,md5:r.md5,value:r.count};})},{itemId:'pack.top'},{visibleCount:favorites.length});}else if(valid(row))chart(s,{prim:'person',rows:[row]},Object.assign({},cfg,{itemId:instance.source.split('::')[0],personal:true}));
      }else if(renderers[kind])renderers[kind]();
      var node=mount.firstElementChild||E('article','module personal-chapter');
      var h=node.querySelector('h2');if(h)h.textContent=instance.options.title||h.textContent;
      var intro=node.querySelector(':scope > .personal-copy');if(intro)intro.textContent=instance.options.intro||'';
      if(env.copy)env.copy(node,instance,viewing);
      node.classList.remove('module');var outer=E('article','module personal-story'),content=E('div','module-body');A(content,node);A(outer,content);outer.dataset.mod=instance.module;return outer;
    }finally{mount=null;current=previous;}
  }
  async function selectSelf(pid){if(!personalEnabled())return;if(!member(pid))return;await loadReader(pid);selected=pid;bindings.forEach(paintBinding);if(active)drawReport();}
  window.STANDARD_PERSONAL={init:init,attach:attach,open:open,destroy:destroy,render:render,selectSelf:selectSelf,selected:function(){return selected;},viewing:function(){return viewing;},close:close,openSelf:openSelf,findSelf:findSelf,browse:function(){if(!personalEnabled())return;if(!active)open(viewing);requestAnimationFrame(function(){browse(true);});}};
})();
