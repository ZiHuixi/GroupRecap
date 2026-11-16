"""Native evidence loading must not scan absent QCE-only headers."""
import json

import pytest

from app.ingest.qce import _read_header


def test_header_projection_includes_fields_after_messages(tmp_path):
    path = tmp_path / 'chat.json'
    value = {'messages': [{'content': {'text': 'metadata is not a top-level header'}}],
             'chatInfo': {'name': '群'}, 'metadata': {'nested': {'values': [1, 2, None]}},
             'statistics': {'senders': []}, 'exportOptions': {}}
    path.write_text(json.dumps(value), encoding='utf8')
    assert _read_header(str(path)) == {key: value[key] for key in ('chatInfo', 'metadata', 'statistics', 'exportOptions')}
    assert _read_header(str(path), keys=('chatInfo', 'metadata')) == {key: value[key] for key in ('chatInfo', 'metadata')}


def test_native_loader_only_requests_native_headers(tmp_path, monkeypatch):
    import app.ingest.qce as qce
    from app.ingest.napcat import load_native
    path = tmp_path / 'native.json'
    path.write_text(json.dumps({'source': 'napcat', 'messages': [],
        'chatInfo': {'peerUid': 'test'}, 'metadata': {}}), encoding='utf8')
    original = qce._read_header
    requested = []
    def header(path, *, keys):
        requested.extend(keys)
        return original(path, keys=keys)
    monkeypatch.setattr(qce, '_read_header', header)
    assert not load_native(str(path)).messages
    assert requested == ['chatInfo', 'metadata']


def test_projection_preserves_stream_parser_errors(tmp_path):
    from ijson.common import IncompleteJSONError
    path = tmp_path / 'truncated.json'
    path.write_bytes(b'{"messages": [')
    with pytest.raises(IncompleteJSONError):
        _read_header(str(path))
