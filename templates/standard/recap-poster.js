/* A standalone, origin-clean PNG built from the published group Scenes. */
(function(){
  'use strict';
  var U=window.QQ_UTIL,E=U.el,A=U.add,active=null,serial=0;
  var ink='#19191d',blue='#4255ed',muted='#77777f',line='#e7e7ec';
  var family='"Recap Inter","Recap Sans","Microsoft YaHei UI",sans-serif';
  function text(v){return v==null?'':String(v);}
  function number(v){return typeof v==='number'&&isFinite(v)?v.toLocaleString('zh-CN',{maximumFractionDigits:1}):'—';}
  function rows(p){return p?(p.rows||p.checks||p.words||p.bins||[]).filter(function(r){return !r.state||r.state==='ok';}):[];}
  function published(stage,ref){
    var result=null;stage.layout.scenes.some(function(s){return s.modules.some(function(i){if(i.source===ref&&i.payload){result=i.payload;return true;}var refs=((stage.manifest.modules||{})[i.module]||{}).inputs||{};return Object.keys(i.inputs||{}).some(function(k){if(refs[k]===ref){result=i.inputs[k];return true;}return false;});});});return result;
  }
  function graphemes(s){return typeof Intl.Segmenter==='function'?Array.from(new Intl.Segmenter('zh',{granularity:'grapheme'}).segment(text(s)),function(g){return g.segment;}):Array.from(text(s));}
  function font(ctx,size,weight){ctx.font=(weight||400)+' '+size+'px '+family;}
  function single(ctx,s,x,y,width,size,color,weight){
    s=text(s);font(ctx,size,weight);
    if(ctx.measureText(s).width>width){
      var units=graphemes(s);
      do{units.pop();s=units.join('')+'…';}while(units.length&&ctx.measureText(s).width>width);
    }
    ctx.fillStyle=color||ink;ctx.fillText(s,x,y);
  }
  function wrapped(ctx,s,x,y,width,size,height,max){
    var units=graphemes(s),out=[],part='';font(ctx,size,500);units.forEach(function(g){if(part&&ctx.measureText(part+g).width>width){out.push(part);part=g;}else part+=g;});if(part)out.push(part);out.slice(0,max).forEach(function(str,i){single(ctx,str+(i===max-1&&out.length>max?'…':''),x,y+i*height,width,size,ink,500);});
  }
  function rule(ctx,y,x,end){ctx.fillStyle=line;ctx.fillRect(x||72,y,(end||1008)-(x||72),1);}
  function localImage(url){
    if(url&&typeof url==='object'&&/^image\/(webp|png|jpeg|gif)$/.test(url.mime)&&typeof url.base64==='string')url='data:'+url.mime+';base64,'+url.base64;
    if(!url)return Promise.resolve(null);
    // Canvas avatars are explicitly prepared by delivery; ordinary remote images stay browser-only.
    if(!/^data:image\/(png|jpeg|jpg|webp|gif|avif|bmp);/i.test(url)&&!/^blob:/.test(url)&&!/^(?:\.\/)?assets\//.test(url)&&!/^\/api\/templates\/shared-assets\//.test(url)&&!Object.values(window.__REPORT_ASSETS__||{}).includes(url))return Promise.resolve(null);
    return new Promise(function(resolve){var img=new Image(),finished=false,timer=setTimeout(function(){finish(null);},1800);function finish(value){if(finished)return;finished=true;clearTimeout(timer);resolve(value);}img.onload=function(){try{var probe=E('canvas');probe.width=probe.height=1;var c=probe.getContext('2d');c.drawImage(img,0,0,1,1);c.getImageData(0,0,1,1);finish(img.naturalWidth?img:null);}catch(error){finish(null);}};img.onerror=function(){finish(null);};img.src=url;});
  }
  function contain(ctx,img,x,y,w,h){var scale=Math.min(w/img.naturalWidth,h/img.naturalHeight);ctx.drawImage(img,x+(w-img.naturalWidth*scale)/2,y+(h-img.naturalHeight*scale)/2,img.naturalWidth*scale,img.naturalHeight*scale);}
  function face(ctx,img,label,x,y,radius){var r=radius||24;ctx.save();ctx.beginPath();ctx.arc(x,y,r,0,Math.PI*2);ctx.clip();ctx.fillStyle='#eeeef5';ctx.fillRect(x-r,y-r,r*2,r*2);if(img)ctx.drawImage(img,x-r,y-r,r*2,r*2);else{font(ctx,r,500);ctx.fillStyle=muted;ctx.textAlign='center';ctx.fillText(graphemes(label)[0]||'群',x,y+r*.34);ctx.textAlign='left';}ctx.restore();}
  function qr(ctx,url){
    var code=qrcode(0,'M');qrcode.stringToBytes=qrcode.stringToBytesFuncs['UTF-8'];code.addData(url,'Byte');code.make();
    var count=code.getModuleCount(),cell=Math.floor(270/(count+8));if(cell<2)throw new Error('当前页面链接过长，二维码无法清晰放入海报。');
    var size=(count+8)*cell,left=Math.round(738+(270-size)/2),top=Math.round(1318+(270-size)/2);
    ctx.fillStyle='#fff';ctx.fillRect(left,top,size,size);ctx.fillStyle='#111';for(var y=0;y<count;y++)for(var x=0;x<count;x++)if(code.isDark(y,x))ctx.fillRect(left+(x+4)*cell,top+(y+4)*cell,cell,cell);
  }
  function posterCode(ctx,url,label){
    if(!url)return;
    qr(ctx,url);ctx.textAlign='center';font(ctx,19);ctx.fillStyle=muted;ctx.fillText(label,873,1600);ctx.textAlign='left';
  }
  function posterCredit(ctx,attribution,hasCode){
    if(!attribution)return;
    var label=attribution.project.url.replace(/^https?:\/\//,'');
    if(attribution.author)label+=' · '+attribution.template+' / '+attribution.author.name;
    single(ctx,label,72,1580,hasCode?650:936,22,muted);
  }
  function sharedFaceUrl(data,collection,r){
    if(!r||!window.REPORT_SHARED_ASSETS)return '';
    var col=collection||data.faceCollection||'qq-faces';
    var key=r.faceId||String(r.label||r.word||r.key||'').replace(/^\/|^\[|\]$/g,'');
    if(!key&&Array.isArray(r.top)&&r.top[0])key=r.top[0].faceId||String(r.top[0].label||'').replace(/^\/|^\[|\]$/g,'');
    return key?(window.REPORT_SHARED_ASSETS.image(col,key)||''):'';
  }
  async function paint(data,stage,url){
    await document.fonts.ready;
    var group=data.group||{},volume=rows(published(stage,'group.volume::main')),ranks=rows(published(stage,'msg.count::main')).slice(0,3),stickers=rows(published(stage,'pack.top::main')).slice(0,3),hours=rows(published(stage,'time.hour::main')),memes=U.phraseHighlights(rows(published(stage,'meme.hot::main')).filter(function(r){return text(r.text||r.label||r.word).trim();})).highlights.slice(0,3);
    if(!memes.length)memes=rows(published(stage,'word.cloud::main')).slice(0,3);
    var groupAvPromise=group.avatarUrl?localImage(group.avatarUrl):Promise.resolve(null);
    var facesLoaded=await Promise.all([groupAvPromise,Promise.all(ranks.map(function(r){return localImage(((data.media||{}).rasterAvatars||{})[r.key]||stage.avatarUrl(r.key));})),Promise.all(stickers.map(function(r){return localImage(r.imageUrl||((data.media||{}).images||{})[r.md5||r.key]);}))]);
    var groupAv=facesLoaded[0],faces=facesLoaded[1],images=facesLoaded[2];
    var useFacesFallback=!stickers.length||!images.some(Boolean);
    var facePayload=useFacesFallback?published(stage,'face.top::main'):null;
    var faceCollection=(facePayload&&facePayload.collection)||(facePayload&&facePayload.facts&&facePayload.facts.collection)||data.faceCollection||'qq-faces';
    var faceRows=useFacesFallback?rows(facePayload).slice(0,3):[];
    var faceImages=faceRows.length?await Promise.all(faceRows.map(function(r){return localImage(sharedFaceUrl(data,faceCollection,r));})):[];
    function stat(label){return volume.find(function(r){return r.label===label;});}
    var canvas=E('canvas');canvas.width=1080;canvas.height=1620;var ctx=canvas.getContext('2d');ctx.fillStyle='#fff';ctx.fillRect(0,0,1080,1620);
    single(ctx,'GROUP CHAT / RECAP',72,70,850,19,blue,500);ctx.fillStyle=blue;ctx.beginPath();ctx.arc(983,63,13,0,Math.PI*2);ctx.fill();
    if(groupAv){face(ctx,groupAv,group.name||'群',100,126,28);wrapped(ctx,group.name||'群聊 Recap',144,132,864,42,58,2);}
    else wrapped(ctx,group.name||'群聊 Recap',72,132,936,42,58,2);
    single(ctx,(group.selectedRange||group.range||[]).join(' — '),72,240,936,21,muted);
    single(ctx,'Recap',60,405,950,154,ink,500);
    var total=stat('消息条数'),count=number(total?total.value:group.analyzedMessages),size=208;font(ctx,size,500);while(ctx.measureText(count).width>936&&size>60){size-=4;font(ctx,size,500);}ctx.fillStyle=blue;ctx.fillText(count,62,600);
    single(ctx,'条消息',76,645,900,26,muted);rule(ctx,687);
    var members=stat('参与人数'),chars=stat('文本字数');
    [[members?'发言成员':'群聊成员',members?members.value:(data.roster||[]).length,'人'],['记录跨度',group.selectedDays==null?group.days:group.selectedDays,'天'],['写下的正文',chars?chars.value:null,'字']].forEach(function(s,i){var x=72+i*324;single(ctx,s[0],x,736,286,20,muted);single(ctx,number(s[1]),x,801,278,47,ink,500);single(ctx,s[2],x,833,278,17,muted);});
    rule(ctx,868);single(ctx,'群里谁比较能聊',72,915,570,23,ink,500);
    ranks.forEach(function(r,i){var y=979+i*83;single(ctx,r.rank==null?'':String(r.rank).padStart(2,'0'),72,y,36,17,muted);face(ctx,faces[i],r.name||r.label||r.key,137,y-9);single(ctx,r.name||r.label||r.key,178,y,290,25,ink,500);ctx.textAlign='right';font(ctx,30,500);ctx.fillStyle=ink;ctx.fillText(number(r.value),637,y);ctx.textAlign='left';single(ctx,'条',612,y+27,30,15,muted);});
    if(!ranks.length)single(ctx,'这段记录里，暂时没有成员排行。',72,996,575,23,muted);
    if(hours.length){single(ctx,'24 小时发言分布',72,1211,570,16,muted);var max=Math.max.apply(null,hours.map(function(r){return Number(r.value)||0;}).concat([1])),bw=552/hours.length;hours.forEach(function(r,i){var h=Math.max(2,(Number(r.value)||0)/max*42);ctx.fillStyle=blue;ctx.fillRect(72+i*bw,1265-h,Math.max(2,bw-5),h);});}
    var tiles=[[716,938,292,174],[716,1142,133,106],[872,1142,133,106]];
    if(!useFacesFallback){
      single(ctx,'这些图，都见过吧',716,915,292,22,ink,500);
      stickers.forEach(function(r,i){var t=tiles[i];ctx.fillStyle=i?'#f6f6f9':'#f0f1ff';ctx.fillRect(t[0],t[1],t[2],t[3]);if(images[i])contain(ctx,images[i],t[0]+12,t[1]+10,t[2]-24,t[3]-20);else{single(ctx,'#'+String(r.rank||i+1).padStart(2,'0'),t[0]+14,t[1]+30,t[2]-28,18,muted);single(ctx,number(r.value)+' 次',t[0]+14,t[1]+t[3]-24,t[2]-28,i?23:38,blue,500);}if(images[i])single(ctx,number(r.value)+' 次',t[0],t[1]+t[3]+21,t[2],16,muted);});
    } else if(faceImages.some(Boolean)){
      single(ctx,'常用的'+(data.faceLabel||'表情'),716,915,292,22,ink,500);
      faceRows.forEach(function(r,i){var t=tiles[i];ctx.fillStyle=i?'#f6f6f9':'#f0f1ff';ctx.fillRect(t[0],t[1],t[2],t[3]);if(faceImages[i])contain(ctx,faceImages[i],t[0]+18,t[1]+14,t[2]-36,t[3]-28);else single(ctx,r.label||r.key||'',t[0]+14,t[1]+t[3]/2+8,t[2]-28,22,muted);single(ctx,number(r.value)+' 次',t[0],t[1]+t[3]+21,t[2],16,muted);});
    } else {
      single(ctx,'群聊回顾',716,915,292,22,ink,500);
      single(ctx,'RE:',716,1041,292,82,blue,500);single(ctx,'CAP',716,1130,292,82,blue,500);
    }
    rule(ctx,1300);single(ctx,published(stage,'meme.hot::main')?'群里常见的梗':'群里常用的词',72,1354,610,20,muted);
    memes.forEach(function(r,i){single(ctx,r.text||r.word||r.label,72,1411+i*49,424,33,i?ink:blue,500);single(ctx,number(r.value)+' 次',516,1411+i*49,180,20,muted);});
    if(!memes.length)single(ctx,'这一段聊天，留下了这些记忆。',72,1422,590,29,ink,500);
    posterCredit(ctx,data.attribution,!!url);posterCode(ctx,url,'扫码看群聊报告');
    return canvas;
  }
  async function paintPerson(data,stage,url,pid){
    await document.fonts.ready;
    var who=(data.roster||[]).find(function(p){return p.pid===pid;})||{name:'成员'},outputs=(data.reader||{}).outputs||{};
    function read(ref){var r=outputs[ref]&&(outputs[ref].rows||{})[pid];return r&&(!r.state||r.state==='ok')?r:null;}
    function value(r){return r?number(r.value):'—';}
    function rank(r,x,y,width){if(r&&Number.isFinite(r.rank))single(ctx,'全群第 '+number(r.rank)+' 名',x,y,width,18,muted);}
    function avatar(key){return localImage(((data.media||{}).rasterAvatars||{})[key]||stage.avatarUrl(key));}
    var type=read('play.mbti::main'),count=read('msg.count::main'),days=read('life.activePeople::personal'),chars=read('msg.chars::main'),repeat=read('meme.repeatFollowers::main'),habit=read('word.habit::main'),partners=read('rel.closest::personal'),others=partners&&(partners.partners||[]).slice(0,6)||[];
    var pictures=((data.media||{}).personal||{})[pid]||[];
    pictures=pictures.slice(0,2);
    var all=await Promise.all([avatar(pid),Promise.all(others.map(function(p){return avatar(p.pid);})),Promise.all(pictures.map(function(p){return localImage(((data.media||{}).images||{})[p.md5]);}))]);
    var personalFaceImg=null;
    if(!all[2].some(Boolean)){
      var faceTop=read('face.top::personal');
      var faceUrl=sharedFaceUrl(data,data.faceCollection,faceTop);
      if(faceUrl)personalFaceImg=await localImage(faceUrl);
    }
    var hasRightArt=all[2].some(Boolean)||!!personalFaceImg;
    var canvas=E('canvas');canvas.width=1080;canvas.height=1620;var ctx=canvas.getContext('2d');ctx.fillStyle='#fff';ctx.fillRect(0,0,1080,1620);
    single(ctx,'MY GROUP CHAT / RECAP'+(data.group.name?' · '+data.group.name:''),72,70,936,19,blue,500);single(ctx,(data.group.selectedRange||data.group.range||[]).join(' — '),72,118,936,21,muted);
    single(ctx,'我的群聊切片。',72,205,936,52,ink,500);
    var closingCopy='';stage.personalScenes(pid).some(function(s){return s.modules.some(function(inst){if(((stage.manifest.modules||{})[inst.module]||{}).renderer!=='personal-recap.closing')return false;closingCopy=((((inst.copy||{}).texts||{})[pid]||{}).commentary)||'';return !!closingCopy;});});
    if(closingCopy)wrapped(ctx,closingCopy,72,260,620,25,35,2);
    ctx.fillStyle='#f1f2fc';ctx.beginPath();ctx.arc(855,405,132,0,Math.PI*2);ctx.fill();face(ctx,all[0],who.name,855,405,119);
    single(ctx,type&&type.type||'RECAP',62,486,720,type&&type.type?146:112,blue,600);
    wrapped(ctx,who.name,72,579,936,43,55,2);rule(ctx,674);
    var size=170;while(size>65){font(ctx,size,500);if(ctx.measureText(value(count)).width<=780)break;size-=5;}single(ctx,value(count),62,850,850,size,ink,500);single(ctx,'条消息',76,900,700,25,muted);rank(count,735,900,273);rule(ctx,939);
    [[days,'天发言'],[chars,'字正文'],[repeat,'次接着复读']].forEach(function(r,i){var x=72+i*324;single(ctx,value(r[0]),x,1013,286,50,ink,500);single(ctx,r[1],x,1056,286,20,muted);rank(r[0],x,1093,286);});rule(ctx,1127);
    var words=habit&&habit.wordDetails||[];if(words.length){var width=hasRightArt?350:673;single(ctx,'常挂在嘴边',72,1186,240,19,muted);font(ctx,38,500);var phrase=U.fitPhrases(words.map(function(w){return w.word;}).filter(Boolean),width,function(value){return ctx.measureText(value).width;});single(ctx,phrase,335,1190,width,38,blue,500);}else single(ctx,'这一段群聊，留下了这些记录。',72,1190,hasRightArt?610:936,27,muted);
    single(ctx,'常接上话的几位',72,1281,612,19,muted);others.forEach(function(p,i){var x=111+(i%3)*202,y=1347+Math.floor(i/3)*104;face(ctx,all[1][i],p.name,x,y,28);single(ctx,p.name,x-39,y+58,180,16,ink);});
    if(!others.length)single(ctx,'这段时间暂无可展示的互动记录。',72,1374,612,26,ink);
    if(all[2][0])contain(ctx,all[2][0],740,1174,112,112);if(all[2][1])contain(ctx,all[2][1],886,1174,112,112);
    else if(!all[2][0]&&personalFaceImg)contain(ctx,personalFaceImg,740,1174,112,112);
    posterCredit(ctx,data.attribution,!!url);posterCode(ctx,url,'扫码看群聊报告');return canvas;
  }
  function destroy(){serial++;if(!active)return;var old=active;active=null;if(old.url)URL.revokeObjectURL(old.url);if(old.dialog.open)old.dialog.close();old.dialog.remove();}
  var avatarRequest=null,avatarData=null;
  function prepareAvatars(data){
    if(!data.rasterAvatarsUrl)return Promise.resolve();
    if(avatarData!==data){avatarRequest=null;avatarData=data;}
    if(!avatarRequest)avatarRequest=fetch(data.rasterAvatarsUrl).then(function(r){if(!r.ok)throw new Error('头像准备失败');return r.json();}).then(function(images){data.media=data.media||{};data.media.rasterAvatars=images;}).catch(function(){avatarRequest=null;});
    return avatarRequest;
  }
  function open(data,stage,pid,opener){
    if(pid&&((data.privacy||{}).hide||[]).includes('personal_entry'))return;
    destroy();var token=serial,url=U.groupReportUrl(),d=E('dialog','rc-dialog rc-poster-dialog'),head=E('div','rc-dialog-head'),close=E('button','rc-button','关闭'),main=E('div','rc-poster-body'),frame=E('div','rc-poster-frame'),zoom=E('button','rc-poster-zoom'),img=E('img','rc-poster-preview'),controls=E('div','rc-poster-controls'),status=E('p','rc-poster-status','正在生成海报…'),save=E('a','rc-poster-save','保存 PNG 海报');
    d.dataset.poster='dialog';img.dataset.poster='preview';save.dataset.poster='save';
    d.setAttribute('aria-label',pid?'分享个人海报':'分享数据海报');close.type='button';close.onclick=function(){d.close();};A(head,E('h2','',pid?'分享个人海报':'分享数据海报'),close);
    img.alt=pid?'个人群聊海报':'群聊数据总览海报';
    zoom.type='button';zoom.hidden=true;zoom.setAttribute('aria-label','放大海报');
    function setExpanded(expanded){
      d.toggleAttribute('data-poster-expanded',expanded);
      zoom.setAttribute('aria-label',expanded?'恢复海报预览':'放大海报');
      d.scrollTop=0;
    }
    zoom.onclick=function(){setExpanded(!d.hasAttribute('data-poster-expanded'));};
    d.addEventListener('cancel',function(event){if(d.hasAttribute('data-poster-expanded')){event.preventDefault();setExpanded(false);}});
    status.setAttribute('role','status');save.setAttribute('aria-disabled','true');A(zoom,img);A(frame,zoom);
    var actions=E('div');actions.hidden=true;
    A(actions,save,E('p','rc-poster-hint','海报可点击放大'));A(controls,status,actions);A(main,frame,controls);A(d,head,main);document.body.appendChild(d);active={dialog:d,url:null};d.addEventListener('close',function(){if(active&&active.dialog===d){destroy();if(opener?.isConnected)opener.focus({preventScroll:true});}});d.addEventListener('click',function(e){if(e.target===d)d.close();});d.showModal();
    prepareAvatars(data).then(function(){return pid?paintPerson(data,stage,url,pid):paint(data,stage,url);}).then(function(canvas){return new Promise(function(resolve,reject){canvas.toBlob(function(blob){if(blob)resolve(blob);else reject(new Error('图片生成失败，请重试。'));},'image/png');});}).then(function(blob){if(token!==serial||!active)return;var objectUrl=URL.createObjectURL(blob);active.url=objectUrl;img.src=objectUrl;zoom.hidden=false;save.href=objectUrl;var who=pid&&(data.roster||[]).find(function(p){return p.pid===pid;});save.download=(text(who?who.name:(data.group||{}).name)||'群聊').replace(/[<>:"/\\|?*\x00-\x1f]/g,'_').slice(0,80)+'-Recap.png';save.removeAttribute('aria-disabled');status.remove();actions.hidden=false;}).catch(function(error){if(token!==serial||!active)return;status.textContent=error.message||'海报生成失败，请关闭后重试。';});
  }
  window.QQ_RECAP_POSTER={open:open,destroy:destroy};
})();
