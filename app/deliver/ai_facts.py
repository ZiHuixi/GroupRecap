"""Bounded statistical evidence for copywriting; arbitrary strings never leave."""
import math
import re

from ..declare.registry import ITEMS_BY_ID
from ..declare.recipes import RECIPES
from ..view.present.common import display

_NUMBERS = set('value rank of n minN count counts total messages people days share ratio score average median hours durationSeconds chars bytes size before after change forward backward balance contacts fresh removed sharedCount asked answered chances chance cold times amount bins months weeks nightShare nights longest maxDays minDays strength medianSeconds percent numerator denominator segments followed distinct messageCount hour weekday images expressions streakDays z EI SN TF JP'.split())
_FIELDS = _NUMBERS | set('state prim label x y rows checks points nodes edges left right transitions types pairs partners top axes type edge labels kind wordDetails words'.split())
_STATES = {'ok', 'insufficient', 'not_applicable', 'not_computed', 'no_result', 'failed', 'disabled', 'skipped'}
_AXIS = re.compile(r'^(?:\d{1,4}(?:[-/:.年 月日点时分秒周]+\d{0,2})*|星期[一二三四五六日天]|周[一二三四五六日天])$')
_LABEL_UNITS = dict(zip(
    '消息总量 消息条数 文本字数 发言人数 参与人数 成员总数 发言覆盖率 日均消息 日均条数 人均消息 人均条数 平均每条 第一天 最后一天 跨度 活跃日 沉默日 最长沉默 原始总量 纳入分析 剔除总量 保留率 系统消息 机器人 空消息 图片 视频 语音 文件 表情包 总计 总体积 图片数量 视频数量 语音数量 文件数量 图片体积 视频体积 语音体积 文件体积'.split(),
    '条 条 字 人 人 人 % 条/活跃日 条/活跃日 条/人 条/人 字/条 日期 日期 天 天 天 天 条 条 条 % 条 条 条 次 次 次 次 次 次 字节 次 次 次 次 字节 字节 字节 字节'.split()))
_CATEGORY_LABELS = {'time.rhythm': {'晨型', '夜型', '双峰', '全天', '脉冲'},
                    'time.weekend': {'周末型', '工作日型', '均衡型'}}
_KINDS = {'face', 'image', 'sticker', 'text', 'emoji', 'market', 'voice', 'video', 'file', 'reply', 'at'}
_IDENTITY = {'key', 'pid', 'a', 'b', 'source', 'target', 'from', 'to', 'left', 'right'}
_MEANINGS = {
    'life.activePeople::personal': 'value/days 是本人有发言记录的日期数，单位天；streakDays 是最长连续发言天数。',
    'time.hour::personal': 'hour 是本人最多发言的小时（0–23），value 是该小时的消息条数；bins 与 labels 对齐。',
    'time.weekday::personal': 'value 是本人发言最多的一个星期几的消息条数；bins 与星期一至星期日对齐。',
    'time.month::personal': 'value 是本人消息最多的一个自然月的条数，total 是各月总数，不把 value 当全年消息数。',
    'meme.repeat::personal': 'segments/value 是本人起头的合格复读段数，followed 是本人接着复读的发送次数；两种单位不能相减或求占比。',
    'pack.top::personal': 'top 只包含本人常用图片的发送次数，value 为最常用一张的次数；统计本身不说明画面，如有画面描述须另据 contentEvidence。',
    'word.habit::main': 'wordDetails 只提供已选表达各自的出现次数，不提供词语文本，不能解释词义；内部选词得分不外发。',
    'play.mbti::main': 'type 是四种聊天行为的娱乐字母分类，axes 是行为读数，edge 为接近分界标记，不是心理或人格测量。',
    'social.cited::main': 'value 是每条发言平均被引用的次数，乘以 100 得每百条被引用次数。同一条可被多次引用。',
    'social.focus::main': 'value 是本人发给同一人的 @ 和引用回复占比最大值。若有 contacts，它是同一消息对同一人去重后的总次数。',
    'topic.surge::main': 'value 是匿名候选词某日的出现次数，同条内重复计数。z 为相对平时的标准化偏离，不等于首次出现。',
    'topic.surge::personal': 'value 是本人匿名候选词某日的出现次数，同条内重复计数。z 为偏离平时的读数，不等于首次提及。',
}


def _numeric(v):
    return type(v) in (int, float) and math.isfinite(v)


