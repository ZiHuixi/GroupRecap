"""Regression cases for review findings, including censored exports and media."""
from collections import Counter
from types import SimpleNamespace as NS

from app.measure.metric_messages import length_threshold, gap_medians, cold_share
from app.measure.metric_relations import graph_topology, one_arrow
from app.measure.metric_calendar import golden
from app.measure.datasets.resources import sticker_key
from app.measure.evidence import classification_examples, window_samples
from tests.measure.test_member_scope import message, session_for
from tests._helpers import text_element, reply_element
from app.declare.analysis import validate_analysis
from app.declare.privacy import schemas_for_analysis
from app.ingest.analysis_privacy import apply_analysis_privacy
from app.ingest.privacy import PrivacyPolicy


def test_short_text_denominator_and_one_minute_mean():
    data = NS(personal_lengths={'a':Counter({0:10, 2:3, 20:1})}, longest=None,
              typing_gaps={'a':[0,10,20,60,61,3600]})
    reading = length_threshold(data, limit=5, mode='short')
    assert reading['counts']['a'] == 3 and reading['denominators']['a'] == 4
    assert reading['ratios']['a'] == .75
    assert gap_medians(data, kind='typing')['a'] == (22.5,4)


def test_silence_totals_do_not_count_overlapping_waits_or_unobserved_tails():
    data = NS(other_gaps={'a':[3600,3590,-11], 'b':[-3601]},
              rows=(('a',0,1,'a',0),('a',10000,1,'b',0),('b',3610000,1,'c',0)))
    reading = cold_share(data, seconds=300)
    assert reading['opportunities'] == {'a':2,'b':1}
    assert reading['scores'] == {'a':1,'b':1}
    assert reading['quietHours']['a'] == 1
    assert reading['quietSegments']['a'] == 1


def test_topology_uses_unique_people_and_explicit_triangle_count():
    edges = {'a':{'b','c'},'b':{'a','c'},'c':{'a','b'}}
    data = NS(adjacency=edges, weighted={k:Counter({p:1 for p in v}) for k,v in edges.items()}, count={k:10 for k in edges})
    reading = graph_topology(data)
    assert dict(reading['degree']) == {'a':2,'b':2,'c':2}
    assert reading['triangles'] == 1 and reading['triangleIncidences'] == 3
    assert reading['examples'] == (('a','b','c'),)


def test_direction_score_retains_raw_forward_and_back_counts():
    rows, personal = one_arrow(NS(combined={('a','b'):20,('b','a'):5,('c','d'):30}),minimum=5,factor=2)
    assert rows['a','b'] == (20,5,12)
    assert rows['c','d'] == (30,0,30)
    assert personal['a'] == (12,'b',5,20)


def test_sticker_identity_never_groups_unrelated_filenames():
    assert sticker_key(NS(md5='hash',url='https://a/x')) == 'hash'
    fallback = sticker_key(NS(md5='',url='https://a/x'))
    assert fallback.startswith('url:') and 'https://a/x' not in fallback
    assert fallback == sticker_key(NS(md5='',url='https://a/x'))
    assert fallback != sticker_key(NS(md5='',url='https://a/y'))
    assert sticker_key(NS(md5='',url='',filename='same.jpg')) == ''
    assert sticker_key(NS(md5='',url='file:///x')) == ''


def test_dense_records_do_not_overlap_and_categories_count_full_population():
    data = NS(minute=Counter({0:10,1:5,14:9,15:8,40:3}),person_minute={})
    _,_,records = golden(data)
    assert records[0] == (24,0)
    assert all(abs(a[1]-b[1]) >= 15 for i,a in enumerate(records) for b in records[i+1:])
    categories = classification_examples({str(i):'A' if i<25 else 'B' for i in range(30)})
    assert [r['people'] for r in categories] == [25,5]
    assert all(len(r['examples'])==3 for r in categories)
    windows = window_samples([('a',1000,1,'甲',0),('b',2000,1,'乙',0)], [dict(ts=0,end_ts=3000)])
    assert windows[0]['people'] == 2 and windows[0]['members'] == ['a','b']


def test_reply_count_and_share_are_different_readings_of_same_events(tmp_path):
    messages = [message(1,'10001','2026-01-01T12:00:00'),
                message(2,'10002','2026-01-01T12:01:00',text_element('回答'),reply_element('1','10001','甲'))]
    for i in range(3,113):
        messages.append(message(i,'10002','2026-01-01T12:03:00'))
    session = session_for(tmp_path,messages,{})
    snapshot = session.run('reply-readings',item_ids=['social.replySent','rel.replyTendency'])
    assert not session.engine.errors
    count = snapshot['measures']['social.replySent']['main']['rows']['10002']
    share = snapshot['measures']['rel.replyTendency']['main']['rows']['10002']
    assert count['v'] == 1 and count['x']['share'] == 1/111
    assert share['v'] == 1/111 and share['x']['count'] == 1


def test_record_participants_are_serializable_and_follow_privacy(tmp_path):
    messages = [message(1,'10001','2026-01-01T12:00:00'),
                message(2,'10002','2026-01-01T12:00:10')]
    session = session_for(tmp_path,messages,{})
    snapshot = session.run('moments',item_ids=['time.golden','rec.busiestMinute'])
    assert not session.engine.errors
    public = apply_analysis_privacy(snapshot, PrivacyPolicy.from_mode('public'), schemas_for_analysis(snapshot))
    validate_analysis(public)
    for item in ('time.golden','rec.busiestMinute'):
        record = public['measures'][item]['main']['facts']['records'][0]
        assert record['people'] == 2 and len(record['members']) == 2
        assert all(pid.startswith('群友') for pid in record['members'])
