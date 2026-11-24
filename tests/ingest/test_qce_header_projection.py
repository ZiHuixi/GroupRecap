"""QCE headers can be projected without loading the message list."""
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


def test_projection_preserves_stream_parser_errors(tmp_path):
    from ijson.common import IncompleteJSONError
    path = tmp_path / 'truncated.json'
    path.write_bytes(b'{"messages": [')
    with pytest.raises(IncompleteJSONError):
        _read_header(str(path))
