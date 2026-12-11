// GroupRecap's original adapter. No QCE runtime or arbitrary-method RPC.
import http from 'node:http';
import { existsSync, readFileSync, writeFileSync, renameSync, unlinkSync } from 'node:fs';
import { join } from 'node:path';
import { timingSafeEqual, randomUUID } from 'node:crypto';
import { performance } from 'node:perf_hooks';

let server;
const MAX_RESPONSE = 48 * 1024 * 1024;
const decimal = (x) => typeof x === 'string' && /^[0-9]{1,24}$/.test(x);
const replacer = (_, x) => typeof x === 'bigint' ? x.toString() : x instanceof Map ? Object.fromEntries(x) : x instanceof Set ? [...x] : x;
function fail(code) { throw Object.assign(new Error(code), { code }); }
function account(core) {
  const s = core.selfInfo || {};
  return { uin: String(s.uin || ''), uid: String(s.uid || ''), nick: String(s.nick || ''), online: s.online !== false };
}
export function makeHandler(core, token) {
  let busy = false;
  let nextQueryAt = 0;
  let nativeKeys = null;
  // Resolve only through QQ itself. FileApi.getImageUrl can fall back to a
  // third-party rkey service in this pinned engine; this adapter avoids it.
  const imageUrl = async (pic, owner) => {
    const legacy = `https://gchat.qpic.cn/gchatpic_new/0/0-0-${pic.md5HexStr.toUpperCase()}/0`;
    let url;
    try { url = new URL(pic.originImageUrl || legacy, 'https://multimedia.nt.qq.com.cn'); } catch { return legacy; }
    if (url.protocol !== 'https:' || !['gchat.qpic.cn', 'c2cpicdw.qpic.cn', 'multimedia.nt.qq.com.cn'].includes(url.hostname)
        || url.username || url.password || url.port && url.port !== '443') return '';
    const appid = url.searchParams.get('appid');
    if (url.searchParams.has('fileid') && ['1406', '1407'].includes(appid) && !url.searchParams.get('rkey')) {
      if (!core.apis.PacketApi?.packetStatus) return '';
      if (!nativeKeys || nativeKeys.account !== owner || nativeKeys.expires <= Date.now()) {
        nativeKeys = { account: owner, expires: Date.now() + 30000, values: [] };
        try {
          const values = await core.apis.PacketApi.pkt.operation.FetchRkey();
          if (Array.isArray(values)) nativeKeys.values = values.slice(0, 2);
        } catch { return ''; }
      }
      const item = nativeKeys.values[appid === '1406' ? 0 : 1];
      if (item?.time && item?.ttl && Number(item.time) + Number(item.ttl) <= Date.now() / 1000) return '';
      const key = typeof item?.rkey === 'string' ? item.rkey.replace(/^&?rkey=/, '') : '';
      if (!key || key.length > 4096) return '';
      url.searchParams.set('rkey', key);
    }
    return url.href;
  };
  const allowedOrigin = (req) => !req.headers.origin; // backend only; never browser cross-origin
  return async (req, res) => {
    res.setHeader('Content-Type', 'application/json; charset=utf-8');
    res.setHeader('Cache-Control', 'no-store');
    const send = (status, value) => {
      if (res.destroyed) return;
      const body = JSON.stringify(value, replacer);
      if (Buffer.byteLength(body) > MAX_RESPONSE) { res.writeHead(413); res.end('{"error":"response_too_large"}'); return; }
      res.writeHead(status); res.end(body);
    };
    const supplied = Buffer.from(String(req.headers.authorization || ''));
    const expected = Buffer.from(`Bearer ${token}`);
    if (!allowedOrigin(req) || supplied.length !== expected.length || !timingSafeEqual(supplied, expected)) {
      send(403, { error: 'unauthorized' }); return;
    }
    if (req.method === 'GET' && req.url === '/status') {
      send(200, { service: 'groupreport-napcat', protocol: 1, account: account(core), busy,
        capabilities: { history: typeof core.context?.session?.getMsgService()?.queryMsgsWithFilterEx === 'function', images: !!core.apis?.FileApi } });
      return;
    }
    if (req.method !== 'POST' || req.url !== '/query') { send(404, { error: 'not_found' }); return; }
    if (busy) { send(409, { error: 'busy' }); return; }
    let size = 0;
    let acquired = false;
    const parts = [];
    try {
      for await (const part of req) {
        size += part.length;
        if (size > 16384) { send(413, { error: 'request_too_large' }); return; }
        parts.push(part);
      }
      const p = JSON.parse(Buffer.concat(parts).toString('utf8'));
      if (!p || typeof p !== 'object') fail('invalid_request');
      if (busy) { send(409, { error: 'busy' }); return; }
      busy = true;
      acquired = true;
      const before = account(core).uin;
      if (!account(core).online) fail('offline');
      if (!decimal(before) || before === '0') fail('offline');
      if (p.account !== before) fail('account_changed');
      const count = p.count ?? 100;
      if (!Number.isInteger(count) || count < 1 || count > 2000) fail('invalid_count');
      // One pacing budget covers history, groups and media from every backend
      // client. Hold the gate while waiting; a client timeout never adds work.
      const delay = nextQueryAt - performance.now();
      if (delay > 0) await new Promise(resolve => setTimeout(resolve, delay));
      if (account(core).uin !== before) fail('account_changed');
      if (!account(core).online) fail('offline');
      nextQueryAt = performance.now() + 500;
      let result;
      if (p.op === 'groups') {
        result = await core.apis.GroupApi.getGroups(false);
      } else {
        if (!decimal(p.group)) fail('invalid_group');
        const peer = { chatType: 2, peerUid: p.group, guildId: '' };
        const service = core.context.session.getMsgService();
        if (p.op === 'history') {
          if (!Number.isSafeInteger(p.start) || !Number.isSafeInteger(p.end) || p.start < 0 || p.end < p.start || !decimal(p.cursor || '0')) fail('invalid_range');
          result = await service.queryMsgsWithFilterEx('0', '0', p.cursor || '0', {
            chatInfo: peer, filterMsgType: [], filterSendersUid: [],
            filterMsgFromTime: String(p.start), filterMsgToTime: String(p.end),
            isReverseOrder: p.ascending === true, isIncludeCurrent: true, pageLimit: count,
          });
        } else if (p.op === 'historyById') {
          if (!decimal(p.message)) fail('invalid_message');
          result = await service.getMsgsIncludeSelf(peer, p.message, count, true);
        } else if (p.op === 'message') {
          if (!decimal(p.message)) fail('invalid_message');
          result = await service.getMsgsByMsgId(peer, [p.message]);
        } else if (p.op === 'members') {
          result = await core.context.session.getGroupService().getAllMemberList(p.group, false);
        } else if (p.op === 'forwards') {
          if (!decimal(p.root) || !decimal(p.message)) fail('invalid_message');
          result = await service.getMultiMsg(peer, p.root, p.message);
        } else if (p.op === 'image') {
          if (!decimal(p.message) || typeof p.md5 !== 'string' || !/^[a-fA-F0-9]{32}$/.test(p.md5)) fail('invalid_image');
          const raw = await service.getMsgsByMsgId(peer, [p.message]);
          const code = raw.result && typeof raw.result === 'object' ? raw.result.result ?? raw.result.errCode : raw.result ?? raw.errCode;
          if (code !== undefined && ![0, 2004000].includes(Number(code))) fail('image_not_found');
          const msg = (raw.msgList || raw.result?.msgList || []).find(x => String(x.msgId) === p.message);
          if (!msg || String(msg.peerUid) !== p.group || msg.chatType !== 2) fail('image_not_found');
          const element = msg?.elements?.find(x => x.picElement?.md5HexStr?.toLowerCase() === p.md5.toLowerCase());
          if (!element || !decimal(String(element.elementId))) fail('image_not_found');
          // URL and local path stay on the private backend connection.
          let url = '', path = '';
          // Downloads use QQ first. Resolve access URLs only when explicitly
          // requested (or by an older URL-only client).
          if (p.url === true || p.download !== true) {
            try { url = await imageUrl(element.picElement, before); } catch {}
          }
          if (p.download === true) {
            const timeout = Number.isInteger(p.downloadTimeoutMs)
              ? Math.max(1000, Math.min(60000, p.downloadTimeoutMs)) : 60000;
            try { path = await core.apis.FileApi.downloadMedia(p.message, 2, p.group, String(element.elementId), '', '', timeout); } catch {}
          }
          const pic = element.picElement;
          result = { url, path,
            binding: { account: before, group: p.group, message: p.message,
              element: String(element.elementId), md5: p.md5.toLowerCase() },
            picture: { md5HexStr: pic.md5HexStr, picType: pic.picType,
              picWidth: pic.picWidth, picHeight: pic.picHeight } };
        } else fail('unsupported_operation');
      }
      if (account(core).uin !== before) fail('account_changed');
      send(200, { result });
    } catch (e) {
      // Native error messages may contain signed URLs or message bodies.
      send(502, { error: ['offline', 'account_changed', 'image_not_found'].includes(e.code) ? e.code : 'native_query_failed' });
    } finally {
      if (acquired) busy = false; // held until native Promise settles, even after client timeout
    }
  };
}

