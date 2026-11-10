"""Unicode 表情：纯声明，无计算导入。"""
from ..item import ItemDecl, OutputDecl

ITEMS = (
    ItemDecl(id='emoji.count', name='按 emoji 个数', desc='谁打的 Unicode emoji 字符最多', domain='emoji', grade='一档', cost='<1ms', layer='stats', sources=('messages', 'emoji'), params=(), outputs={'main': OutputDecl(subject='person', prim='rank', schema='emoji.count/main', schemaRevision=2, format={'unit': '个'}, rule={'rank': 'desc', 'filter': 'nonzero'})}),
    ItemDecl(id='emoji.top', name='最常用 emoji', desc='哪个 emoji 用得最多（实测 😭 638 次、62 人用过）', domain='emoji', grade='一档', cost='<10ms', layer='stats', sources=('messages', 'emoji'), params=(), outputs={'main': OutputDecl(subject='person', prim='rank', schema='emoji.top/main', format={'unit': '次'}, rule={'rank': 'desc', 'filter': 'nonzero'})}),
    ItemDecl(id='emoji.mood', name='emoji 情绪分类', desc='按 10 类情绪分（哭/笑/怒/惊/爱/赞/食/兽/物/杂）', domain='emoji', grade='二档', cost='<10ms', layer='stats', sources=('messages', 'emoji'), params=(), outputs={'main': OutputDecl(subject='group', prim='dist', schema='emoji.mood/main', format={'unit': '次'}, rule={'rank': 'none', 'filter': 'all'}), 'personal': OutputDecl(subject='person', prim='person', schema='emoji.mood/personal', format={'unit': '次'}, rule={'rank': 'desc', 'filter': 'all'})}),
    ItemDecl(id='emoji.diversity', name='emoji 多样性', desc='用过多少种 emoji、集中度如何', domain='emoji', grade='二档', cost='<10ms', layer='stats', sources=('messages', 'emoji'), params=(), outputs={'main': OutputDecl(subject='group', prim='dist', schema='emoji.diversity/main', format={'unit': '次'}, rule={'rank': 'none', 'filter': 'all'}), 'personal': OutputDecl(subject='person', prim='person', schema='emoji.diversity/personal', format={'unit': '次'}, rule={'rank': 'desc', 'filter': 'all'})}),
)
