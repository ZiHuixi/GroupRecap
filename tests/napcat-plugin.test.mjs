import test from 'node:test';
import assert from 'node:assert/strict';
import http from 'node:http';
import { mkdtempSync, writeFileSync, existsSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { makeHandler, resolveBridgeConfig, plugin_init, plugin_cleanup } from '../app/napcat/plugin/index.mjs';

test('authentication, origin, allowlist, busy gate and original ID preservation', async () => {
  let release;
  let calls=0;
  const core={selfInfo:{uin:'123'},context:{session:{getMsgService:()=>({
    queryMsgsWithFilterEx:async()=>{calls++;await new Promise(r=>release=r);return {result:0,msgList:[{msgId:'12345678901234567890'}]}}})}},apis:{}};
  const server=http.createServer(makeHandler(core,'test-token'));
  await new Promise(r=>server.listen(0,'127.0.0.1',r));
  const url=`http://127.0.0.1:${server.address().port}`;
  const headers={'Authorization':'Bearer test-token','Content-Type':'application/json'};
  try{
    assert.equal((await fetch(url+'/status')).status,403);
    assert.equal((await fetch(url+'/status',{headers:{...headers,Origin:'https://example.com'}})).status,403);
    const request={op:'history',account:'123',group:'456',start:1,end:2,cursor:'0',count:10};
    const pending=fetch(url+'/query',{method:'POST',headers,body:JSON.stringify(request)});
    while(!release)await new Promise(r=>setTimeout(r,5));
    assert.equal((await fetch(url+'/query',{method:'POST',headers,body:JSON.stringify(request)})).status,409);
    assert.equal((await (await fetch(url+'/status',{headers})).json()).busy,true);
    release();
    assert.equal((await (await pending).json()).result.msgList[0].msgId,'12345678901234567890');
    assert.equal(calls,1);
    assert.equal((await fetch(url+'/query',{method:'POST',headers,body:JSON.stringify({...request,op:'sendMessage'})})).status,502);
  }finally{server.closeAllConnections();await new Promise(r=>server.close(r))}
});

test('image download binds exact account, peer, message and element without URL lookup', async () => {
  let urlCalls=0, downloads=0;
  const downloadTimeouts=[];
  const digest='a'.repeat(32);
  let row={msgId:'789',peerUid:'456',chatType:2,elements:[{elementId:'9007199254740993',picElement:{
    md5HexStr:digest,picType:1000,picWidth:80,picHeight:60}}]};
  const core={selfInfo:{uin:'123'},context:{session:{getMsgService:()=>({
    getMsgsByMsgId:async()=>({result:0,msgList:[row]})})}},apis:{FileApi:{
    getImageUrl:async()=>{urlCalls++;return 'https://example.invalid/private'},
    downloadMedia:async(...args)=>{downloads++;downloadTimeouts.push(args[6]);assert.equal(args[3],'9007199254740993');return 'local-source'}
  }}};
  const server=http.createServer(makeHandler(core,'test-token'));
  await new Promise(r=>server.listen(0,'127.0.0.1',r));
  const url=`http://127.0.0.1:${server.address().port}/query`;
  const query=async(extra={})=>fetch(url,{method:'POST',headers:{Authorization:'Bearer test-token'},
    body:JSON.stringify({op:'image',account:'123',group:'456',message:'789',md5:digest,download:true,...extra})});
  try{
    let response=await query();
    assert.equal(response.status,200);
    const {result}=await response.json();
    assert.equal(result.path,'local-source');
    assert.equal(urlCalls,0);
    assert.deepEqual(result.binding,{account:'123',group:'456',message:'789',element:'9007199254740993',md5:digest});
    assert.equal(result.picture.picType,1000);
    assert.equal(result.picture.sourcePath,undefined);
    for(const field of ['peerUid','chatType','msgId']){
      const original=row[field];row[field]=field==='chatType'?1:'999';
      assert.equal((await query()).status,502);
      row[field]=original;
    }
    assert.equal((await query({md5:'b'.repeat(32)})).status,502);
    assert.equal(downloads,1);
    assert.equal((await query({downloadTimeoutMs:7000})).status,200);
    assert.deepEqual(downloadTimeouts,[60000,7000]);
    response=await query({download:false,url:true});
    assert.equal(response.status,200);
    assert.equal(urlCalls,0); // No engine fallback to third-party rkey services.
  }finally{server.closeAllConnections();await new Promise(r=>server.close(r))}
});

test('disconnect does not release native busy gate before the original operation settles', async () => {
  let release;
  let calls=0;
  const core={selfInfo:{uin:'123'},context:{session:{getMsgService:()=>({
    queryMsgsWithFilterEx:async()=>{calls++;await new Promise(r=>release=r);return {result:0,msgList:[]}}})}},apis:{}};
  const server=http.createServer(makeHandler(core,'token'));
  await new Promise(r=>server.listen(0,'127.0.0.1',r));
  const url=`http://127.0.0.1:${server.address().port}`;
  const controller=new AbortController();
  const options={method:'POST',headers:{Authorization:'Bearer token'},
    body:JSON.stringify({op:'history',account:'123',group:'456',start:0,end:10})};
  try{
    const pending=fetch(url+'/query',{...options,signal:controller.signal}).catch(()=>null);
    while(!release)await new Promise(r=>setTimeout(r,5));
    controller.abort();await pending;
    assert.equal((await fetch(url+'/query',options)).status,409);
    assert.equal(calls,1);
    release();
    for(let i=0;i<100;i++){
      const state=await (await fetch(url+'/status',{headers:{Authorization:'Bearer token'}})).json();
      if(!state.busy)break;
      await new Promise(r=>setTimeout(r,5));
    }
    assert.equal((await (await fetch(url+'/status',{headers:{Authorization:'Bearer token'}})).json()).busy,false);
  }finally{release?.();server.closeAllConnections();await new Promise(r=>server.close(r))}
});

test('URL fallback uses account-scoped native QQ keys and never the engine rkey service', async () => {
  let fetches=0, external=0;
  const digest='b'.repeat(32);
  const core={selfInfo:{uin:'123'},context:{session:{getMsgService:()=>({
    getMsgsByMsgId:async()=>({result:0,msgList:[{msgId:'789',peerUid:'456',chatType:2,elements:[{elementId:'5',
      picElement:{md5HexStr:digest,originImageUrl:'/download?appid=1407&fileid=synthetic'}}]}]})})}},apis:{
    PacketApi:{packetStatus:true,pkt:{operation:{FetchRkey:async()=>{
      fetches++;return [{rkey:'&rkey=private-test'},{rkey:'&rkey=group-test'}]
    }}}},FileApi:{getImageUrl:async()=>{external++;throw new Error('must not be called')}}
  }};
  const server=http.createServer(makeHandler(core,'token'));
  await new Promise(r=>server.listen(0,'127.0.0.1',r));
  const url=`http://127.0.0.1:${server.address().port}/query`;
  const query=async()=> (await (await fetch(url,{method:'POST',headers:{Authorization:'Bearer token'},
    body:JSON.stringify({op:'image',account:core.selfInfo.uin,group:'456',message:'789',md5:digest,url:true})})).json()).result;
  try{
    const first=await query();
    assert.equal(new URL(first.url).hostname,'multimedia.nt.qq.com.cn');
    assert.equal(new URL(first.url).searchParams.get('rkey'),'group-test');
    await query();assert.equal(fetches,1);
    core.selfInfo.uin='124';
    await query();assert.equal(fetches,2);
    assert.equal(external,0);
  }finally{server.closeAllConnections();await new Promise(r=>server.close(r))}
});

test('resolveBridgeConfig supports optional host, port, endpoint and env overrides', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'gr-plugin-'));
  const token = 'a'.repeat(64);
  const envToken = 'b'.repeat(64);
  try {
    assert.throws(() => resolveBridgeConfig(dir, {}), /invalid_configuration/);
    const envOnly = resolveBridgeConfig(dir, {
      GROUPRECAP_NAPCAT_TOKEN: envToken,
      GROUPRECAP_NAPCAT_HOST: '0.0.0.0',
      GROUPRECAP_NAPCAT_PORT: '18980',
    });
    assert.deepEqual(envOnly, { token: envToken, host: '0.0.0.0', port: 18980, endpoint: '' });

    writeFileSync(join(dir, 'bridge.json'), JSON.stringify({ token, endpoint: join(dir, 'ep.json') }));
    assert.deepEqual(resolveBridgeConfig(dir, {}), { token, host: '127.0.0.1', port: 0, endpoint: join(dir, 'ep.json') });

    writeFileSync(join(dir, 'bridge.json'), JSON.stringify({ token, host: '0.0.0.0', port: 18981 }));
    assert.deepEqual(resolveBridgeConfig(dir, {}), { token, host: '0.0.0.0', port: 18981, endpoint: '' });

    assert.throws(() => resolveBridgeConfig(dir, { GROUPRECAP_NAPCAT_PORT: '70000' }), /invalid_configuration/);
    assert.throws(() => resolveBridgeConfig(dir, { GROUPRECAP_NAPCAT_PORT: 'abc' }), /invalid_configuration/);

    const probe = http.createServer();
    await new Promise(r => probe.listen(0, '127.0.0.1', r));
    const freePort = probe.address().port;
    await new Promise(r => probe.close(r));
    writeFileSync(join(dir, 'bridge.json'), JSON.stringify({ token, host: '127.0.0.1', port: freePort }));
    await plugin_init({ pluginPath: dir, core: { selfInfo: { uin: '123', nick: 'docker' }, context: {}, apis: {} } });
    try {
      const res = await fetch(`http://127.0.0.1:${freePort}/status`, { headers: { Authorization: `Bearer ${token}` } });
      assert.equal(res.status, 200);
      const body = await res.json();
      assert.equal(body.service, 'groupreport-napcat');
      assert.equal(body.account.uin, '123');
      assert.equal(existsSync(join(dir, 'ep.json')), false);
    } finally {
      await plugin_cleanup();
    }
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
});
