/* A separate offline reading route, with curated chapters over published personal facts. */
(function () {
  'use strict';
  var U=window.QQ_UTIL,E=U.el,A=U.add,data,env,selected='',viewing='',page,body,searchBox,notice;
  var bindings=[],restoreFocus,returnY=0,returnTitle='',active=false,pushed=false,picker,browseButton,searchY=0,findDialog=null;
  function personalEnabled(){return !((data.privacy||{}).hide||[]).includes('personal_entry');}
  function numeric(v){return typeof v==='number'&&isFinite(v);}
  function fmt(v){return numeric(v)?v.toLocaleString('zh-CN',{maximumFractionDigits:1}):String(v||'');}
  function state(row){return {insufficient:'样本还不够',not_applicable:'这一项暂不适用',not_computed:'这一项尚未计算',no_result:'这次没有留下记录',failed:'这一项未能算出结果',disabled:'这一项未启用'}[row.state]||row.display||'暂无结果';}
  function projection(source){var outputs=(data.reader||{}).outputs||{};return outputs[source]||null;}
  function valid(row){return !!row&&!row.state;}
  function cellText(row){return row.state?state(row):row.display||(row.value===undefined?'暂无结果':fmt(row.value));}
  function member(pid){return data.roster.find(function(m){return m.pid===pid;});}
  function button(label,action,cls){var b=E('button',cls||'',label);b.type='button';b.onclick=action;return b;}
  function memberPicker(self,onPick){
    var root=E('section','personal-finder'),heading=E('div','personal-finder-heading'),form=E('form','personal-search'),input=E('input'),list=E('div','personal-matches'),status=E('p','personal-search-note'),more=button('再显示一些',function(){limit+=12;paint();},'personal-finder-more'),limit=12,busy=false;
    A(heading,E('p','personal-finder-eyebrow',self?'FIND YOURSELF':'MEMBERS / PERSONAL RECAP'),E('h1','',self?'找到你，\n数据就对上了。':'看看谁的\n群聊 Recap？'),E('p','personal-finder-intro',self?'选中自己后，每一屏都会带上你的数据。':'点一位成员，打开 TA 的个人回顾。'));
    var canSearchQQ=data.addressing==='uin'&&(!data.provider||data.provider==='napcat')&&!((data.privacy||{}).hide||[]).includes('uin');
    input.type='search';input.autocomplete='off';input.spellcheck=false;input.placeholder=canSearchQQ?'搜名字 / QQ 号':'搜报告里的名字';input.setAttribute('aria-label',input.placeholder);
    var submit=E('button','','查找'),icon=E('span','personal-search-icon','⌕');icon.setAttribute('aria-hidden','true');submit.type='submit';A(form,icon,input,submit);status.setAttribute('role','status');status.setAttribute('aria-live','polite');list.setAttribute('aria-label',self?'选择自己':'选择要查看的成员');
    function found(){var q=input.value.trim().toLocaleLowerCase();return data.roster.filter(function(m){return !q||m.name.toLocaleLowerCase().includes(q)||canSearchQQ&&/^\d+$/.test(q)&&String(m.address||m.pid||'').includes(q);});}
    async function pick(m,b){if(busy)return;busy=true;root.setAttribute('aria-busy','true');b.disabled=true;status.textContent='正在读取 '+m.name+' 的数据…';try{await onPick(m.pid); }catch(error){status.textContent=error.message||'暂时没能读取，请再试一次。';}finally{busy=false;root.removeAttribute('aria-busy');b.disabled=false;}}
    function paint(){U.clear(list);var all=found(),q=input.value.trim();status.textContent=q?'找到 '+all.length+' 位成员':'共 '+data.roster.length+' 位成员 · 可以直接点选，也可以搜索';all.slice(0,limit).forEach(function(m){var row=button('',function(){pick(m,row);},'personal-member rc-member-choice'),face=E('span','personal-member-face'),url=window.QQ_STAGE.avatarUrl(m.pid);row.dataset.memberPicker='option';row.dataset.pid=m.pid;face.textContent=(m.name||'群').slice(0,1);if(url){var img=E('img');img.src=url;img.alt='';img.loading='lazy';img.referrerPolicy='no-referrer';img.onerror=function(){img.remove();};A(face,img);}var label=E('span','personal-member-label');A(label,E('span','personal-member-name',m.name));if(m.pid===selected)A(label,E('small','','已标记为我'));else if(!self&&m.pid===viewing)A(label,E('small','','当前查看'));A(row,face,label,E('span','personal-member-action',self?(m.pid===selected?'已选中':'这是我'):U.iconText('查看','up-right')));row.setAttribute('aria-label',m.name+'，'+(self?'标记为我':'查看 Recap'));A(list,row);});more.hidden=all.length<=limit;more.textContent='再显示 '+Math.min(12,Math.max(0,all.length-limit))+' 位';if(!all.length){var empty=E('div','personal-finder-empty');A(empty,E('strong','','没有找到这个名字'),E('p','','试试名字中的几个字，或检查输入。'));A(list,empty);}}
    input.oninput=function(){limit=12;paint();};form.onsubmit=function(e){e.preventDefault();if(busy)return;var all=found(),q=input.value.trim().toLocaleLowerCase(),exact=all.filter(function(m){return m.name.toLocaleLowerCase()===q||data.addressing==='uin'&&(m.address===q||m.pid===q);});if(q&&(exact.length===1||all.length===1)){var m=exact.length===1?exact[0]:all[0],index=all.indexOf(m);if(index>=limit){limit=index+1;paint();}pick(m,list.children[index]);}else{paint();var first=list.querySelector('button');if(first&&q)first.focus();}};
    A(root,heading,form,status,list,more);paint();return {node:root,input:input,status:status,refresh:paint,reset:function(){input.value='';limit=12;paint();}};
  }
  function browse(force){var open=force===undefined?!page.classList.contains('pr-searching'):force;if(!viewing)open=true;if(open){if(!page.classList.contains('pr-searching'))searchY=scrollY;picker.reset();page.classList.add('pr-searching');browseButton.textContent=viewing?'继续阅读':'浏览成员';browseButton.setAttribute('aria-expanded','true');window.scrollTo({top:0,behavior:'instant'});browseButton.focus({preventScroll:true});}else{page.classList.remove('pr-searching');browseButton.textContent='浏览成员';browseButton.setAttribute('aria-expanded','false');window.scrollTo({top:searchY,behavior:'instant'});browseButton.focus({preventScroll:true});}}
  function findSelf(afterSelect){if(!personalEnabled())return;if(findDialog&&findDialog.open)return;var d=E('dialog','personal-find-dialog'),close=button('关闭',function(){d.close();},'personal-finder-close'),p=memberPicker(true,async function(pid){await selectSelf(pid);d.close();if(typeof afterSelect==='function')requestAnimationFrame(function(){afterSelect(pid);});});d.setAttribute('aria-label','找到自己');A(d,close,p.node);document.body.appendChild(d);findDialog=d;d.addEventListener('close',function(){d.remove();if(findDialog===d)findDialog=null;});d.addEventListener('click',function(e){if(e.target===d)d.close();});d.showModal();}
  function openMembers(event){
    if(!personalEnabled()||!data.personalLayout?.scenes.length||findDialog?.open)return;
    var opener=event.currentTarget;
    var title=active?'换位群友':'浏览群友 Recap';
    var d=E('dialog','personal-find-dialog');
    d.dataset.memberPicker='dialog';
    d.setAttribute('aria-label',title);
    var p=memberPicker(false,async function(pid){
      await loadReader(pid);
      if(!d.open)return;
      d.close();
      opener.focus({preventScroll:true});
      open(pid);
    });
    p.input.dataset.memberPicker='search';
    p.status.dataset.memberPicker='status';
    p.input.addEventListener('keydown',function(event){
      if(event.key==='Escape'&&!event.isComposing){
        event.preventDefault();
        d.close();
      }
    });
    var closeButton=button('关闭',function(){d.close();},'personal-finder-close');
    closeButton.autofocus=true;
    A(d,closeButton,p.node);
    document.body.appendChild(d);
    findDialog=d;
    opener?.setAttribute('aria-expanded','true');
    d.addEventListener('close',function(){
      d.remove();
      if(findDialog===d)findDialog=null;
      opener?.setAttribute('aria-expanded','false');
      if(opener.isConnected&&opener.getClientRects().length)opener.focus({preventScroll:true});
    },{once:true});
    d.showModal();
  }
  function memberEntry(){
    if(!personalEnabled()||!data.personalLayout?.scenes.length||!data.roster.length)return null;
    var entry=button('浏览群友',openMembers,'rc-self-open');
    entry.dataset.memberPicker='open';
    entry.setAttribute('aria-haspopup','dialog');
    entry.setAttribute('aria-expanded','false');
    return entry;
  }
  function openSelf(){if(!personalEnabled())return;if(member(selected))open(selected);else findSelf(function(pid){open(pid);});}
  function paragraph(parent,text,cls){A(parent,E('p',cls||'personal-copy',text));}
  function chart(parent,payload,cfg,options){return window.STANDARD_CHARTS.render(payload,parent,cfg,Object.assign({showDetails:false},options||{}),{sticker:function(key){return ((data.media||{}).images||{})[key]||'';},avatar:env.avatar,avatarUrl:function(pid){return window.QQ_STAGE.avatarUrl(pid);},name:function(pid){return (member(pid)||{}).name||pid;},detail:function(){}});}
  function paintBinding(binding){
    U.clear(binding.node);var spec=projection(binding.source),row=spec&&spec.rows[selected],who=member(selected);
    if(!who){A(binding.node,button(U.iconText(binding.options.prompt || '这一项，你的表现是？','right'),binding.options.find || openSelf,'your-result-enter'));return;}
    A(binding.node,env.avatar({key:who.pid,name:who.name}),E('span','your-result-name',binding.options.showName ? (binding.options.label || '你的这一项')+' · '+who.name : binding.options.label || '你的这一项'));
    var text=E('div','your-result-value');A(text,E('strong','',row?cellText(row):state({state:spec?spec.status:'not_computed'})));if(valid(row)&&row.rank!=null)A(text,E('span','','全群第 '+row.rank+' 名 / '+row.of+' 人'));A(binding.node,text);
  }
  function attach(parent,source,options){if(!personalEnabled())return;if(!projection(source))return;var node=E('aside','your-result');bindings.push({node:node,source:source,options:options || {}});A(parent,node);paintBinding(bindings[bindings.length-1]);}
  function drawReport(){
    if(window.QQ_PERSONAL_RECAP)window.QQ_PERSONAL_RECAP.reset();window.STANDARD_CHARTS.disposeWithin(body);if(env.unobserve)body.querySelectorAll('[data-scene]').forEach(env.unobserve);U.clear(body);var who=member(viewing);
    if(!who){delete body.dataset.readerMember;page.classList.add('pr-searching');browseButton.setAttribute('aria-expanded','true');picker.refresh();return;}
    body.dataset.readerMember=viewing;
    window.QQ_STAGE.personalScenes(viewing).forEach(function(scene,index,scenes){var page=env.sceneNode(scene,index===scenes.length-1);A(body,page);if(page.classList.contains('pr-sc'))window.QQ_PERSONAL_RECAP.observe(page);else if(env.observe)env.observe(page);else page.classList.add('is-in');});
    document.title=who.name+'的群聊故事 · '+(data.group.name||'群聊报告');
  }
  var readerRequests=new Map(),showRequest=0;
  function loadReader(pid){
    if(!data.readerUrl || Object.values((data.reader||{}).outputs||{}).some(function(o){return o.rows && o.rows[pid];}))return Promise.resolve();
    if(!readerRequests.has(pid))readerRequests.set(pid,fetch(data.readerUrl+encodeURIComponent(pid)).then(function(r){if(!r.ok)throw new Error('个人预览数据读取失败');return r.json();}).then(function(next){Object.entries(next.outputs).forEach(function(entry){var source=entry[0],spec=entry[1];if(!data.reader.outputs[source])data.reader.outputs[source]=spec;else Object.assign(data.reader.outputs[source].rows,spec.rows);});}).catch(function(error){readerRequests.delete(pid);throw error;}));
    return readerRequests.get(pid);
  }
  async function show(pid){if(!member(pid))return;var request=++showRequest;try{await loadReader(pid);}catch(error){if(request===showRequest&&active)notice.textContent=error.message;return;}if(request!==showRequest||!active)return;viewing=pid;history.replaceState(history.state,'',location.href.split('#')[0]+'#personal/'+encodeURIComponent(pid));page.classList.remove('pr-searching');browseButton.textContent='浏览成员';browseButton.setAttribute('aria-expanded','false');drawReport();searchBox.blur();window.scrollTo({top:0,behavior:'instant'});var title=body.querySelector('h1');if(title){title.tabIndex=-1;title.focus({preventScroll:true});}}
  var returnScene=null;
  function enter(){
    if(active)return;
    active=true;
    var current=window.QQ_STAGE.deck.querySelector('.is-active');
    returnScene=current?{page:current,top:current.getBoundingClientRect().top}:null;
    returnY=window.scrollY;
    returnTitle=document.title;
    document.body.classList.add('personal-route');
    page.hidden=false;
    window.scrollTo({top:0,behavior:'instant'});
  }
  function leave(){
    if(!active)return;
    active=false;
    var request=++showRequest,scene=returnScene,y=returnY;
    page.hidden=true;
    document.body.classList.remove('personal-route');
    document.title=returnTitle;
    // History navigation may restore the old pixel offset after popstate.
    requestAnimationFrame(function(){
      if(active||request!==showRequest)return;
      var top=scene&&scene.page.isConnected?window.scrollY+scene.page.getBoundingClientRect().top-scene.top:y;
      window.scrollTo({top:top,behavior:'instant'});
      if(restoreFocus&&restoreFocus.isConnected)restoreFocus.focus({preventScroll:true});
    });
  }
  function personalHash(){return location.hash.startsWith('#personal/');}
  function route(){
    if(!personalEnabled())return;
    var pid='';
    if(personalHash())try{pid=decodeURIComponent(location.hash.slice(10));}catch(error){}
    if(!member(pid)){pushed=false;leave();return;}
    pushed=!!(history.state&&history.state.standardPersonal);enter();show(pid);
  }
  function open(pid){
    if(!personalEnabled()||!member(pid))return;
    if(!active){restoreFocus=document.activeElement;history.pushState({standardPersonal:true},'',location.href.split('#')[0]+'#personal/'+encodeURIComponent(pid));pushed=true;enter();}
    show(pid);
  }
  function close(){if(pushed&&personalHash()){pushed=false;history.back();}else{history.replaceState(null,'',location.href.split('#')[0]);leave();}}
  function init(snapshot,tools){
    destroy();data=snapshot;env=tools;if(window.QQ_PERSONAL_RECAP)window.QQ_PERSONAL_RECAP.init(data,tools);selected='';viewing='';bindings=[];readerRequests=new Map();showRequest++;page=E('main','personal-page personal-recap-page');page.hidden=true;page.setAttribute('aria-label','个人群聊报告');if(!personalEnabled())return;
    var top=E('header','personal-toolbar');browseButton=button('浏览成员',function(event){if(viewing)openMembers(event);else browse();});browseButton.dataset.memberPicker='open';browseButton.setAttribute('aria-expanded','false');var back=button(U.iconText('返回群聊 Recap','left',true),close);back.dataset.memberPicker='return';A(top,back,E('strong','','PERSONAL RECAP'),browseButton);A(page,top);
    picker=memberPicker(false,function(pid){return show(pid);});searchBox=picker.input;notice=picker.status;body=E('div','personal-reading');A(page,picker.node,body);document.body.appendChild(page);drawReport();
    var entry=button(U.iconText('看自己的 Recap','up-right'),openSelf,'personal-entry');document.body.appendChild(entry);window.addEventListener('popstate',route);window.addEventListener('hashchange',route);if(personalHash())route();
  }
  function destroy(){if(findDialog){findDialog.close();findDialog.remove();findDialog=null;}if(window.QQ_PERSONAL_RECAP)window.QQ_PERSONAL_RECAP.reset();window.removeEventListener('popstate',route);window.removeEventListener('hashchange',route);if(page){if(body&&window.STANDARD_CHARTS)window.STANDARD_CHARTS.disposeWithin(body);page.remove();page=null;}document.body.classList.remove('personal-route');active=false;pushed=false;var entry=document.querySelector('.personal-entry');if(entry)entry.remove();bindings=[];}
  function render(instance,pid){
    if(pid)viewing=pid;
    var renderer=env.manifest.modules[instance.module].renderer;
    if(renderer.startsWith('personal-recap.'))return window.QQ_PERSONAL_RECAP.render(instance,viewing);
    if(renderer!=='personal.fact')throw new Error('未知个人模块渲染器：'+renderer);
    var spec=projection(instance.source),row=spec&&(spec.rows[viewing]||{state:spec.status==='ok'?'no_result':spec.status});
    var outer=E('article','module personal-story'),content=E('div','module-body'),section=E('article','personal-chapter'),stat=E('article','personal-stat');
    A(section,E('h2','',instance.options.title||''));
    if(instance.options.intro)paragraph(section,instance.options.intro);
    A(stat,E('h3','',instance.options.title||''));
    if(valid(row)){
      A(stat,E('strong','',cellText(row)));
      if(instance.options.showRanks!==false&&row.rank!=null)A(stat,E('p','personal-rank','全群第 '+row.rank+' 名 / '+row.of+' 人'));
    }else paragraph(stat,row?state(row):'这一项尚未计算','personal-state');
    A(section,stat);
    if(instance.source==='pack.top::personal'){
      var favorites=((data.media||{}).personal||{})[viewing]||[];
      chart(section,{prim:'dist',rows:favorites.map(function(r){return {key:r.md5,md5:r.md5,value:r.count};})},{itemId:'pack.top'},{visibleCount:favorites.length});
    }else if(valid(row)){
      var config=window.STANDARD_ADAPTATIONS[instance.source]||{};
      chart(section,{prim:'person',rows:[row]},Object.assign({},config,{itemId:instance.source.split('::')[0],personal:true}));
    }
    if(env.copy)env.copy(section,instance,viewing);
    A(content,section);A(outer,content);outer.dataset.mod=instance.module;return outer;
  }
  async function selectSelf(pid){if(!personalEnabled())return;if(!member(pid))return;await loadReader(pid);selected=pid;bindings.forEach(paintBinding);if(active)drawReport();}
  window.STANDARD_PERSONAL={init:init,attach:attach,open:open,destroy:destroy,render:render,selectSelf:selectSelf,selected:function(){return selected;},viewing:function(){return viewing;},close:close,openSelf:openSelf,memberEntry:memberEntry,findSelf:findSelf};
})();
