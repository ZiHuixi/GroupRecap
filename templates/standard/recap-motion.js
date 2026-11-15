/* Shared elements travel in viewport coordinates from before the scroll begins. */
(function(){
  'use strict';
  var layer=null,pending=0,serial=0,flights=[],lastPairs=[],destination=null,paused=[];
  function resume(){paused.forEach(function(a){if(a.playState==='paused')a.play();});paused=[];}
  function reset(){serial++;lastPairs=[];destination=null;if(pending)cancelAnimationFrame(pending);pending=0;flights.forEach(function(f){f.animation.cancel();f.source.style.visibility=f.sourceVisibility;f.target.style.visibility=f.targetVisibility;f.target.removeAttribute('data-recap-flight');});flights=[];resume();if(layer)layer.remove();layer=null;}
  function candidates(page){
    var result=new Map(),personal=page.querySelector('.pr-story'),pid=personal&&personal.dataset.prMember;
    page.querySelectorAll(pid?'.pr-avatar[data-pr-person]':'[data-recap-key]').forEach(function(n){
      var key=pid?'person:'+n.dataset.prPerson:n.dataset.recapKey,r=n.getBoundingClientRect();
      if(pid&&n.dataset.prPerson!==pid)return;
      if(!result.has(key)&&r.width>4&&r.height>4&&!n.closest('.rc-reader-band,.rc-voice-self')&&getComputedStyle(n).display!=='none')result.set(key,{node:n,rect:r});
    });return result;
  }
  function quietParents(page){flights.filter(function(f){return page.contains(f.target);}).forEach(function(f){for(var n=f.target;n&&n!==page;n=n.parentElement)n.getAnimations().forEach(function(a){if(!(a instanceof CSSAnimation))a.cancel();});});}
  function arrived(page){quietParents(page);}
  function prepare(from,to){
    if(document.documentElement.dataset.editorMotion==='static'||!from||!to||from===to||matchMedia('(prefers-reduced-motion: reduce)').matches){reset();return;}
    var carry=new Map();flights.forEach(function(f){carry.set(f.key,{node:f.clone,rect:f.clone.getBoundingClientRect()});});
    var source=candidates(from),target=candidates(to),pairs=[],toPage=to.getBoundingClientRect(),offset=document.body.classList.contains('personal-route')?36:0;
    source.forEach(function(a,key){var b=target.get(key),visible=carry.get(key)||a;if(b&&pairs.length<3&&visible.rect.bottom>0&&visible.rect.top<innerHeight)pairs.push({key:key,a:a,b:b,visible:visible,clone:visible.node.cloneNode(true)});});
    reset();destination=to;lastPairs=pairs.map(function(p){return p.key;});to.dataset.sharedCount=String(pairs.length);
    if(!pairs.length)return;
    // Targets are laid out without a previous entrance transform; originals stay hidden during flight.
    to.querySelectorAll('.pr-reveal').forEach(function(n){n.getAnimations().forEach(function(a){a.cancel();});});
    layer=document.createElement('div');layer.className='rc-flight-layer';layer.setAttribute('aria-hidden','true');layer.inert=true;document.body.appendChild(layer);
    var token=serial;
    pairs.forEach(function(p){
      for(var parent=p.b.node;parent&&parent!==to;parent=parent.parentElement)parent.getAnimations().forEach(function(a){if(a instanceof CSSAnimation&&a.playState==='running'){a.pause();paused.push(a);}});
      var a=p.visible.rect,b=p.b.node.getBoundingClientRect(),style=getComputedStyle(p.a.node),el=p.clone;
      el.removeAttribute('id');el.removeAttribute('tabindex');el.removeAttribute('data-recap-key');el.removeAttribute('data-recap-flight');el.classList.add('rc-flight');el.dataset.recapFlightKey=p.key;
      Object.assign(el.style,{position:'fixed',zIndex:'80',pointerEvents:'none',left:a.left+'px',top:a.top+'px',width:a.width+'px',height:a.height+'px',fontSize:style.fontSize,fontFamily:style.fontFamily,fontWeight:style.fontWeight,color:style.color,backgroundColor:style.backgroundColor,borderRadius:style.borderRadius,border:style.border,display:'flex',alignItems:'center',justifyContent:'center',padding:style.padding,visibility:'visible',opacity:'1',transform:'none',transformOrigin:'top left',boxSizing:'border-box',minWidth:'0',minHeight:'0',maxWidth:'none',maxHeight:'none'});
      el.querySelectorAll('img').forEach(function(img){img.loading='eager';});layer.appendChild(el);
      var sourceVisibility=p.a.node.style.visibility,targetVisibility=p.b.node.style.visibility;
      p.a.node.style.visibility='hidden';p.b.node.style.visibility='hidden';p.b.node.dataset.recapFlight=p.key;
      var dx=b.left-a.left,dy=b.top-toPage.top+offset-a.top;
      var animation=el.animate([{transform:'translate(0,0) scale(1)',opacity:1},{transform:'translate('+dx+'px,'+dy+'px) scale('+(b.width/a.width)+','+(b.height/a.height)+')',opacity:1}],{duration:820,easing:'cubic-bezier(.22,.7,.18,1)',fill:'both'});
      var record={key:p.key,clone:el,source:p.a.node,target:p.b.node,sourceVisibility:sourceVisibility,targetVisibility:targetVisibility,animation:animation};flights.push(record);
      animation.finished.then(function(){var started=performance.now();function land(){if(token!==serial)return;quietParents(to);if(to.dataset.entrance!=='ready'&&performance.now()-started<1200){requestAnimationFrame(land);return;}record.source.style.visibility=record.sourceVisibility;record.target.style.visibility=record.targetVisibility;record.target.removeAttribute('data-recap-flight');el.remove();flights=flights.filter(function(f){return f!==record;});if(!flights.length){resume();if(layer){layer.remove();layer=null;}}}land();},function(){});
    });
  }
  function transition(event,enter){
    if(!event.toEl)return;
    if(document.documentElement.dataset.editorMotion==='static'){enter(event.toEl);if(event.done)event.done();return;}
    if(destination!==event.toEl)reset();
    if(matchMedia('(prefers-reduced-motion: reduce)').matches){enter(event.toEl);if(event.done)event.done();return;}
    if(pending)cancelAnimationFrame(pending);
    var token=serial,last=scrollY,stable=0,started=performance.now();event.toEl.dataset.entrance='pending';
    function ready(now){if(token!==serial||document.body.classList.contains('personal-route'))return;stable=Math.abs(scrollY-last)<.5?stable+1:0;last=scrollY;if(stable<4&&now-started<850){pending=requestAnimationFrame(ready);return;}pending=0;enter(event.toEl);arrived(event.toEl);if(event.done)event.done();}
    pending=requestAnimationFrame(ready);
  }
  function paging(stage){
    if(document.documentElement.dataset.editorMotion==='static')return function(){};
    var until=0,lastWheel=0,sum=0,direction=0,touch=null;
    function pages(){if(stage.layout.viewport==='flat'||document.querySelector('dialog[open],.personal-page.pr-searching:not([hidden])'))return [];return Array.from(document.querySelectorAll(document.body.classList.contains('personal-route')?'.personal-reading>.pr-sc':'#deck>.recap-sc,#deck>.pr-sc')).filter(function(n){return n.getClientRects().length;});}
    function native(target){if(target.closest('input,textarea,select,canvas,[_echarts_instance_],[contenteditable=true],[data-paging-native]'))return true;for(var n=target;n&&n!==document.body;n=n.parentElement){var s=getComputedStyle(n);if(/auto|scroll/.test(s.overflowY+s.overflowX)&&(n.scrollHeight>n.clientHeight+1||n.scrollWidth>n.clientWidth+1))return true;}return false;}
    function step(list,dir){var offset=document.body.classList.contains('personal-route')?36:0,current=0,best=Infinity;list.forEach(function(n,i){var distance=Math.abs(n.getBoundingClientRect().top-offset);if(distance<best){best=distance;current=i;}});var next=Math.max(0,Math.min(list.length-1,current+dir));until=performance.now()+700;if(next===current)return;prepare(list[current],list[next]);window.scrollTo({top:scrollY+list[next].getBoundingClientRect().top-offset,behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'instant':'smooth'});}
    function wheel(e){var list=pages();if(!list.length||e.ctrlKey||e.metaKey||Math.abs(e.deltaX)>Math.abs(e.deltaY)||native(e.target))return;e.preventDefault();var now=performance.now(),dir=Math.sign(e.deltaY),gap=now-lastWheel;lastWheel=now;if(now<until||gap<180&&sum===Infinity)return;if(gap>180||dir!==direction)sum=0;direction=dir;sum+=Math.abs(e.deltaY)*(e.deltaMode===1?16:e.deltaMode===2?innerHeight:1);if(sum<18)return;sum=Infinity;step(list,dir);}
    function start(e){touch=e.touches.length===1&&pages().length&&!native(e.target)?{x:e.touches[0].clientX,y:e.touches[0].clientY,used:false}:null;}
    function move(e){if(e.touches.length!==1){touch=null;return;}if(!touch)return;var dx=e.touches[0].clientX-touch.x,dy=touch.y-e.touches[0].clientY;if(Math.abs(dx)>Math.abs(dy)){touch=null;return;}if(Math.abs(dy)<12)return;var list=pages();if(!list.length){touch=null;return;}e.preventDefault();if(touch.used||performance.now()<until||Math.abs(dy)<32)return;touch.used=true;step(list,Math.sign(dy));}
    function end(){touch=null;}
    addEventListener('wheel',wheel,{passive:false});addEventListener('touchstart',start,{passive:true});addEventListener('touchmove',move,{passive:false});addEventListener('touchend',end);addEventListener('touchcancel',end);
    return function(){removeEventListener('wheel',wheel);removeEventListener('touchstart',start);removeEventListener('touchmove',move);removeEventListener('touchend',end);removeEventListener('touchcancel',end);};
  }
  window.QQ_RECAP_MOTION={transition:transition,prepare:prepare,arrived:arrived,reset:reset,paging:paging,sharedKeys:function(){return lastPairs.slice();}};
})();
