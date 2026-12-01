/* Shared elements use the same scroll progress as the incoming scene. */
(function(){
  'use strict';
  var layer=null,frame=0,flights=[],paused=[],lastPairs=[];
  var motion=matchMedia('(prefers-reduced-motion: reduce)');

  function reset(){
    cancelAnimationFrame(frame);
    frame=0;
    flights.forEach(function(f){
      f.animation.cancel();
      f.source.style.visibility=f.sourceVisibility;
      f.target.style.visibility=f.targetVisibility;
      f.target.removeAttribute('data-recap-flight');
    });
    flights=[];
    paused.forEach(function(a){if(a.playState==='paused')a.play();});
    paused=[];
    if(layer)layer.remove();
    layer=null;
    lastPairs=[];
  }
  function offset(page){return parseFloat(getComputedStyle(page).scrollMarginTop)||0;}
  function scrollTarget(page){
    var root=document.scrollingElement;
    return Math.max(0,Math.min(root.scrollHeight-root.clientHeight,scrollY+page.getBoundingClientRect().top-offset(page)));
  }
  function enter(page){
    if(page.classList.contains('recap-sc'))window.QQ_RECAP.enter(page);
    if(page.classList.contains('pr-sc'))window.QQ_PERSONAL_RECAP.enter(page);
  }
  function candidates(page){
    var result=new Map(),personal=page.querySelector('.pr-story'),pid=personal&&personal.dataset.prMember;
    var bounds=page.getBoundingClientRect();
    page.querySelectorAll(pid?'.pr-avatar[data-pr-person]':'[data-recap-key]').forEach(function(n){
      if(pid&&n.dataset.prPerson!==pid||n.closest('.rc-reader-band,.rc-voice-self'))return;
      var key=pid?'person:'+n.dataset.prPerson:n.dataset.recapKey,r=n.getBoundingClientRect();
      if(!result.has(key)&&r.width>4&&r.height>4&&r.right>bounds.left&&r.left<bounds.right){
        result.set(key,{node:n,rect:r});
      }
    });
    return result;
  }
  function pauseParents(node,page){
    for(var n=node;n&&n!==page;n=n.parentElement)n.getAnimations().forEach(function(a){
      if(a instanceof CSSAnimation&&a.playState==='running'){a.pause();paused.push(a);}
    });
  }
  function prepare(from,to){
    if(!to||from===to){reset();return;}
    var fromY=scrollY,toY=scrollTarget(to),distance=toY-fromY;
    if(document.documentElement.dataset.editorMotion==='static'||motion.matches||!from||Math.abs(distance)<2){
      reset();
      enter(to);
      return;
    }
    var carry=new Map();
    flights.forEach(function(f){carry.set(f.key,{node:f.clone,rect:f.clone.getBoundingClientRect()});});
    var pairs=[],target=candidates(to),visibleTop=offset(from);
    candidates(from).forEach(function(a,key){
      var b=target.get(key),visible=carry.get(key)||a;
      if(b&&pairs.length<3&&visible.rect.bottom>visibleTop&&visible.rect.top<innerHeight){
        pairs.push({key:key,a:a,b:b,visible:visible,clone:visible.node.cloneNode(true)});
      }
    });
    reset();
    if(to.classList.contains('pr-sc'))to.dataset.entrance='pending';
    if(!pairs.length){enter(to);return;}

    // Measure the incoming element after removing any previous entrance transform.
    to.getAnimations({subtree:true}).forEach(function(a){if(!(a instanceof CSSAnimation))a.cancel();});
    layer=document.createElement('div');
    layer.className='rc-flight-layer';
    layer.setAttribute('aria-hidden','true');
    layer.inert=true;
    document.body.appendChild(layer);
    pairs.forEach(function(p){
      pauseParents(p.a.node,from);
      pauseParents(p.b.node,to);
      var a=p.visible.rect,b=p.b.node.getBoundingClientRect(),style=getComputedStyle(p.a.node),el=p.clone;
      el.removeAttribute('id');
      el.removeAttribute('tabindex');
      el.removeAttribute('data-recap-key');
      el.removeAttribute('data-recap-flight');
      el.classList.add('rc-flight');
      el.dataset.recapFlightKey=p.key;
      Object.assign(el.style,{left:a.left+'px',top:a.top+'px',width:a.width+'px',height:a.height+'px',fontSize:style.fontSize,fontFamily:style.fontFamily,fontWeight:style.fontWeight,color:style.color,backgroundColor:style.backgroundColor,borderRadius:style.borderRadius,border:style.border,display:'flex',alignItems:'center',justifyContent:'center',padding:style.padding,visibility:'visible',opacity:'1',transform:'none',boxSizing:'border-box',minWidth:'0',minHeight:'0',maxWidth:'none',maxHeight:'none'});
      el.querySelectorAll('img').forEach(function(img){img.loading='eager';});
      layer.appendChild(el);
      var sourceVisibility=p.a.node.style.visibility,targetVisibility=p.b.node.style.visibility;
      p.a.node.style.visibility='hidden';
      p.b.node.style.visibility='hidden';
      p.b.node.dataset.recapFlight=p.key;
      var dx=b.left-a.left,dy=b.top-distance-a.top;
      var animation=el.animate([{transform:'translate(0,0) scale(1)'},{transform:'translate('+dx+'px,'+dy+'px) scale('+(b.width/a.width)+','+(b.height/a.height)+')'}],{duration:1000,fill:'both'});
      animation.pause();
      animation.currentTime=0;
      flights.push({key:p.key,clone:el,source:p.a.node,target:p.b.node,sourceVisibility:sourceVisibility,targetVisibility:targetVisibility,animation:animation});
    });
    lastPairs=pairs.map(function(p){return p.key;});
    enter(to);

    var started=performance.now();
    function follow(now){
      var progress=(scrollY-fromY)/distance;
      if(progress>=1-1/Math.abs(distance)||now-started>1400||!to.getClientRects().length){
        var keys=lastPairs;
        reset();
        lastPairs=keys;
        return;
      }
      flights.forEach(function(f){f.animation.currentTime=Math.max(0,progress)*1000;});
      frame=requestAnimationFrame(follow);
    }
    frame=requestAnimationFrame(follow);
  }
  function goTo(stage,index){
    var target=Math.max(0,Math.min(stage.layout.scenes.length-1,index));
    stage.goTo(target,{instant:motion.matches||Math.abs(target-stage.current())>1});
  }
  function paging(stage){
    if(document.documentElement.dataset.editorMotion==='static'||stage.layout.viewport==='flat')return function(){};
    var until=0,lastWheel=0,sum=0,direction=0,touch=null,anchor=null,resizeFrame=0,qqFrame=0,qqTarget=null;
    var root=document.documentElement;
    var qqApp=root.hasAttribute('data-standard-qq-paging');
    var qqViewport=matchMedia('(max-width: 600px) and (min-height: 568px) and (orientation: portrait)');
    function personal(){return document.body.classList.contains('personal-route');}
    function pages(){
      if(document.querySelector('.personal-page.pr-searching:not([hidden])'))return [];
      var selector=personal()?'.personal-reading>.sc':'#deck>.sc';
      var list=Array.from(document.querySelectorAll(selector));
      return list.some(function(n){return n.matches('.recap-sc,.pr-sc');})?list:[];
    }
    function native(target){
      if(!(target instanceof Element))return false;
      if(target.closest('input,textarea,select,canvas,[_echarts_instance_],[contenteditable=true],[data-paging-native]'))return true;
      for(var n=target;n&&n!==document.body;n=n.parentElement){
        var s=getComputedStyle(n);
        if(/auto|scroll/.test(s.overflowY+s.overflowX)&&(n.scrollHeight>n.clientHeight+1||n.scrollWidth>n.clientWidth+1))return true;
      }
      return false;
    }
    function current(list){
      var top=offset(list[0]),low=0,high=list.length-1;
      while(low<high){
        var middle=Math.ceil((low+high)/2);
        if(list[middle].getBoundingClientRect().top<=top+2)low=middle;
        else high=middle-1;
      }
      return low;
    }
    function viewportHeight(){
      var viewport=window.visualViewport;
      return viewport&&viewport.scale===1?Math.min(innerHeight,viewport.height):innerHeight;
    }
    function within(page,dir){
      var rect=page.getBoundingClientRect(),top=offset(page),height=viewportHeight();
      return rect.height>height-top+2&&(dir>0?rect.bottom>height+2:rect.top<top-2);
    }
    // A completed QQ touch starts one page transition after the WebView has released the gesture.
    // Drive its scroll progress directly so native smooth scrolling and touch momentum cannot compete.
    function qqScroll(from,to){
      cancelAnimationFrame(qqFrame);
      prepare(from,to);
      if(motion.matches){window.scrollTo(0,scrollTarget(to));return;}
      var start=scrollY,target=scrollTarget(to),started=performance.now(),duration=390;
      qqTarget=to;
      function draw(now){
        if(!to.isConnected || document.querySelector('dialog[open]')){qqFrame=0;qqTarget=null;reset();return;}
        var progress=Math.min(1,(now-started)/duration);
        var eased=progress*progress*(3-2*progress);
        window.scrollTo(0,start+(target-start)*eased);
        qqFrame=progress<1?requestAnimationFrame(draw):0;
        if(!qqFrame)qqTarget=null;
      }
      qqFrame=requestAnimationFrame(draw);
    }
    function step(list,index,dir,qqTouch){
      var next=Math.max(0,Math.min(list.length-1,index+dir));
      if(next===index)return;
      until=performance.now()+700;
      if(qqTouch){qqScroll(list[index],list[next]);return;}
      if(!personal()){goTo(stage,next);return;}
      prepare(list[index],list[next]);
      window.scrollTo({top:scrollTarget(list[next]),behavior:motion.matches?'instant':'smooth'});
    }
    function wheel(e){
      var dir=Math.sign(e.deltaY);
      if(!dir||e.ctrlKey||e.metaKey||Math.abs(e.deltaX)>Math.abs(e.deltaY)||document.querySelector('dialog[open]')||native(e.target))return;
      var list=pages();
      if(!list.length)return;
      var now=performance.now(),gap=now-lastWheel;
      lastWheel=now;
      if(now<until||gap<180&&sum===Infinity){e.preventDefault();return;}
      var index=current(list);
      if(within(list[index],dir)){sum=0;return;}
      e.preventDefault();
      if(gap>180||dir!==direction)sum=0;
      direction=dir;
      sum+=Math.abs(e.deltaY)*(e.deltaMode===1?16:e.deltaMode===2?innerHeight:1);
      if(sum<18)return;
      sum=Infinity;
      step(list,index,dir);
    }
    function start(e){
      touch=null;
      if(e.touches.length!==1||native(e.target)||window.visualViewport&&window.visualViewport.scale!==1)return;
      var finger=e.touches[0];
      touch={x:finger.clientX,y:finger.clientY,used:false,dir:0,qq:qqApp&&qqViewport.matches};
    }
    function move(e){
      if(e.touches.length!==1||document.querySelector('dialog[open]')){touch=null;return;}
      if(!touch)return;
      var dx=e.touches[0].clientX-touch.x,dy=touch.y-e.touches[0].clientY;
      if(Math.abs(dx)>Math.abs(dy)){touch=null;return;}
      if(Math.abs(dy)<5)return;
      var list=pages();
      if(!list.length){touch=null;return;}
      var index=current(list),dir=Math.sign(dy);
      if(!touch.used&&performance.now()>=until&&within(list[index],dir)){touch=null;return;}
      if(e.cancelable)e.preventDefault();
      else if(!touch.qq||!CSS.supports('touch-action','pan-x pinch-zoom')){touch=null;return;}
      if(touch.qq){touch.dir=Math.abs(dy)>=32?dir:0;return;}
      if(touch.used||performance.now()<until||Math.abs(dy)<32)return;
      touch.used=true;
      step(list,index,dir);
    }
    function end(e){
      var gesture=touch;
      touch=null;
      if(e.type!=='touchend'||!gesture||!gesture.qq||!gesture.dir||performance.now()<until||document.querySelector('dialog[open]'))return;
      var list=pages();
      if(!list.length)return;
      var index=current(list);
      if(!within(list[index],gesture.dir))step(list,index,gesture.dir,true);
    }
    function remember(){
      if(resizeFrame)return;
      var measured=parseFloat(root.style.getPropertyValue('--standard-reader-visible-height'));
      var viewport=window.visualViewport;
      if(viewport&&(viewport.scale!==1||Math.abs(measured-viewport.height)>1))return;
      var list=pages();
      if(!list.length)return;
      var page=list[current(list)];
      var top=page.getBoundingClientRect().top;
      anchor={page:page,offset:top>=-2?0:Math.max(0,offset(page)-top)};
    }
    function resize(){
      if(root.dataset.reportViewport!=='deck'||!anchor)return;
      var page=qqTarget||anchor.page,previousOffset=qqTarget?0:anchor.offset;
      cancelAnimationFrame(qqFrame);
      qqFrame=0;
      qqTarget=null;
      reset();
      function align(){
        if(!pages().includes(page))return;
        var extra=Math.max(0,page.offsetHeight+offset(page)-viewportHeight());
        var target=scrollTarget(page)+Math.min(previousOffset,extra);
        if(Math.abs(scrollY-target)>1)window.scrollTo({top:target,behavior:'instant'});
      }
      align();
      // WebKit may clamp against the old height, then finish its layout on the next frame.
      var alignedY=scrollY;
      cancelAnimationFrame(resizeFrame);
      resizeFrame=requestAnimationFrame(function(){
        resizeFrame=0;
        if(Math.abs(scrollY-alignedY)<=1)align();
        remember();
      });
    }
    addEventListener('wheel',wheel,{passive:false});
    addEventListener('touchstart',start,{passive:true});
    addEventListener('touchmove',move,{passive:false});
    addEventListener('touchend',end);
    addEventListener('touchcancel',end);
    addEventListener('scroll',remember,{passive:true});
    addEventListener('standardreaderresize',resize);
    var firstFrame=requestAnimationFrame(remember);
    return function(){
      cancelAnimationFrame(firstFrame);
      cancelAnimationFrame(resizeFrame);
      cancelAnimationFrame(qqFrame);
      removeEventListener('wheel',wheel);
      removeEventListener('touchstart',start);
      removeEventListener('touchmove',move);
      removeEventListener('touchend',end);
      removeEventListener('touchcancel',end);
      removeEventListener('scroll',remember);
      removeEventListener('standardreaderresize',resize);
    };
  }
  window.QQ_RECAP_MOTION={enter:enter,prepare:prepare,reset:reset,goTo:goTo,paging:paging,sharedKeys:function(){return lastPairs.slice();}};
})();
