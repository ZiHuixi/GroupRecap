/* Offline member reader. All formatted cells and population ranks come from view.reader. */
(function(){
  'use strict';
  var U=window.QQ_UTIL,E=U.el,A=U.add,data,env,selected='',viewing='',dialog,bindings=[],restoreFocus;
  function state(row){return {insufficient:'样本不足',not_applicable:'不适用',not_computed:'尚未计算',no_result:'本项没有记录',failed:'计算失败',disabled:'未启用'}[row.state] || row.display || '暂无结果';}
  function projection(source){var outputs=(data.reader || {}).outputs || {};return outputs[source] || outputs[source.split('::')[0]+'::personal'] || null;}
  function cellText(row){return row.state?state(row):row.display || (row.value===undefined?'暂无结果':String(row.value));}
  function member(pid){return data.roster.find(function(m){return m.pid===pid;});}
  function show(pid,asSelf){if(!member(pid))return;viewing=pid;if(asSelf){selected=pid;bindings.forEach(paintBinding);}drawReport();}
  function close(){if(dialog.open)dialog.close();if(restoreFocus&&restoreFocus.isConnected)restoreFocus.focus();}
  function open(pid){restoreFocus=document.activeElement;if(pid)show(pid,false);else{viewing=selected;drawReport();}if(!dialog.open)dialog.showModal();dialog.querySelector('input').focus();}
  function paintBinding(binding){
    U.clear(binding.node);var spec=projection(binding.source),row=spec&&spec.rows[selected],who=member(selected);
    if(!who){var enter=E('button','your-result-enter','这一项，你的表现是？ →');enter.type='button';enter.onclick=function(){open();};A(binding.node,enter);return;}
    A(binding.node,env.avatar({key:who.pid,name:who.name}),E('span','your-result-name','你的这一项'));
    var text=E('div','your-result-value');A(text,E('strong','',row?cellText(row):spec&&spec.status!=='ok'?state({state:spec.status}):'本项没有个人结果'));
    if(row&&row.rank!=null&&!row.state)A(text,E('span','','全群第 '+row.rank+' 名 / '+row.of+' 人'));
    A(binding.node,text);
  }
  function attach(parent,source){if(!projection(source))return;var node=E('aside','your-result');bindings.push({node:node,source:source});A(parent,node);paintBinding(bindings[bindings.length-1]);}
  function card(spec){var row=spec.rows[viewing],article=E('article','personal-fact');A(article,E('h3','',spec.name),E('strong','',row?cellText(row):spec.status==='ok'?'本项没有记录':state({state:spec.status})));if(row&&row.rank!=null&&!row.state)A(article,E('p','','全群第 '+row.rank+' 名 / '+row.of+' 人'));if(row&&row.state==='insufficient')A(article,E('p','','已有 '+(row.n||0)+' 个样本，需要 '+(row.minN||0)+' 个'));return article;}
  function drawReport(){
    var body=dialog.querySelector('.personal-results');U.clear(body);var who=member(viewing);if(!who){A(body,E('p','personal-intro','找找你的名字，让这份群聊回顾也讲讲你。'));return;}
    var head=E('header','personal-hero');A(head,env.avatar({key:who.pid,name:who.name}),E('p','',viewing===selected?'这份回顾里，也有你':'看看 TA 留下的群聊足迹'),E('h2','',who.name),E('strong','',(who.messages || 0).toLocaleString('zh-CN')+' 条发言'));if(viewing!==selected){var mine=E('button','personal-set-self','这是我，标记我的数据');mine.type='button';mine.onclick=function(){show(viewing,true);};A(head,mine);}A(body,head);
    var outputs=(data.reader || {}).outputs || {},grouped=new Map(),featured=E('div','personal-featured'),preferred=['msg.count::main','msg.chars::main','msg.avgChars::main','time.night::main'];
    preferred.forEach(function(ref){if(outputs[ref])A(featured,card(outputs[ref]));});A(body,featured);
    Object.values(outputs).forEach(function(spec){if(!grouped.has(spec.domain))grouped.set(spec.domain,[]);grouped.get(spec.domain).push(spec);});
    grouped.forEach(function(specs,label){var section=E('details','personal-domain'),summary=E('summary','',label+' · '+specs.length+' 项');A(section,summary);var loaded=false;section.ontoggle=function(){if(!section.open||loaded)return;loaded=true;var grid=E('div','personal-facts');specs.forEach(function(spec){A(grid,card(spec));});A(section,grid);};A(body,section);});
  }
  function init(snapshot,tools){
    destroy();data=snapshot;env=tools;selected='';viewing='';bindings=[];dialog=E('dialog','personal-dialog');dialog.setAttribute('aria-label','我的群聊报告');
    var top=E('div','personal-toolbar'),title=E('strong','','找到报告里的你'),exit=E('button','','返回群聊报告');exit.type='button';exit.onclick=close;A(top,title,exit);A(dialog,top);
    var form=E('form','personal-search'),input=E('input');input.type='search';input.autocomplete='off';input.placeholder=data.addressing==='uin'?'输入 QQ 号或名字':'输入报告中的成员名字';input.setAttribute('aria-label',input.placeholder);var submit=E('button','','找找我');submit.type='submit';A(form,input,submit);A(dialog,form);
    var matches=E('div','personal-matches'),notice=E('p','personal-search-note'),results=E('div','personal-results');notice.setAttribute('role','status');A(dialog,matches,notice,results);
    function search(){U.clear(matches);notice.textContent='';var query=input.value.trim();if(!query)return;var exact=data.roster.filter(function(m){return m.name===query || data.addressing==='uin'&&(m.address===query||m.pid===query);});if(exact.length===1){show(exact[0].pid,true);return;}var found=exact.length?exact:data.roster.filter(function(m){return m.name.toLocaleLowerCase().includes(query.toLocaleLowerCase());});if(!found.length)notice.textContent='没有找到这个成员，请检查号码或名字。';else found.slice(0,20).forEach(function(m){var b=E('button','',m.name);b.type='button';b.onclick=function(){show(m.pid,true);U.clear(matches);notice.textContent='已找到 '+m.name;};A(matches,b);});if(found.length>20)notice.textContent='结果较多，请输入更完整的名字。';}
    form.onsubmit=function(event){event.preventDefault();search();};input.oninput=function(){if(input.value.trim().length>1)search();};
    dialog.addEventListener('click',function(e){if(e.target===dialog){var r=dialog.getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)close();}});dialog.addEventListener('cancel',function(){if(restoreFocus&&restoreFocus.isConnected)restoreFocus.focus();});document.body.appendChild(dialog);drawReport();
    var entry=E('button','personal-entry','我的群聊报告');entry.type='button';entry.onclick=function(){open();};document.body.appendChild(entry);
  }
  function destroy(){if(dialog){dialog.remove();dialog=null;}var entry=document.querySelector('.personal-entry');if(entry)entry.remove();bindings=[];}
  window.STANDARD_PERSONAL={init:init,attach:attach,open:open,destroy:destroy};
})();
