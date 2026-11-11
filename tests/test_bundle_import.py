"""Synthetic split-export contracts: completeness, ordering, overlap and reanalysis."""
from copy import deepcopy
import io
import json
from pathlib import Path
import zipfile

from fastapi.testclient import TestClient
import pytest

from app.ingest.bundle import merge_exports
from app.ingest.qce import load_export
from app.server import create_app
from tests._helpers import leaderboard_fixture, write_export


def make_parts(root, *, overlap=True):
    raw_path = write_export(root, leaderboard_fixture())
    payload = json.loads(raw_path.read_text(encoding='utf-8'))
    messages = payload.pop('messages')
    paths = []
    cut = max(1, len(messages)//2)
    for index, rows in enumerate((messages[:cut], messages[cut-1 if overlap else cut:])):
        directory = root / f'part-{index}'
        (directory / 'chunks').mkdir(parents=True)
        chunk = directory / 'chunks/c000001.jsonl'
        # Deliberately reverse file order: the merge must restore chronology.
        chunk.write_text(''.join(json.dumps(row,ensure_ascii=False)+'\n' for row in reversed(rows)), encoding='utf-8')
        header = deepcopy(payload)
        header['statistics'] = {'totalMessages': len(rows)}
        header['chunked'] = {'format':'jsonl','chunks':[{'relativePath':'chunks/c000001.jsonl',
            'count':len(rows),'bytes':chunk.stat().st_size}]}
        path = directory / 'manifest.json'
        path.write_text(json.dumps(header), encoding='utf-8')
        paths.append(path)
    raw_path.unlink()
    return messages, paths


def test_directory_merge_deduplicates_by_identity_but_preserves_identical_messages(tmp_path):
    messages, paths = make_parts(tmp_path)
    merged = tmp_path / 'merged.json'
    info = merge_exports([tmp_path], merged)
    assert info['duplicateMessages'] == 1 and info['messages'] == len(messages)
    export = load_export(str(merged))
    assert len(export.messages) == len(messages)
    assert [m.timestamp_ms for m in export.messages] == sorted(m.timestamp_ms for m in export.messages)
    # Same text from different message IDs is normal conversation, not a duplicate.
    assert len({m.message_id for m in export.messages}) == len(messages)
    assert load_export(str(paths[0])).meta.raw['groupReportImport']['parts'] == 1


@pytest.mark.parametrize('damage', ['missing','count','size','path','group','conflict','line'])
def test_invalid_split_input_does_not_publish_partial_merge(tmp_path, damage):
    messages, paths = make_parts(tmp_path)
    header=json.loads(paths[1].read_text(encoding='utf-8'))
    chunk=paths[1].parent/'chunks/c000001.jsonl'
    if damage=='missing': chunk.unlink()
    elif damage=='count': header['chunked']['chunks'][0]['count']+=1
    elif damage=='size': header['chunked']['chunks'][0]['bytes']+=1
    elif damage=='path': header['chunked']['chunks'][0]['relativePath']='../../outside.jsonl'
    elif damage=='group': header['chatInfo']['peerUid']='another-group'
    elif damage in ('conflict','line'):
        rows=chunk.read_text(encoding='utf-8').splitlines()
        if damage=='line': rows[0]='{broken'
        else:
            row=json.loads(rows[-1]);row['timestamp']+=1;rows[-1]=json.dumps(row)
        chunk.write_text('\n'.join(rows)+'\n',encoding='utf-8')
        header['chunked']['chunks'][0]['bytes']=chunk.stat().st_size
    paths[1].write_text(json.dumps(header),encoding='utf-8')
    target=tmp_path/'target.json'
    with pytest.raises(ValueError): merge_exports(paths,target)
    assert not target.exists()


def test_folder_upload_and_zip_roundtrip_reanalysis(tmp_path):
    source=tmp_path/'source';source.mkdir()
    messages,_=make_parts(source)
    files=[('file',(p.relative_to(source).as_posix(),p.read_bytes())) for p in source.rglob('*') if p.is_file()]
    with TestClient(create_app(str(tmp_path/'data'))) as client:
        response=client.post('/api/analysis/sync',files=files)
        assert response.status_code==200,response.text
        result=response.json()
        assert result['group']['totalMessages']==len(messages)
        again=client.post(f'/api/analysis/{result["analysisId"]}/reanalyze',json={'changes':{'time.night':{'night.start_hour':1}}})
        assert again.status_code==200,again.text
        assert again.json()['group']['totalMessages']==len(messages)
        buffer=io.BytesIO()
        with zipfile.ZipFile(buffer,'w',compression=zipfile.ZIP_DEFLATED) as archive:
            for p in source.rglob('*'):
                if p.is_file():archive.write(p,p.relative_to(source))
        zipped=client.post('/api/analysis/sync',files={'file':('export.zip',buffer.getvalue())})
        assert zipped.status_code==200,zipped.text
        assert zipped.json()['measures']==result['measures']


def test_zip_path_escape_and_manifest_only_are_rejected(tmp_path):
    source=tmp_path/'source';source.mkdir()
    _,paths=make_parts(source)
    buffer=io.BytesIO()
    with zipfile.ZipFile(buffer,'w') as archive:archive.writestr('../outside.json','{}')
    with TestClient(create_app(str(tmp_path/'data'))) as client:
        assert client.post('/api/analysis/sync',files={'file':('bad.zip',buffer.getvalue())}).status_code==400
        assert client.post('/api/analysis/sync',files={'file':('manifest.json',paths[0].read_bytes())}).status_code==400
        assert not list((tmp_path/'data/uploads').glob('*.json'))


def test_renamed_manifest_cannot_silently_import_zero_messages(tmp_path):
    _, paths = make_parts(tmp_path)
    renamed = paths[0].with_name('export-part.json')
    paths[0].rename(renamed)
    assert load_export(str(renamed)).messages
    with TestClient(create_app(str(tmp_path/'data'))) as client:
        response = client.post('/api/analysis/sync', files={'file':('export-part.json',renamed.read_bytes())})
        assert response.status_code == 400
        assert not list((tmp_path/'data/uploads').glob('*.json'))


def test_existing_merge_target_is_never_changed_on_failure(tmp_path):
    _, paths = make_parts(tmp_path)
    target = tmp_path/'target.json'
    target.write_text('keep-existing-file', encoding='utf-8')
    with pytest.raises(FileExistsError):
        merge_exports(paths, target)
    assert target.read_text(encoding='utf-8') == 'keep-existing-file'


def test_distinct_ids_and_unidentified_same_second_text_are_not_duplicates(tmp_path):
    first = deepcopy(leaderboard_fixture()[0])
    rows = []
    for identifier in ('a','b',None,None):
        row = deepcopy(first)
        row.pop('seq', None)
        if identifier is None:
            row.pop('id', None)
        else:
            row['id'] = identifier
        rows.append(row)
    source = write_export(tmp_path, rows)
    target = tmp_path/'target.json'
    assert merge_exports([source], target)['messages'] == 4


def test_explicit_plain_and_split_exports_are_both_included(tmp_path):
    source = tmp_path/'source'
    source.mkdir()
    messages, paths = make_parts(source)
    extra = deepcopy(messages[0])
    extra['id'] = 'another-message'
    extra.pop('seq', None)
    plain = write_export(tmp_path, [extra])
    files = [('file',(p.relative_to(source).as_posix(),p.read_bytes())) for p in source.rglob('*') if p.is_file()]
    files.append(('file',('additional.json',plain.read_bytes())))
    with TestClient(create_app(str(tmp_path/'data'))) as client:
        response = client.post('/api/analysis/sync',files=files)
        assert response.status_code == 200, response.text
        assert response.json()['group']['totalMessages'] == len(messages)+1


def test_multiple_plain_exports_merge_overlap(tmp_path):
    messages = leaderboard_fixture()
    first = tmp_path/'first'
    second = tmp_path/'second'
    first.mkdir()
    second.mkdir()
    a = write_export(first, messages[:10])
    b = write_export(second, messages[9:])
    with TestClient(create_app(str(tmp_path/'data'))) as client:
        response = client.post('/api/analysis/sync',files=[('file',('first.json',a.read_bytes())),('file',('second.json',b.read_bytes()))])
        assert response.status_code == 200, response.text
        assert response.json()['group']['totalMessages'] == len(messages)
