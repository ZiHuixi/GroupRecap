from collections.abc import Mapping,Sequence
from dataclasses import fields
from types import SimpleNamespace

from app.measure.artifacts import ArtifactStore,CURRENT_BUILD,close_readers
from app.measure.datasets.messages import MessageDataset


def plain(value):
    if isinstance(value,Mapping): return {key:plain(item) for key,item in value.items()}
    if isinstance(value,Sequence) and not isinstance(value,(str,bytes)):
        return tuple(plain(item) for item in value)
    return value


def test_external_message_statistics_preserve_all_fields_and_observation_orders(tmp_path):
    class Messages(list):
        def id_positions(self):
            class Positions(dict):
                def close(self): pass
            return Positions({message.message_id:index for index,message in enumerate(self)})
    messages = Messages()
    for index,pid in enumerate(['z','z',None,'a','a','z',None,'b','b','b']*3):
        messages.append(SimpleNamespace(sender=pid,timestamp_ms=1700000000000+index*33000,
            hour=index%24,char_count=index%7,text=[' 啊！\x00测试 ','','测试？','好耶'][index%4],image_count=index%2,
            sticker_count=0,face_count=1,market_face_count=0,forward_count=index%3,
            forward_message_count=index%4,forward_unknown_count=index%5,has_link=index%2,
            message_id=str(index),reply_to=SimpleNamespace(message_id=str(index-3)) if index>2 else None))
    expected = MessageDataset.build(messages,lambda sender:sender)
    token = CURRENT_BUILD.set((ArtifactStore(tmp_path),'message-statistics-parity'))
    try:
        actual = MessageDataset.build(messages,lambda sender:sender)
        for field in fields(expected):
            assert plain(getattr(actual,field.name))==plain(getattr(expected,field.name)),field.name
        assert not list(tmp_path.glob('*.tmp'))
    finally:
        CURRENT_BUILD.reset(token)
        close_readers()