export function resolveBridgeConfig(pluginPath, env = process.env) {
  const file = join(pluginPath, 'bridge.json');
  let cfg = {};
  if (existsSync(file)) {
    cfg = JSON.parse(readFileSync(file, 'utf8'));
    if (!cfg || typeof cfg !== 'object' || Array.isArray(cfg)) fail('invalid_configuration');
  } else if (!env?.GROUPRECAP_NAPCAT_TOKEN) {
    fail('invalid_configuration');
  }
  const token = String(env?.GROUPRECAP_NAPCAT_TOKEN ?? cfg.token ?? '').trim();
  if (!/^[a-f0-9]{64}$/.test(token)) fail('invalid_configuration');
  const host = String(env?.GROUPRECAP_NAPCAT_HOST ?? cfg.host ?? '127.0.0.1').trim() || '127.0.0.1';
  if (/[\s\0]/.test(host) || host.length > 255) fail('invalid_configuration');
  const rawPort = env?.GROUPRECAP_NAPCAT_PORT ?? cfg.port ?? 0;
  let port;
  if (typeof rawPort === 'number') {
    port = rawPort;
  } else if (typeof rawPort === 'string') {
    const trimmed = rawPort.trim();
    if (trimmed === '') port = 0;
    else if (/^[0-9]{1,5}$/.test(trimmed)) port = Number(trimmed);
    else fail('invalid_configuration');
  } else {
    fail('invalid_configuration');
  }
  if (!Number.isInteger(port) || port < 0 || port > 65535) fail('invalid_configuration');
  const endpoint = String(env?.GROUPRECAP_NAPCAT_ENDPOINT ?? cfg.endpoint ?? '').trim();
  return { token, host, port, endpoint };
}

export async function plugin_init(ctx) {
  const cfg = resolveBridgeConfig(ctx.pluginPath);
  server = http.createServer(makeHandler(ctx.core, cfg.token));
  server.requestTimeout = 15000;
  server.headersTimeout = 10000;
  server.maxConnections = 8;
  await new Promise((resolve, reject) => {
    server.once('error', reject);
    server.listen(cfg.port, cfg.host, resolve);
  });
  const addr = server.address();
  const boundPort = typeof addr === 'object' && addr ? addr.port : cfg.port;
  if (cfg.endpoint) {
    const endpoint = { service: 'groupreport-napcat', protocol: 1, host: cfg.host, port: boundPort, instance: randomUUID(), pid: process.pid };
    writeFileSync(cfg.endpoint + '.tmp', JSON.stringify(endpoint), { mode: 0o600 });
    renameSync(cfg.endpoint + '.tmp', cfg.endpoint);
    server.on('close', () => { try { unlinkSync(cfg.endpoint); } catch {} });
  }
  ctx.logger?.info(`GroupRecap connection ready on ${cfg.host}:${boundPort}`);
}
export async function plugin_cleanup() {
  server?.closeAllConnections();
  await new Promise(resolve => server ? server.close(resolve) : resolve());
}
