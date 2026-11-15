"""Provider errors remain useful without returning secrets or raw request dumps."""
import json
from types import SimpleNamespace
from urllib.parse import quote

import httpx
import pytest
from openai import APIConnectionError, APIStatusError, APITimeoutError

from app.deliver.ai_errors import GenerationError, provider_error
from tests.test_api import api as api


@pytest.mark.parametrize(('status', 'hint'), [(400, '参数'), (401, '密钥'), (402, '余额'),
    (403, '拒绝'), (404, '不存在'), (429, '限流'), (500, '内部错误'), (502, '网关'), (503, '不可用'), (504, '超时')])
def test_status_body_code_and_request_id_are_visible(status, hint):
    error = APIStatusError('raw SDK body must not be dumped', response=httpx.Response(status,
        request=httpx.Request('POST', 'https://provider.test/v1/chat/completions'), headers={'x-request-id': 'req-test-123'}),
        body={'error': {'message': 'Selected model has no available channels', 'code': 'model_unavailable', 'type': 'upstream_error'}})
    result = provider_error(error, api_key='TEST_SECRET', timeout=90)
    assert isinstance(result, GenerationError)
    text = str(result)
    assert f'HTTP {status}' in text and hint in text
    assert 'Selected model has no available channels' in text
    assert 'model_unavailable' in text and 'upstream_error' in text and 'req-test-123' in text
    assert 'raw SDK' not in text and 'provider.test' not in text
    assert 'Selected model' not in result.summary


@pytest.mark.parametrize(('cause_type', 'hint'), [(httpx.ReadTimeout, '等待模型响应'), (httpx.ConnectTimeout, '建立连接')])
def test_timeout_identifies_phase_and_configured_limit(cause_type, hint):
    error = APITimeoutError(request=httpx.Request('POST', 'https://provider.test'))
    error.__cause__ = cause_type('timed out')
    text = str(provider_error(error, api_key='TEST_SECRET', timeout=90))
    assert hint in text and '90 秒' in text and '超时' in text
    assert 'provider.test' not in text and 'APITimeoutError' in text


def test_connection_error_explains_dns_cause_without_echoing_url():
    error = APIConnectionError(request=httpx.Request('POST', 'https://provider.test'))
    error.__cause__ = httpx.ConnectError('[Errno 11001] getaddrinfo failed: https://provider.test/?key=TEST_SECRET')
    text = str(provider_error(error, api_key='TEST_SECRET', timeout=90))
    assert '无法连接' in text and 'getaddrinfo failed' in text and '11001' in text
    assert 'provider.test' not in text and 'TEST_SECRET' not in text


def test_only_allowlisted_error_fields_are_shown_and_sensitive_strings_are_redacted():
    key = 'sk-test/+secret'
    body = {'error': {'message': f'bad key {key} {quote(key, safe="")} Bearer hidden-token https://user:pass@provider.test/x?api_key=secret',
                      'code': 'invalid_api_key', 'type': 'auth_error', 'request': {'messages': 'PRIVATE_PROMPT'}}}
    error = APIStatusError('PRIVATE_EXCEPTION_DUMP', response=httpx.Response(401, request=httpx.Request('POST', 'https://provider.test')), body=body)
    result = provider_error(error, api_key=key, timeout=90)
    text = str(result)
    assert 'invalid_api_key' in text and '密钥已隐藏' in text
    assert all(s not in text for s in (key, quote(key, safe=''), 'hidden-token', 'provider.test', 'PRIVATE_PROMPT', 'PRIVATE_EXCEPTION_DUMP'))
    assert 'bad key' not in result.summary


def test_string_json_body_and_html_error_message_are_handled():
    error = RuntimeError('do not echo arbitrary exception content')
    error.status_code = 502
    error.body = json.dumps({'error': {'message': '<html><body>gateway failed</body></html>'}})
    text = str(provider_error(error, api_key='TEST_SECRET', timeout=90))
    assert 'HTTP 502' in text and 'HTML 页面' in text and '<html>' not in text
    assert 'arbitrary exception' not in text
    error.body = 'Upstream service is overloaded'
    assert 'Upstream service is overloaded' in str(provider_error(error, api_key='TEST_SECRET', timeout=90))


def test_diagnostics_are_bounded_even_if_provider_message_is_huge():
    error = RuntimeError()
    error.body = {'message': 'x'*10000}
    assert len(str(provider_error(error, api_key='TEST_SECRET', timeout=90))) < 1000


def test_api_returns_diagnostics_but_ledger_does_not_store_provider_prose(api, monkeypatch):
    from tests.test_ai_cost import fixture_context
    import sys
    _, ctx, task = fixture_context(api)
    def fail(**kwargs):
        raise APIStatusError('private raw dump', response=httpx.Response(503,
            request=httpx.Request('POST', 'https://provider.test'), headers={'x-request-id': 'req-503'}),
            body={'error': {'message': 'No available channel for this model', 'code': 'no_channel'}})
    monkeypatch.setitem(sys.modules, 'openai', SimpleNamespace(OpenAI=fail))
    response = api.client.post('/api/ai/modules', json={**ctx, 'tasks': [task['id']]}, headers={'X-API-Key': 'TEST_SECRET'})
    assert response.status_code == 502
    assert 'HTTP 503' in response.text and 'No available channel' in response.text and 'req-503' in response.text
    history = api.client.get('/api/ai/usage').json()
    row = history['records'][0]
    assert row['status'] == 'failed' and 'HTTP 503' in row['error']
    encoded = json.dumps(history)
    assert all(s not in encoded for s in ('No available channel', 'private raw dump', 'provider.test', 'TEST_SECRET'))
