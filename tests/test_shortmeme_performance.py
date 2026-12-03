"""Short evidence is exact across storage modes without random metadata reads."""
from collections.abc import Mapping, Sequence
from dataclasses import fields, is_dataclass
import sqlite3
import random

import pytest

from app.measure.artifacts import ArtifactStore, CURRENT_BUILD, close_readers
from app.measure.toolkit.meme_storage import SHORT_WORKSPACE, Workspace
from app.measure.toolkit.short_storage import ShortDocuments, ShortFamilyFrames
from app.measure.toolkit.shortmeme import ShortMemeOptions, mine_short_memes


def plain(value):
    if is_dataclass(value):
        return {field.name: plain(getattr(value, field.name)) for field in fields(value)}
    if isinstance(value, Mapping):
        return {key: plain(row) for key, row in value.items()}
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
        return tuple(plain(row) for row in value)
    return value


def fixture():
    patterns = [
        ('笑', '死'), ('笑', '死', '我', '了'), ('笑', '死', '，', '笑', '死', '我', '了'),
        ('蓝', '鲸', '鱼', '春天'), ('蓝', '鲸', '鱼游', '远方'),
        ('说明', '', '晨练', '打卡', '！'), ('晨练', '打卡'), ('',),
    ]
    tokens = [patterns[index % len(patterns)] for index in range(640)]
    texts = [''.join(token or '隔开' for token in row) for row in tokens]
    return texts, tokens, ['member-'+str(index % 7) for index in range(len(tokens))], [index%17==0 for index in range(len(tokens))]


class SequentialOnly:
    def __init__(self, rows):
        self.rows = rows

    def __len__(self):
        return len(self.rows)

    def __iter__(self):
        return iter(self.rows)

    def __getitem__(self, key):
        raise AssertionError('Short mining must batch metadata, not decode a page per index')


@pytest.mark.parametrize('timestamps', [False, True])
@pytest.mark.parametrize('kernel', [False, True])
def test_short_private_result_and_restart_need_no_random_metadata(tmp_path, timestamps, kernel):
    texts, tokens, senders, links = fixture()
    stamps = [1793080800000 + index*3600000 for index in range(len(texts))] if timestamps else None
    options = ShortMemeOptions(min_freq=4, min_occ=4, min_senders=2, min_frame_share=0, top_n=0)
    kwargs = dict(options=options, timestamps_per_text=stamps,
        word_freq={'笑死': 200, '笑死我了': 180, '蓝鲸': 160, '晨练打卡': 150} if kernel else None)
    expected = plain(mine_short_memes(texts, tokens, senders, links, **kwargs))
    assert expected['items']
    store = ArtifactStore(tmp_path/'derived')
    token = CURRENT_BUILD.set((store, 'short-private-parity'))
    try:
        disk_kwargs = dict(kwargs, timestamps_per_text=SequentialOnly(stamps) if stamps is not None else None)
        actual = mine_short_memes(SequentialOnly(texts), SequentialOnly(tokens),
            SequentialOnly(senders), SequentialOnly(links), **disk_kwargs)
        assert plain(actual) == expected
        store.save('short-result', actual)
    finally:
        CURRENT_BUILD.reset(token)
        close_readers()
    assert SHORT_WORKSPACE.get() is None
    assert not list(store.root.glob('*.tmp'))
    restored, _charge = ArtifactStore(store.root).load('short-result')
    assert plain(restored) == expected


def test_cancelled_short_scan_resets_workspace_and_removes_scratch(tmp_path):
    texts, tokens, senders, links = fixture()
    checks = 0
    def cancelled():
        nonlocal checks
        checks += 1
        return checks > 3
    store = ArtifactStore(tmp_path/'derived', should_stop=cancelled)
    token = CURRENT_BUILD.set((store, 'short-cancel'))
    try:
        with pytest.raises(InterruptedError):
            mine_short_memes(texts, tokens, senders, links,
                options=ShortMemeOptions(min_freq=1, min_occ=1, min_senders=1))
    finally:
        CURRENT_BUILD.reset(token)
    assert SHORT_WORKSPACE.get() is None
    assert not list(store.root.glob('*.tmp'))


def test_repeated_tokens_keep_each_messages_real_source_offsets():
    tokens = [('前文', '', '合成', '文本')] * 4
    texts = ['前文 合成文本', '前文     合成文本'] * 2
    result = mine_short_memes(texts, tokens, ['a', 'b', 'c', 'd'],
        [False, True, False, False], word_freq={'合成文本': 4},
        options=ShortMemeOptions(min_occ=1, min_freq=1, max_link_ratio=.5))
    item, = result.items
    assert (item.occ, item.senders, item.link_ratio) == (4, 4, .25)
    evidence = result._candidate_evidence[item.text]
    assert list(evidence) == [0, 1, 2, 3]
    assert [rows[0]['span'] for rows in evidence.values()] == [(3, 7), (7, 11)] * 2


def test_large_family_batches_all_spellings_and_preserves_duplicate_source_order(tmp_path):
    class LimitedConnection(sqlite3.Connection):
        # Python 3.10 has no Connection.setlimit; enforce the same bound on
        # query arguments while still executing the queries in real SQLite.
        def execute(self, sql, parameters=(), /):
            if len(parameters) > 999:
                raise sqlite3.OperationalError('too many SQL variables')
            return super().execute(sql, parameters)

    store = ArtifactStore(tmp_path/'derived')
    token = CURRENT_BUILD.set((store, 'short-large-family'))
    try:
        with sqlite3.connect(':memory:', factory=LimitedConnection) as db:
            workspace = Workspace(db)
            frames = ShortFamilyFrames(workspace)
            variants = [f'variant-{index}' for index in range(1100)]
            documents = ShortDocuments(workspace, None, None, None, None)
            for index in range(3):
                documents.append(index, f'member-{index}', False, f'body-{index}', index)
                frames.append_group((index,), [frames.project(variant, 'left', 'right', index)
                                                for variant in variants])
            frames.finish()
            rows = list(documents.family_rows(frames, variants, [2, 0, 2, 1]))
            assert [row[0][0] for row in rows] == [2, 0, 2, 1]
            for metadata, observed in rows:
                assert observed == {variant: ('left', 'right', metadata[0]) for variant in variants}
    finally:
        CURRENT_BUILD.reset(token)


def test_indexed_frames_match_independent_exhaustive_spans():
    from app.measure.toolkit.shortmeme import _FrameMatcher, _candidate_frames
    from app.measure.toolkit.segment import is_junk_token
    rng = random.Random(515)
    for _case in range(200):
        tokens = rng.choices(('今天', '好', '啊', '测试', '😀', '1', '，', '', ' x', '好啊'),
                             k=rng.randrange(30))
        width = rng.randrange(1, 9)
        wanted = {''.join(tokens[start:end]): 1
                  for start in range(len(tokens))
                  for end in range(start + 1, min(len(tokens), start + width) + 1)
                  if rng.random() < .5}
        expected = []
        for start in range(len(tokens)):
            for end in range(start + 1, min(len(tokens), start + width) + 1):
                if any(is_junk_token(token) for token in tokens[start:end]):
                    continue
                text = ''.join(tokens[start:end])
                if len(text) >= 2 and text in wanted:
                    expected.append((text, tokens[start - 1] if start else '',
                        tokens[end] if end < len(tokens) else '', end - start, start, end))
        matcher = _FrameMatcher(wanted, width)
        assert matcher(tokens, positions=True) == expected
        assert _candidate_frames(tokens, width, wanted, positions=True) == expected
        assert matcher(tokens) == [row[:4] for row in expected]
