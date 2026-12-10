"""Message shapes that used to fall through to `unknownTypes`."""
from app.ingest.models import MessageKind
from app.wechat.projection import describe

GROUP = 'fixture@chatroom'


def record(local_type, body, *, sender='test_a'):
    return {'shard': 'first', 'table': 'Msg_x', 'rowid': 1, 'sender': sender,
            'columns': {'local_id': 1, 'server_id': 7, 'local_type': local_type, 'sort_seq': 1,
                        'real_sender_id': 1, 'create_time': 1767225600, 'message_content': body,
                        'source': None, 'compress_content': None}}


def test_shared_contact_becomes_a_card():
    kind, text, _, values, warnings = describe(
        record(42, '<msg username="wxid_other" nickname="张三" alias="zhangsan" fullpy="zhangsan"/>'), GROUP)
    assert kind is MessageKind.CARD
    assert values['card_title'] == '张三'
    assert text == ''
    assert 'unknownTypes' not in warnings


def test_shared_location_becomes_a_card():
    kind, _, _, values, warnings = describe(
        record(48, '<msg><location x="36.06" y="120.38" scale="16" label="青岛市市南区" poiname="栈桥"/></msg>'), GROUP)
    assert kind is MessageKind.CARD
    assert values['card_title'] == '栈桥'
    assert 'unknownTypes' not in warnings


def test_shared_location_falls_back_to_its_label():
    _, _, _, values, _ = describe(record(48, '<msg><location label="某大厦"/></msg>'), GROUP)
    assert values['card_title'] == '某大厦'


def test_transfer_and_red_packet_become_wallet_messages():
    for subtype in (2000, 2001):
        kind, text, _, values, warnings = describe(
            record(49, f'<msg><appmsg><type>{subtype}</type><title>恭喜发财</title></appmsg></msg>'), GROUP)
        assert kind is MessageKind.WALLET, subtype
        assert values['has_wallet'] is True
        # The greeting is not something the sender wrote, so it must not become body text.
        assert text == '' and 'card_title' not in values
        assert 'unknownTypes' not in warnings


def test_a_shared_link_is_still_a_card():
    kind, _, _, values, _ = describe(
        record(49, '<msg><appmsg><type>5</type><title>一篇好文章</title></appmsg></msg>'), GROUP)
    assert kind is MessageKind.CARD
    assert values['card_title'] == '一篇好文章'


def test_an_unreadable_share_is_still_not_unknown():
    kind, _, _, values, warnings = describe(record(42, '<broken'), GROUP)
    assert kind is MessageKind.CARD
    assert values['card_title'] == ''
    assert warnings['parseFailures'] == 1
    assert 'unknownTypes' not in warnings


def test_a_type_nobody_documents_stays_unknown():
    _, _, _, _, warnings = describe(record(700, '未知内容'), GROUP)
    assert warnings['unknownTypes'] == 1
