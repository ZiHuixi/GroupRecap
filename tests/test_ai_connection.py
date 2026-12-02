"""The settings probe exercises Chat Completions without saving any report data."""
import json

import httpx
import openai
import pytest

from tests.test_api import api as api


ENDPOINT = '/api/ai/test-connection'
HEADERS = {'X-API-Key': 'TEST_KEY'}


@pytest.fixture
def provider(monkeypatch):
    def mock(handler):
        client_class = openai.OpenAI
        client = httpx.Client(transport=httpx.MockTransport(handler))
        monkeypatch.setattr(openai, 'OpenAI', lambda **kwargs: client_class(**kwargs, http_client=client))
        return client

    return mock


@pytest.mark.parametrize(('body', 'url', 'model'), [
    ({}, 'https://api.openai.com/v1/chat/completions', 'gpt-4o-mini'),
    ({'base_url': 'https://generativelanguage.googleapis.com/v1beta/openai/', 'model': 'gemini-example'},
     'https://generativelanguage.googleapis.com/v1beta/openai/chat/completions', 'gemini-example'),
    ({'base_url': 'https://relay.test/api/v1', 'model': 'google/gemini-example'},
     'https://relay.test/api/v1/chat/completions', 'google/gemini-example'),
])
def test_connection_uses_current_values_and_fixed_prompt(api, provider, body, url, model):
    def complete(request):
        assert request.method == 'POST' and str(request.url) == url
        assert request.headers['Authorization'] == 'Bearer TEST_KEY'
        assert json.loads(request.content) == {
            'model': model, 'messages': [{'role': 'user', 'content': 'Reply with OK only.'}],
        }
        return httpx.Response(200, json={'choices': [{'message': {'content': 'OK'}}]})

    with provider(complete):
        response = api.client.post(ENDPOINT, json={**body, 'report_id': 'unused'}, headers=HEADERS)
    assert response.status_code == 200 and response.json() == {'ok': True}
    assert not api.client.get('/api/ai/usage').json()['records']


@pytest.mark.parametrize(('status', 'payload', 'message'), [
    (401, {'error': {'message': 'Invalid token TEST_KEY'}}, 'HTTP 401'),
    (200, {'choices': []}, 'Chat Completions'),
    (200, {'choices': [{'message': {'content': ' '}}]}, '没有返回文本'),
])
def test_connection_rejects_invalid_keys_or_responses(api, provider, status, payload, message):
    with provider(lambda request: httpx.Response(status, json=payload)):
        response = api.client.post(ENDPOINT, json={}, headers=HEADERS)
    assert response.status_code == 502
    assert '测试连接失败' in response.json()['detail'] and message in response.json()['detail']
    assert 'TEST_KEY' not in response.text


def test_connection_validates_credentials_and_address_before_contacting_provider(api, provider):
    with provider(lambda request: pytest.fail('Invalid settings must be rejected before a provider request')):
        assert api.client.post(ENDPOINT, json={}).status_code == 400
        response = api.client.post(ENDPOINT, json={'base_url': 'file:///example'}, headers=HEADERS)
    assert response.status_code == 400 and 'HTTP(S)' in response.json()['detail']
