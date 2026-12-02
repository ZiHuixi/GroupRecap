"""AI settings calls use the provider API without saving any report data."""
import json

import httpx
import openai
import pytest

from tests.test_api import api as api


ENDPOINT = '/api/ai/test-connection'
MODELS_ENDPOINT = '/api/ai/models'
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


@pytest.mark.parametrize(('body', 'url'), [
    ({}, 'https://api.openai.com/v1/models'),
    ({'base_url': 'https://generativelanguage.googleapis.com/v1beta/openai/'},
     'https://generativelanguage.googleapis.com/v1beta/openai/models'),
    ({'base_url': 'https://relay.test/api/v1'}, 'https://relay.test/api/v1/models'),
])
def test_fetch_models_returns_only_unique_usable_ids(api, provider, body, url):
    def list_models(request):
        assert request.method == 'GET' and str(request.url) == url
        assert request.headers['Authorization'] == 'Bearer TEST_KEY'
        assert not request.content
        return httpx.Response(200, json={'data': [
            {'id': 'provider/model-z', 'description': 'irrelevant metadata'},
            {'id': 'model-a'}, {'id': 'model-a'}, {'id': ' '}, {'id': 'x' * 121}, {},
        ]})

    with provider(list_models):
        response = api.client.post(MODELS_ENDPOINT, json=body, headers=HEADERS)
    assert response.status_code == 200 and response.json() == {'models': ['model-a', 'provider/model-z']}
    assert not api.client.get('/api/ai/usage').json()['records']


def test_fetch_models_accepts_empty_list(api, provider):
    with provider(lambda request: httpx.Response(200, json={'data': []})):
        response = api.client.post(MODELS_ENDPOINT, json={}, headers=HEADERS)
    assert response.status_code == 200 and response.json() == {'models': []}


@pytest.mark.parametrize(('status', 'payload', 'message'), [
    (401, {'error': {'message': 'Invalid token TEST_KEY'}}, 'HTTP 401'),
    (404, {'error': {'message': 'Not available'}}, 'GET /models'),
    (200, {}, '没有返回可读取的模型列表'),
    (200, {'data': [{'id': ''}]}, '没有可填写的模型名称'),
])
def test_fetch_models_reports_provider_or_format_errors(api, provider, status, payload, message):
    with provider(lambda request: httpx.Response(status, json=payload)):
        response = api.client.post(MODELS_ENDPOINT, json={}, headers=HEADERS)
    assert response.status_code == 502
    assert '获取模型失败' in response.json()['detail'] and message in response.json()['detail']
    assert 'TEST_KEY' not in response.text


def test_fetch_models_validates_key_and_address_without_sending_a_request(api, provider):
    with provider(lambda request: pytest.fail('Invalid settings must be rejected before a provider request')):
        assert api.client.post(MODELS_ENDPOINT, json={}).status_code == 400
        response = api.client.post(MODELS_ENDPOINT, json={'base_url': 'https://user:secret@relay.test/v1'}, headers=HEADERS)
    assert response.status_code == 400 and 'secret' not in response.text
