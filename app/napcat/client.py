"""Private, loopback-only client for the GroupRecap NapCat plugin."""
from __future__ import annotations

import json
from pathlib import Path

import httpx


class ConnectionError(ValueError):
    pass


class BridgeBusy(ConnectionError):
    pass


class BridgeTimeout(ConnectionError):
    pass


class LoginRequired(ConnectionError):
    pass


class AccountChanged(ValueError):
    pass


class NativeError(ValueError):
    pass


class Client:
    def __init__(self, root: Path):
        self.root = root
        self.http = httpx.Client(trust_env=False, timeout=190, follow_redirects=False)

    def close(self):
        self.http.close()

    def _request(self, method, route, body=None, request_timeout=190):
        try:
            cfg = json.loads((self.root / 'connection.json').read_text(encoding='utf-8'))
            ep = json.loads((self.root / 'endpoint.json').read_text(encoding='utf-8'))
            port = ep['port']
            if type(port) is not int or not 1 <= port <= 65535 or ep.get('service') != 'groupreport-napcat':
                raise ValueError()
            with self.http.stream(method, f'http://127.0.0.1:{port}{route}', json=body,
                                  headers={'Authorization': 'Bearer ' + cfg['token']}, timeout=3 if route == '/status' else request_timeout) as response:
                data = bytearray()
                for block in response.iter_bytes():
                    data.extend(block)
                    if len(data) > 48 * 1024 * 1024:
                        raise NativeError('消息页过大，请缩小页面后重试')
                result = json.loads(data)
                if result.get('error') == 'account_changed':
                    raise AccountChanged('登录账号已更换，停止任务以保护原账号缓存')
                if response.status_code == 409:
                    raise BridgeBusy('上一次 NapCat 查询仍在处理')
                if result.get('error') == 'offline':
                    raise LoginRequired('QQ 已断线，请在 QQ 窗口登录或完成验证后续传')
                if response.status_code == 403:
                    raise AccountChanged('NapCat 本机连接凭证未通过校验，请检查连接后续传')
                if response.status_code == 413:
                    raise NativeError('消息页过大，请缩小页面后重试')
                if response.status_code != 200:
                    raise NativeError('NapCat 查询未成功，已保留断点')
                return result
        except httpx.TimeoutException:
            raise BridgeTimeout('NapCat 本机连接超时') from None
        except (OSError, KeyError, json.JSONDecodeError, httpx.HTTPError):
            raise ConnectionError('NapCat 尚未连接，请检查运行状态并登录 QQ') from None

    def status(self):
        result = self._request('GET', '/status')
        if result.get('service') != 'groupreport-napcat' or result.get('protocol') != 1:
            raise ConnectionError('NapCat 连接版本不兼容，请重新准备运行环境')
        return result

    def query(self, op, account, *, request_timeout=190, **params):
        return self._request('POST', '/query', dict(op=op, account=account, **params), request_timeout)['result']


def page(value):
    if isinstance(value, dict) and isinstance(value.get('result'), dict):
        value = value['result']
    if not isinstance(value, dict) or not isinstance(value.get('msgList'), list):
        raise NativeError('历史查询没有返回有效消息页，保留断点')
    try:
        code = int(value.get('result', value.get('errCode', 0)))
    except (ValueError, TypeError):
        raise NativeError('历史查询结果码无效') from None
    if code not in (0, 2004000):
        raise NativeError(f'QQ 历史查询未完成（代码 {code}），保留断点')
    return value['msgList'], code == 2004000
