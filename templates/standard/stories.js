/* Group stories built only from declared payloads; no raw analysis access. */
(function(){
  'use strict';
  var U=window.QQ_UTIL,E=U.el,A=U.add;
  function fmt(v){return typeof v==='number'?v.toLocaleString('zh-CN',{maximumFractionDigits:2}):String(v||'');}
  function stamp(v){return v?new Intl.DateTimeFormat('zh-CN',{timeZone:'Asia/Shanghai',year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hour12:false}).format(v):'';}
  function button(label,fn){var b=E('button','chart-button',label);b.type='button';b.onclick=fn;return b;}
  function excerpt(parent,text,truncated){if(!text)return;var d=E('details','story-excerpt');A(d,E('summary','','展开原文'+(truncated?'摘录（长度已截断）':'')),E('blockquote','',text));A(parent,d);}
  function faces(parent,ids,env){ids.slice(0,6).forEach(function(pid){var person=E('div','story-person');A(person,env.avatar({key:pid,name:env.name(pid)}),E('span','',env.name(pid)));A(parent,person);});}
  function categories(p,parent,cfg,env){
    if(p.typeGroups&&p.typeGroups.length){var total=p.typeGroups.reduce(function(n,g){return n+g.people;},0);p.typeGroups.forEach(function(g){var card=E('article','category-story'),track=E('div','portrait-track'),fill=E('i');fill.style.width=g.people/total*100+'%';A(track,fill);A(card,E('div','story-kicker',g.label),E('strong','category-count',g.people+' 人'),E('span','muted',fmt(g.people/total*100)+'% 的有效样本'),track);var people=E('div','story-people');faces(people,g.examples,env);A(card,people);A(parent,card);});A(parent,E('p','interaction-hint','全体有效样本 '+total+' 人；分类份额不受榜单显示条数影响。未达门槛的成员不参加分型。'));return true;}
    var valid=(p.rows||[]).filter(function(r){return !r.state&&(r.label||r.type);});if(!valid.length)return false;
    var groups=new Map();valid.forEach(function(r){var label=r.type||r.label;if(!groups.has(label))groups.set(label,[]);groups.get(label).push(r);});
    var wall=E('div','category-stories');groups.forEach(function(members,label){var card=E('article','category-story'),share=members.length/valid.length;
      A(card,E('div','story-kicker',label),E('strong','category-count',members.length+' 人'),E('span','muted',(share*100).toFixed(1)+'% 的有效样本'));
      var track=E('div','portrait-track'),fill=E('i');fill.style.width=share*100+'%';A(track,fill);A(card,track);
      var representatives=members.slice().sort(function(a,b){return cfg.itemId==='time.rhythm'?(b.score||0)-(a.score||0):cfg.itemId==='time.weekend'?Math.abs(b.value||0)-Math.abs(a.value||0):0;});
      var people=E('div','story-people');faces(people,representatives.slice(0,3).map(function(r){return r.key;}),env);A(card,people);A(wall,card);
    });A(parent,wall,E('p','interaction-hint','有效样本 '+valid.length+' 人；未达样本门槛的成员不参加分型。'+(cfg.itemId==='time.rhythm'?'例子按与该原型的相似度选择。':cfg.itemId==='word.punctPersona'?'例子只供认识成员，不是该类型的名次。':'周末份额未按天数校正，不代表每天聊天强度。')));return true;
  }
  function pairRanks(p,parent,cfg,opt,env){
    var list=p.pairs||[];if(!list.length)return false;var limit=Math.min(30,Number(opt.visibleCount)||6),wall=E('div','pair-rank-stories');
    list.slice(0,limit).forEach(function(r,i){var card=E('article','pair-rank-story'),a=r.a||r.from,b=r.b||r.to,head=E('div','pair-rank-head');
      A(head,E('span','story-kicker','#'+(r.rank||i+1)),E('strong','',r.display||fmt(r.value)));A(card,head);
      var names=E('div','story-pair');faces(names,[a],env);if(b){A(names,E('span','pair-direction',['social.arrow','rel.oneArrow','pack.spread'].includes(cfg.itemId)?'→':'↔'));faces(names,[b],env);}A(card,names);
      if(r.back!==undefined)A(card,E('p','muted','主方向 '+fmt(r.forward===undefined?r.value:r.forward)+' 次 · 反向 '+fmt(r.back)+' 次'));
      if(r.share!==undefined)A(card,E('p','muted','主方向占双向合计 '+fmt(r.share*100)+'%'));
      if(cfg.itemId==='person.twin')A(card,E('p','muted','比较发言量、句长、图文、表情、时段、回复、@、链接和活跃天数，校正量纲后寻找差异最小的搭档；距离不表示真实关系。'));
      env.detail(card,r,(cfg.fields||[]).filter(function(k){return !['a','b','from','to','back'].includes(k);}));A(wall,card);
    });A(parent,wall,E('p','interaction-hint','前 '+Math.min(limit,list.length)+' 组 · 点头像查看个人报告；名次沿用分析口径。'));return true;
  }
  function records(p,parent,cfg,opt,env){
    if(!p.records||!p.records.length)return false;var list=p.records,wall=E('div','record-stories');
    list.slice(0,Math.min(20,Number(opt.visibleCount)||6)).forEach(function(r,i){var card=E('article','record-story');
      A(card,E('span','story-kicker','#'+(i+1)),E('strong','record-number',fmt(r.value)+(cfg.itemId==='msg.longPost'?'字':p.unit||'')),E('p','moment-time',stamp(r.ts)+(r.end_ts?' — '+stamp(r.end_ts):'')));
      var people=E('div','story-people');faces(people,r.members||(r.pid?[r.pid]:[]),env);A(card,people);if(r.sourcePid)A(card,E('p','muted',env.name(r.sourcePid)+(cfg.itemId==='hist.necro'?' 的旧消息 → ':' 收尾 → ')+env.name(r.pid)+(cfg.itemId==='hist.necro'?' 引用回复':' 再开口')));
      if(r.people!==undefined)A(card,E('p','muted',r.people+' 人参与'));excerpt(card,r.text,r.truncated);A(wall,card);
    });A(parent,wall);return true;
  }
  function scalarContext(p,parent,cfg,env){
    if(cfg.itemId==='time.lunch'&&typeof p.lunch==='number'){A(parent,E('p','story-lead',p.value<.95?'大家的午间暂停键':p.value>1.05?'午间，反而更热闹':'午间也照常聊'),E('strong','record-number',fmt(p.value)+' 倍'));[['午间 12–13 点',p.lunch],['前后 10/11/14/15 点',p.around]].forEach(function(r){var line=E('div','lunch-comparison'),track=E('div','portrait-track'),fill=E('i');fill.style.width=r[1]/Math.max(p.lunch,p.around,1)*100+'%';A(track,fill);A(line,E('strong','',r[0]),E('span','muted',fmt(r[1])+' 条 / 小时'),track);A(parent,line);});A(parent,E('p','muted','按各时段小时数折算后对比；这是聊天记录里的差异，不表示所有人都在午休。'));return true;}
    if(cfg.itemId==='social.triad'&&p.examples){A(parent,E('p','story-lead','三个人，都曾搭上话'),E('strong','record-number',fmt(p.triangles)+' 个闭环'),E('p','muted','@ 与引用回复合成无向边，两两有记录就组成一个闭环；下方仅为按成员标识稳定选出的实例，不是亲密度排名。'));p.examples.forEach(function(ids){var card=E('div','category-story'),people=E('div','story-people');faces(people,ids,env);A(card,people);A(parent,card);});return true;}
    return false;
  }
  function examples(p,parent,cfg,opt,env){
    if(cfg.itemId==='cross.lengthCrowd'&&p.left&&p.right){var sides=[p.left,p.right],max=Math.max(p.left.value||0,p.right.value||0,1);sides.forEach(function(r){var card=E('article','category-story'),track=E('div','portrait-track'),fill=E('i');fill.style.width=(r.value||0)/max*100+'%';A(track,fill);A(card,E('h3','',r.label),E('strong','category-count',r.state?'样本不足':fmt(r.value)+' 字 / 条'),track,E('p','muted',fmt(r.people)+' 人 · '+fmt(r.messages)+' 条消息 · 人均 '+fmt(r.average)+' 条'));var people=E('div','story-people');faces(people,r.members||[],env);A(card,people);A(parent,card);});A(parent,E('p','interaction-hint','按发言量分组后，比较组内总字数÷总消息数；头像只举例，不代表每人的句长都等于组均值。'+(p.note||'')));return true;}
    if(cfg.itemId==='social.isolated'&&p.minimumPeople!==undefined){var min=p.minimumDegree;A(parent,E('p','story-lead',min===0?'在记录里，这些成员还没有直接互动':'直接互动较少的这一侧'),E('strong','record-number',p.minimumPeople+' 人'),E('p','muted','每位与 '+fmt(min)+' 个不同对象有 @ 或引用回复；只说明导出中的可见互动，不给人贴孤立标签。'));var people=E('div','story-people');faces(people,p.examples,env);A(parent,people);return true;}
    if(cfg.itemId==='cmp.monthlyChampion'&&p.podium){p.podium.forEach(function(row){var card=E('div','podium-month');A(card,E('h3','',row.month));row.members.forEach(function(m,i){var person=E('div','story-person');A(person,E('span','story-kicker','#'+(i+1)),env.avatar({key:m.pid,name:env.name(m.pid)}),E('strong','',env.name(m.pid)),E('span','muted',fmt(m.count)+' 条'));A(card,person);});A(parent,card);});A(parent,E('p','muted','每月前三位；同消息数按稳定成员顺序选取，条数相同表示并列。'));return true;}
    if(cfg.itemId==='topic.surge'&&p.candidates){p.candidates.slice().sort(function(a,b){return b.z-a.z||b.count-a.count;}).slice(0,Math.min(20,Number(opt.visibleCount)||6)).forEach(function(r,i){var card=E('div','category-story');A(card,E('span','story-kicker','#'+(i+1)+' · '+r.day),E('h3','',r.word),E('strong','category-count',fmt(r.count)+' 次'),E('p','muted','平时日均 '+fmt(r.mean)+' 次，这天高出 '+fmt(r.z)+' 个标准差；全期 '+fmt(r.total)+' 次'));A(parent,card);});return true;}
    if(cfg.itemId==='topic.migration'&&p.transitions){p.transitions.forEach(function(r){var card=E('div','category-story');A(card,E('h3','',r.from+' → '+r.to));var stack=E('div','migration-stacked');[['沿用旧词',r.shared,'retained'],['出现新词',r.fresh,'fresh']].forEach(function(part){var segment=E('div',part[2],part[0]+' '+part[1]);segment.style.width=part[1]/Math.max(r.shared+r.fresh,1)*100+'%';A(stack,segment);});A(card,stack);excerpt(card,'沿用：'+(r.beforeWords||[]).filter(function(w){return (r.afterWords||[]).includes(w);}).join('、')+'\n新增：'+(r.afterWords||[]).filter(function(w){return !(r.beforeWords||[]).includes(w);}).join('、'));A(parent,card);});return true;}
    if(['msg.particle','word.kaomoji'].includes(cfg.itemId)){var list=p.bins||p.words||p.rows||[];if(!list.length)return false;var top=Math.max.apply(null,list.map(function(r){return r.value;}));list.slice(0,Math.min(30,Number(opt.visibleCount)||8)).forEach(function(r){var card=E('div','category-story'),glyph=E('strong','particle-word',r.word||r.label||r.key);glyph.style.fontSize=(7+Math.sqrt(r.value/top)*9)+'cqw';A(card,glyph,E('p','muted',fmt(r.value)+' 次'));(r.senders||[]).forEach(function(m){var person=E('div','story-person');A(person,env.avatar({key:m.pid,name:env.name(m.pid)}),E('span','',env.name(m.pid)+' · '+fmt(m.count)+' 条命中消息'));A(card,person);});A(parent,card);});return true;}
    return false;
  }
  function render(p,parent,cfg,opt,env){
    if(examples(p,parent,cfg,opt,env))return true;
    if(['time.rhythm','time.weekend','word.punctPersona'].includes(cfg.itemId)&&['rank','person'].includes(p.prim))return categories(p,parent,cfg,env);
    if(p.prim==='pairs'&&!['social.balance','word.pairs','topic.cooccur','cmp.halfYear','cmp.monthOverMonth','topic.migration'].includes(cfg.itemId))return pairRanks(p,parent,cfg,opt,env);
    if(p.prim==='record'&&p.records&&p.records.length)return records(p,parent,cfg,opt,env);
    return scalarContext(p,parent,cfg,env);
  }
  window.STANDARD_STORIES={render:render,records:records,excerpt:excerpt,stamp:stamp};
})();
