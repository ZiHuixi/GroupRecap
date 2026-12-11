"""Private, loopback-only client for the GroupRecap NapCat plugin."""
from __future__ import annotations

import json
from pathlib import Path

import httpx

from .bridge import client_target
from ..infra.diagnostics import error_evidence, merge_evidence


class _ClientError(ValueError):
    def __init__(self, message, *, evidence=None):
        super().__init__(message)
        self.evidence = dict(evidence) if evidence else {}


class ConnectionError(_ClientError):
    pass


class BridgeBusy(ConnectionError):
    def __init__(self, message, *, evidence=None):
        super().__init__(message, evidence=merge_evidence(evidence, {'subReason': 'bridge_busy', 'failureStage': 'bridge_request'}))


class BridgeTimeout(ConnectionError):
    def __init__(self, message, *, evidence=None):
        super().__init__(message, evidence=merge_evidence(evidence, {'subReason': 'bridge_timeout', 'failureStage': 'bridge_request'}))


class LoginRequired(ConnectionError):
    def __init__(self, message, *, evidence=None):
        super().__init__(message, evidence=merge_evidence(evidence, {'subReason': 'login_required', 'failureStage': 'bridge_request'}))


class AccountChanged(_ClientError):
    def __init__(self, message, *, evidence=None):
        super().__init__(message, evidence=merge_evidence(evidence, {'subReason': 'account_changed', 'failureStage': 'bridge_request'}))


class NativeError(_ClientError):
    def __init__(self, message, *, evidence=None):
        super().__init__(message, evidence=merge_evidence(evidence, {'subReason': 'native_query_failed', 'failureStage': 'bridge_request'}))


class Client:
    def __init__(self, root: Path):
        self.root = root
        self.http = httpx.Client(trust_env=False, timeout=190, follow_redirects=False)

    def close(self):
        self.http.close()

    def _request(self, method, route, body=None, request_timeout=190):
        try:
            base_url, token = client_target(self.root)
            with self.http.stream(method, f'{base_url}{route}', json=body,
                                  headers={'Authorization': 'Bearer ' + token}, timeout=3 if route == '/status' else request_timeout) as response:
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
                    raise AccountChanged(
                        'NapCat 本机连接凭证未通过校验，请检查连接后续传',
                        evidence={'subReason': 'bridge_token_rejected', 'failureStage': 'bridge_request',
                                  'providerHttpStatus': 403},
                    )
                if response.status_code == 413:
                    raise NativeError(
                        '消息页过大，请缩小页面后重试',
                        evidence={'subReason': 'bridge_http_error', 'failureStage': 'bridge_request',
                                  'providerHttpStatus': 413},
                    )
                if response.status_code != 200:
                    raise NativeError(
                        'NapCat 查询未成功，已保留断点',
                        evidence={'subReason': 'bridge_http_error', 'failureStage': 'bridge_request',
                                  'providerHttpStatus': response.status_code},
                    )
                return result
        except httpx.TimeoutException as error:
            raise BridgeTimeout(
                'NapCat 本机连接超时',
                evidence=merge_evidence({'subReason': 'bridge_timeout', 'failureStage': 'bridge_request'},
                                        error_evidence(error)),
            ) from None
        except (OSError, KeyError, json.JSONDecodeError, httpx.HTTPError) as error:
            sub = 'bridge_invalid_response' if isinstance(error, (KeyError, json.JSONDecodeError)) else 'bridge_unreachable'
            raise ConnectionError(
                'NapCat 尚未连接，请检查运行状态并登录 QQ',
                evidence=merge_evidence({'subReason': sub, 'failureStage': 'bridge_request'},
                                        error_evidence(error)),
            ) from None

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