def facts(payload, ref, max_rows, aliases=None):
    item_id, output_id = ref.split('::')
    item = ITEMS_BY_ID[item_id]
    declaration = item.outputs[output_id]
    aliases = aliases or {}
    truncated = {}
    if ref in {'time.hour::personal', 'time.weekday::personal', 'time.month::personal'}:
        payload = dict(payload)
        if ref == 'time.hour::personal':
            payload['labels'] = ['%02d 点' % i for i in range(24)]
        elif ref == 'time.weekday::personal':
            payload['labels'] = ['星期'+day for day in '一二三四五六日']
        elif isinstance(payload.get('months'), list):
            payload['labels'] = payload['months']

    def limit(field):
        # Time vectors must stay aligned with their labels and cover a whole day/week.
        return 24 if field in {'bins', 'hours', 'labels'} else max_rows

    def clean(value, field='', depth=0, path=''):
        if depth > 6:
            return None
        if _numeric(value):
            return value if field in _NUMBERS else None
        if isinstance(value, bool):
            return value if field == 'edge' else None
        if isinstance(value, str):
            if field in _IDENTITY and value in aliases:
                return aliases[value]
            if field == 'state' and value in _STATES:
                return value
            if field == 'prim' and value == declaration.prim:
                return value
            if item_id == 'play.mbti' and field in {'type', 'value', 'label'} and re.fullmatch('[EI][SN][TF][JP]', value):
                return value
            if field == 'label' and (value in _LABEL_UNITS or value in _CATEGORY_LABELS.get(item_id, set())):
                return value
            if field == 'kind' and value in _KINDS:
                return value
            if field in {'x', 'y', 'label', 'labels'} and _AXIS.fullmatch(value):
                return value[:40]
            return None
        if isinstance(value, list):
            cap = limit(field)
            if len(value) > cap:
                truncated[path or field] = len(value)
            children = [clean(v, field, depth+1, path+'[]') for v in value[:cap]]
            # Preserve empty axis positions; unrelated filtered records need no holes.
            return children if field in {'bins', 'hours', 'labels'} else [v for v in children if v is not None and v != {}]
        if isinstance(value, dict):
            if 'label' in value and payload.get('prim') == 'meta' and value['label'] not in _LABEL_UNITS:
                return None
            result = {}
            for key, child in value.items():
                if key not in _FIELDS and key not in _IDENTITY:
                    continue
                picked = clean(child, key, depth+1, path+'.'+key if path else key)
                if picked is not None and picked != {} and picked != []:
                    result[key] = picked
            if _numeric(value.get('value')):
                fmt = declaration.format
                if payload.get('prim') == 'meta':
                    fmt = {'unit': _LABEL_UNITS.get(value.get('label'), '')}
                result['formattedValue'] = display(value['value'], fmt)
            return result
        return None

    stats = clean(payload) or {}
    # These scores are word-selection internals, not interpretable word counts.
    if item_id == 'word.habit':
        stats.pop('value', None)
        stats.pop('formattedValue', None)
    evidence = _has_evidence(stats)
    recipe = RECIPES.get(item_id)
    result = {'source': ref, 'metric': item.name, 'description': _MEANINGS.get(ref, item.desc),
              'unit': declaration.format.get('unit', ''),
              'boundary': recipe.boundary if recipe else '', 'statistics': stats,
              'hasEvidence': evidence, 'truncatedLists': truncated,
              'truncationNote': '列表只包含部分行，不可据此断言完整总体的最高、占比或趋势。' if truncated else ''}
    result['observations'] = observations(stats, truncated, declaration.prim)
    for field in ('points', 'bins'):
        series = payload.get(field)
        if not isinstance(series, list) or len(series) <= limit(field):
            continue
        # Summarize the complete published series without sending hundreds of dates.
        complete = {field: [clean(v, field) for v in series]}
        labels = payload.get('labels', [])
        if isinstance(labels, list):
            complete['labels'] = [clean(v, 'labels') for v in labels]
        result['observations'] = [r for r in result['observations'] if r['kind'] not in {'series_peaks', 'series_bounds'}] + observations(complete, {}, declaration.prim)
    return result


def _has_evidence(value):
    if isinstance(value, list):
        return any(_has_evidence(v) for v in value)
    if not isinstance(value, dict) or value.get('state', 'ok') != 'ok':
        return False
    if any(_numeric(value.get(k)) for k in _NUMBERS - {'rank', 'of', 'n', 'minN'}):
        return True
    if isinstance(value.get('type'), str):
        return True
    return any(_has_evidence(v) for v in value.values() if isinstance(v, (dict, list)))


def observations(stats, truncated, prim):
    """Compute comparisons only over published compatible values, never raw messages."""
    if stats.get('state', 'ok') != 'ok':
        return []
    result = []
    for field in ('rows', 'pairs', 'partners'):
        rows = [r for r in stats.get(field, []) if isinstance(r, dict) and r.get('state', 'ok') == 'ok' and _numeric(r.get('value'))]
        if prim != 'meta' and len(rows) >= 2:
            high, low = max(r['value'] for r in rows), min(r['value'] for r in rows)
            result.append({'kind': 'published_range', 'list': field, 'count': len(rows), 'max': high, 'min': low,
                           'spread': round(high-low, 6), 'scope': '已展示的有效条目；不代表完整总体'})
    series = stats.get('bins') or stats.get('points')
    if series and isinstance(series, list):
        values = [(i, r if _numeric(r) else r.get('value') if isinstance(r, dict) and r.get('state', 'ok') == 'ok' else None) for i, r in enumerate(series)]
        valid = [(i, v) for i, v in values if _numeric(v)]
        if valid:
            maximum = max(v for _, v in valid)
            peak = []
            for i, v in valid:
                if v != maximum:
                    continue
                r = series[i]
                labels = stats.get('labels') or []
                axis = r.get('x') if isinstance(r, dict) else labels[i] if i < len(labels) else None
                peak.append({'index': i, 'axis': axis, 'value': v})
            result.append({'kind': 'series_peaks', 'peaks': peak[:24], 'scope': '已提供序列' if truncated else '完整已发布序列',
                           'indexNote': '索引从 0 开始；只有提供了坐标或标签才可命名时间。'})
            labels = stats.get('labels') or []
            def axis_at(index):
                row = series[index]
                return row.get('x') if isinstance(row, dict) else labels[index] if index < len(labels) else None
            result.append({'kind': 'series_bounds', 'count': len(series),
                           'firstAxis': axis_at(0), 'lastAxis': axis_at(len(series)-1),
                           'peakAtLastPosition': any(i == len(series)-1 and v == maximum for i, v in valid),
                           'scope': '已提供序列' if truncated else '完整已发布序列',
                           'boundary': '截取列表的最后一行不是完整序列终点；峰值也不等于最后一天。'})
    return result
