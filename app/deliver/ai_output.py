"""Recover harmless output formatting; validate each identified slot independently."""
from __future__ import annotations

import json
import re


class GeneratedCopies(dict):
    def __init__(self, texts, notices):
        super().__init__(texts)
        self.notices = notices


def _decode(content):
    content = content.strip().lstrip('\ufeff').strip()
    fence = re.fullmatch(r'```(?:json)?\s*\n?([\s\S]*?)\n?```', content, flags=re.I)
    if fence:
        content = fence.group(1).strip()
    try:
        decoded = json.loads(content)
    except json.JSONDecodeError as error:
        raise ValueError(f'模型正文不是有效 JSON（第 {error.lineno} 行、第 {error.colno} 列），当前接口需要返回 items 数组') from None
    rows = decoded.get('items') if isinstance(decoded, dict) else decoded
    if not isinstance(rows, list) or not rows or len(rows) > 1000:
        raise ValueError('items 必须是非空数组，且以原始槽位 ID 标识每处文案')
    return rows


def _normalize(text):
    text = re.sub(r'\s+', ' ', text.strip())
    for left, right in [('**', '**'), ('`', '`'), ('“', '”'), ('「', '」'), ('"', '"')]:
        if len(text) > len(left) + len(right) and text.startswith(left) and text.endswith(right):
            text = text[len(left):-len(right)].strip()
    return text


def validated_copies(tasks, content):
    rows = _decode(content)
    allowed = {t['id']: t for t in tasks}
    identified, duplicates = {}, set()
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get('id'), str) or row['id'] not in allowed:
            continue
        key = row['id']
        if key in identified:
            duplicates.add(key)
        identified[key] = row
    if not set(identified) - duplicates:
        raise ValueError('本批未取得可核对的文案：槽位 ID 缺失、重复或不匹配')

    result, notices = {}, []
    for index, task in enumerate(tasks, 1):
        key, slot = task['id'], task['slot']
        low, high = slot.get('minChars', 1), slot['maxChars']
        row = identified.get(key)
        raw = row.get('text') if row else None
        text, reason = '', ''
        if key in duplicates:
            reason = '槽位 ID 重复，无法确定采用哪一条'
        elif row is None:
            reason = '模型漏回了这一处文案'
        elif not isinstance(raw, str):
            reason = '文案 text 不是字符串'
        elif len(raw) > 4000:
            reason = '文案明显超出短评长度'
        else:
            text = _normalize(raw)
            if not (text == '' and slot.get('allowEmpty')) and not low <= len(text) <= high:
                reason = f'文案为 {len(text)} 字符，版面允许 {low}–{high} 字符'
        if reason:
            previous = task.get('existing', '').strip() if task.get('fresh') else ''
            text = previous if low <= len(previous) <= high else ''
            fallback = '已有有效文案' if text else '主题默认文案'
            notices.append({'id': key, 'kind': 'fallback',
                            'message': f'第 {index} 处：{reason}，已沿用{fallback}；其他文案正常保留，可单独重写此处。'})
        elif len(text) > slot.get('targetChars', high):
            notices.append({'id': key, 'kind': 'adjusted',
                            'message': f'超过建议的 {slot["targetChars"]} 字符，但在版面 {high} 字符内，已完整保留。'})
        elif text != raw.strip():
            notices.append({'id': key, 'kind': 'adjusted', 'message': '已清理引号或格式包装，正文未截断。'})
        result[key] = text
    return GeneratedCopies(result, notices)
