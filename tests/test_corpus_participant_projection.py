"""Distinct endpoint observations preserve the complete scoped member universe."""
from dataclasses import asdict
import json

import pytest

from app.corpus import Corpus
from app.corpus.snapshot import MessageSequence
from app.corpus.store import corpus_id, corpus_path
from app.ingest.identity import build_identity_index
from app.ingest.models import Interact, Mention, ReplyRef, SenderRef
from tests.test_corpus import raw


def reference(messages, identity):
    participants = set()
    for message in messages:
        participants.update(identity.key_of(target) for target in message.joined_members)
        if message.interact is not None:
            participants.update(identity.uid_to_key.get(uid) for uid in
                                (message.interact.from_uid, message.interact.to_uid))
        else:
            participants.add(identity.key_of(message.sender))
        participants.update(identity.key_of_mention(mention) for mention in message.mentions
                            if mention.at_type != 1)
        if message.reply_to and message.reply_to.sender_uin:
            participants.add(identity.key_of_uin(message.reply_to.sender_uin))
    participants.intersection_update(identity.senders)
    return participants


@pytest.mark.parametrize('scoped', (False, True))
def test_participants_include_silent_endpoints_and_preserve_interact_sender_exclusion(tmp_path, scoped):
    with Corpus(corpus_path(tmp_path, corpus_id('123', '456')), account='123', group='456') as corpus:
        records = [dict(raw(index + 1), senderUin=str(4 if index == 0 else 1 + index % 3),
                        senderUid='uid-' + str(4 if index == 0 else 1 + index % 3),
                        sendNickName='成员' + str(4 if index == 0 else 1 + index % 3))
                   for index in range(150)]
        corpus.ingest(records)
        corpus.project()
        for mid, payload in (
            (1, dict(interact=asdict(Interact(verb='', from_uid='uid-1', to_uid='uid-2')),
                     joined_members=[asdict(SenderRef(uin='5', uid='uid-5', nickname='静默成员'))],
                     mentions=[asdict(Mention(uin='3')), asdict(Mention(uid='missing'))])),
            (2, dict(mentions=[asdict(Mention(uid='uid-3')), asdict(Mention(name='成员2')),
                               asdict(Mention(uin='4', at_type=1))],
                     reply_to=asdict(ReplyRef(sender_uin='5')))),
            (3, dict(interact=asdict(Interact(verb='', from_uid='', to_uid='missing')))),
        ):
            corpus.db.execute('UPDATE message_versions SET detail=json_patch(detail,?) WHERE mid=? AND body_id IS NOT NULL',
                              (json.dumps(payload),mid))
        corpus.db.commit()
        source = MessageSequence(corpus.path, corpus.freeze(0, 2**53))
    identity = build_identity_index(source)
    if scoped:
        rows = list(source)
        source = source.select('endpoint-only', lambda: (rows[index] for index in (0, 1, 2, 0)))
    expected = reference(source, identity)
    assert source.participant_keys(identity) == expected
    assert '4' not in expected and '5' in expected
    source.should_stop = lambda: True
    with pytest.raises(InterruptedError):
        source.participant_keys(identity)
