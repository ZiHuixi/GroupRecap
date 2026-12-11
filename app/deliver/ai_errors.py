"""Readable provider diagnostics without echoing credentials or request payloads."""
from __future__ import annotations

import json
import re
from typing import Literal
from urllib.parse import quote


class GenerationError(ValueError):
    def __init__(self, message: str, *, summary: str, provider_status=None):
        super().__init__(message)
        # Provider prose is displayed to the user, but never saved in the ledger:
        # some gateways include parts of the submitted prompt in their message.
        self.summary = summary
        self.provider_status = provider_status


def _clean(value, api_key, limit=500):
    if not isinstance(value, (str, int)) or isinstance(value, bool):
        return ''
    text = str(value)
    for secret in (api_key, quote(api_key, safe='')):
        if secret:
            text = text.replace(secret, '[密钥已隐藏]')
    text = re.sub(r'\b[a-z][a-z0-9+.-]*://[^\s<>"\']+', '[地址已隐藏]', text, flags=re.I)
    text = re.sub(r'(?i)\bBearer\s+[^\s,;"\']+', 'Bearer [密钥已隐藏]', text)
    text = re.sub(r'\bsk-[\w-]+', '[密钥已隐藏]', text)
    text = re.sub(r'(?i)((?:api[_-]?key|authorization|token|secret)\s*[=:]\s*)[^\s,;"\']+', r'\1[密钥已隐藏]', text)
    text = re.sub(r'[\x00-\x1f\x7f-\x9f]', ' ', text)
    text = ' '.join(text.split())
    if re.search(r'<(?:!doctype|html|head|body)\b', text, re.I):
        return '接口返回了 HTML 页面，可能是网关错误或接口地址指向了网页。'
    return text[:limit] + ('…' if len(text) > limit else '')


def provider_error(error, *, api_key, timeout, operation: Literal['generation', 'connection_test', 'model_list'] = 'generation'):
    """Extract allowlisted SDK fields; never serialize exceptions or raw responses."""
    status = getattr(error, 'status_code', None)
    status = status if type(status) is int else None
    chain, current = [], error
    while current is not None and len(chain) < 6 and all(current is not e for e in chain):
        chain.append(current)
        current = current.__cause__ or current.__context__
    kinds = {c.__name__ for e in chain for c in type(e).__mro__}
    timeout_failure = bool(kinds & {'APITimeoutError', 'TimeoutException', 'ReadTimeout', 'ConnectTimeout', 'TimeoutError'})
    connection_failure = bool(kinds & {'APIConnectionError', 'ConnectError', 'ConnectionError', 'ProxyError'})
    action = {'generation': 'AI 生成失败', 'connection_test': '测试连接失败', 'model_list': '获取模型失败'}[operation]
    if status:
        hint = {400: '服务商拒绝请求参数', 401: '密钥无效或已失效', 402: '服务商账户余额或额度不足',
                403: '服务商拒绝访问', 404: '模型或接口地址不存在', 408: '服务商等待请求超时',
                413: '请求内容超过服务商大小限制', 422: '服务商不接受当前请求参数',
                429: '服务商限流或额度不足', 500: '服务商内部错误', 502: '服务商网关错误',
                503: '服务商暂时不可用', 504: '服务商网关等待上游超时', 522: '服务商网关连接上游失败或超时'}.get(status, '服务商返回请求错误')
        headline = f'{action}：{hint}（HTTP {status}）'
        advice = ('检查模型名、接口地址和该模型支持的参数。' if status in (400, 404, 413, 422) else
                  '检查密钥及该模型的访问权限。' if status in (401, 403) else
                  '检查余额、配额和并发限制，稍后再继续。' if status in (402, 429) else
                  '可稍后继续，或检查服务商的服务状态。')
    elif timeout_failure:
        phase = '建立连接' if 'ConnectTimeout' in kinds else '等待模型响应' if 'ReadTimeout' in kinds else '请求'
        headline = f'{action}：{phase}超时（配置超时 {timeout:g} 秒）'
        advice = '服务商未在超时限制内完成响应，可稍后继续或换用响应更快的模型。'
    elif connection_failure:
        headline = f'{action}：无法连接到模型服务'
        advice = '检查接口地址、网络和代理设置。'
    else:
        headline = f'{action}：模型请求发生异常'
        advice = '检查接口配置或服务商状态后继续。'
    if operation == 'model_list' and status == 404:
        advice = '检查兼容接口地址，并确认服务商支持 GET /models。'

    body = getattr(error, 'body', None)
    if isinstance(body, str):
        try:
            body = json.loads(body)
        except ValueError:
            pass
    payload = body.get('error', body) if isinstance(body, dict) else body if isinstance(body, str) else None
    message = payload.get('message') if isinstance(payload, dict) else payload
    message = _clean(message, api_key)
    details = []
    for label, field in (('错误码', 'code'), ('错误类型', 'type')):
        value = _clean(payload.get(field) if isinstance(payload, dict) else getattr(error, field, None), api_key, 120)
        if value:
            details.append(f'{label}：{value}')
    request_id = getattr(error, 'request_id', None)
    if not request_id:
        response = getattr(error, 'response', None)
        headers = getattr(response, 'headers', {})
        request_id = headers.get('x-request-id') or headers.get('request-id')
    request_id = _clean(request_id, api_key, 120)
    if request_id:
        details.append('请求 ID：' + request_id)
    # SDK class names and transport causes identify DNS/TLS/proxy failures without
    # dumping request headers, full URLs, response bodies, or prompt-bearing str(e).
    exception_type = type(error).__name__
    details.append('异常类型：' + exception_type)
    if len(chain) > 1:
        cause = chain[-1]
        details.append('底层原因：' + type(cause).__name__ + ' · ' + _clean(str(cause), api_key, 240))
    display = [headline, '失败阶段：向模型服务发送请求 / 等待响应']
    display.append('服务商说明：' + (message or '服务商未返回可读的错误说明。'))
    display.extend(details)
    display.append(advice)
    if operation == 'generation':
        display.append('原有文案已保留。')
    # Keep headline and exception class are persisted; even cause text can echo
    # proxy credentials or request content that should stay out of the ledger.
    sub_reason = ('ai_http_error' if status else
                  'ai_timeout' if timeout_failure else
                  'ai_connection_error' if connection_failure else
                  'ai_unexpected_error')
    from ..infra.diagnostics import error_evidence, merge_evidence
    err = GenerationError('\n'.join(display), summary=headline + '\n异常类型：' + exception_type,
                          provider_status=status)
    err.evidence = merge_evidence(
        {'subReason': sub_reason, 'failureStage': 'ai_request', 'providerHttpStatus': status},
        error_evidence(error),
    )
    return err
