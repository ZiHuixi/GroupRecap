"""Stable catalog assembled without importing any algorithms."""
from importlib import import_module
from types import MappingProxyType

DOMAIN_NAMES = {'group': '群级元信息', 'time': '时间作息', 'msg': '消息行为', 'social': '社交网络', 'rel': '关系情感', 'word': '语言文本', 'topic': '话题语义', 'media': '媒体文件', 'share': '分享内容', 'emote': '表情总览', 'face': '自带表情', 'market': '商城表情', 'pack': '表情包', 'emoji': 'Unicode 表情', 'meme': '梗文化', 'person': '行为画像', 'life': '生命周期', 'rec': '极端纪录', 'cmp': '对比排名', 'play': '可玩性', 'struct': '结构统计', 'hist': '群史考古', 'cross': '跨维度', 'qa': '数据质量'}
DOMAIN_ORDER = tuple(DOMAIN_NAMES)
ITEMS = tuple(item for domain in DOMAIN_ORDER for item in import_module(".items." + domain, __package__).ITEMS)
ITEMS_BY_ID = MappingProxyType({item.id: item for item in ITEMS})
if len(ITEMS_BY_ID) != len(ITEMS):
    raise ValueError("Duplicate insight ID")
OUTPUTS_BY_REF = MappingProxyType({(item.id, key): output for item in ITEMS for key, output in item.outputs.items()})
PERSON_OUTPUTS = tuple(ref for ref, out in OUTPUTS_BY_REF.items() if out.subject == "person")
GROUP_OUTPUTS = tuple(ref for ref, out in OUTPUTS_BY_REF.items() if out.subject == "group")
BY_PRIM = MappingProxyType({prim: tuple(ref for ref, out in OUTPUTS_BY_REF.items() if out.prim == prim) for prim in dict.fromkeys(out.prim for out in OUTPUTS_BY_REF.values())})
BY_DOMAIN = MappingProxyType({domain: tuple(item for item in ITEMS if item.domain == domain) for domain in DOMAIN_ORDER})


def output_of(item_id, output_id="main"):
    return OUTPUTS_BY_REF[(item_id, output_id)]
