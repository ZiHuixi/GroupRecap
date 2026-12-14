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


def test_text_extracts_links_and_builtin_faces_without_mutating_body():
    body = '快看 https://example.com [捂脸][旺柴][不是内置表情]'
    kind, text, _, values, _ = describe(record(1, body), GROUP)
    assert kind is MessageKind.TEXT
    assert text == body
    assert values['has_link'] is True
    assert values['face_count'] == 2
    assert [(f.name, f.collection) for f in values['faces']] == [('捂脸', 'wechat-faces'), ('旺柴', 'wechat-faces')]


def test_pat_recall_and_join_system_messages():
    pat_xml = '<sysmsg type="pat"><pat><fromusername>wx_a</fromusername><pattedusername>wx_b</pattedusername><template>"${wx_a}" 拍了拍 "${wx_b}" 的肩膀</template></pat></sysmsg>'
    kind, _, _, values, _ = describe(record(10002, pat_xml), GROUP)
    assert kind is MessageKind.SYSTEM
    assert values['interact'].verb == '拍了拍'
    assert values['interact'].tail == '的肩膀'
    assert values['interact'].from_uid.startswith('wx-') and values['interact'].to_uid.startswith('wx-')

    revoke_xml = '<sysmsg type="revokemsg"><revokemsg><replacemsg>张三撤回了一条消息</replacemsg></revokemsg></sysmsg>'
    _, text, _, values, _ = describe(record(10002, revoke_xml), GROUP)
    assert values['is_recalled'] is True
    assert text == '张三撤回了一条消息'

    join_xml = ('<sysmsg type="sysmsgtemplate"><sysmsgtemplate><content_template type="tmpl_type_profile">'
                '<template>"$username$"邀请"$names$"加入了群聊</template>'
                '<link_list><link name="names"><memberlist><member><username>wx_new</username><nickname>新人</nickname></member></memberlist></link></link_list>'
                '</content_template></sysmsgtemplate></sysmsg>')
    _, _, _, values, _ = describe(record(10000, join_xml), GROUP)
    assert len(values['joined_members']) == 1
    assert values['joined_members'][0].name == '新人'


def test_quote_carries_target_uid_and_text_signals():
    xml = ('<msg><appmsg><type>57</type><title>赞同 [捂脸] https://a.cn</title>'
           '<refermsg><svrid>999</svrid><chatusr>wx_origin</chatusr><displayname>原发言者</displayname><content>原话</content></refermsg>'
           '</appmsg></msg>')
    kind, text, _, values, _ = describe(record(49, xml), GROUP)
    assert kind is MessageKind.TEXT
    assert text == '赞同 [捂脸] https://a.cn'
    assert values['reply_to'].sender_uid.startswith('wx-')
    # The client-provided display name may be the reader's private contact remark.
    assert values['reply_to'].sender_name == ''
    assert values['has_link'] is True
    assert values['face_count'] == 1


def test_rich_appmsg_and_call_populate_semantic_source_details():
    mini_xml = '<msg><appmsg><type>33</type><title>拼单</title><sourcedisplayname>美团外卖</sourcedisplayname><weappinfo><appid>wx123</appid></weappinfo></appmsg></msg>'
    _, _, detail, values, _ = describe(record(49, mini_xml), GROUP)
    assert detail['mini_app'] == {'appId': 'wx123', 'name': '美团外卖', 'title': '拼单'}
    assert values['card_title'] == '拼单'

    feed_xml = '<msg><appmsg><type>51</type><finderFeed><nickname>某科普号</nickname><desc>今日科普</desc></finderFeed></appmsg></msg>'
    _, _, detail, _, _ = describe(record(49, feed_xml), GROUP)
    assert detail['video_feed'] == {'author': '某科普号', 'live': False, 'title': '今日科普'}

    article_xml = '<msg><appmsg><type>5</type><title>深度长文</title><url>https://mp.weixin.qq.com/s/abc</url><sourcedisplayname>某公众号</sourcedisplayname></appmsg></msg>'
    _, _, detail, values, _ = describe(record(49, article_xml), GROUP)
    assert detail['article'] == {'source': '某公众号', 'title': '深度长文'}
    assert values['card_url'] == 'https://mp.weixin.qq.com/s/abc'
    assert values['has_link'] is True

    solitaire_xml = '<msg><appmsg><type>53</type><title>#接龙\n1. 张三</title></appmsg></msg>'
    _, _, detail, _, _ = describe(record(49, solitaire_xml), GROUP)
    assert detail['solitaire'] == {'title': '#接龙'}

    kind, _, detail, _, warnings = describe(record(50, '视频通话'), GROUP)
    assert kind is MessageKind.EMPTY
    assert detail['call'] == {'mode': 'video'}
    assert 'unknownTypes' not in warnings


def test_wechat_faces_catalog_aligns_with_bundled_webp_assets():
    from app.deliver.html import template_root
    from app.deliver.shared_assets import catalog
    from app.wechat.faces import extract_faces

    assets = catalog(template_root(), 'wechat-faces')
    assert len(assets) == 111
    faces = extract_faces('[捂脸][emm][吐舌][加油加油]')
    assert [f.name for f in faces] == ['捂脸', 'emm', '吐舌', '加油加油']
    for face in faces:
        row = assets[face.face_id]
        assert row['label'] == face.name
        assert (template_root() / '_shared' / 'assets' / 'wechat-faces' / row['still']).is_file()


def test_media_message_durations_are_reported_in_seconds():
    cases = (
        (34, '<voicemsg voicelength="1001"/>', 'audio', 2),
        (43, '<videomsg playlength="17"/>', 'video', 17),
        (62, '<videomsg><playlength>5</playlength></videomsg>', 'video', 5),
    )
    for local_type, payload, kind, seconds in cases:
        _, _, _, values, _ = describe(record(local_type, f'test_a:\n<msg>{payload}</msg>'), GROUP)
        resource, = values['resources']
        assert (resource.kind, resource.duration) == (kind, seconds)
