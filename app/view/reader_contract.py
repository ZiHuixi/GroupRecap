"""Discoverable reading-only extensions; canonical facts remain in OutputSchema."""
from copy import deepcopy

PARTNERS = {'type': 'array', 'maxItems': 12,
            'fields': {'pid': 'published person', 'name': 'published name', 'value': 'number', 'display': 'string'}}

REPEAT_EXAMPLES = {'type': 'array', 'maxItems': 8, 'uniqueBy': 'text',
                   'fields': {'text': 'string', 'count': 'whole segment messages; not this person count',
                              'members': 'published person[]', 'initiator': 'published person or empty',
                              'ts': 'optional timestamp', 'durationSeconds': 'optional number'}}

EXTENSIONS = {
    'word.habit::main': {'rowExtensions': {
        'words': {'type': 'array', 'items': 'string', 'maxItems': 3},
        'wordDetails': {'type': 'array', 'maxItems': 3, 'fields': {'word': 'string', 'count': 'number'}}},
        'projection': 'Sorted personal preferences become words/wordDetails; raw preferences are not exposed.'},
    **{source: {'rowExtensions': {'partners': PARTNERS}, 'direction': direction}
       for source, direction in (
           ('rel.interact::personal', 'both'),
           ('social.replySent::main', 'outgoing'), ('social.replyRecv::main', 'incoming'),
           ('social.atSent::main', 'outgoing'), ('social.atRecv::main', 'incoming'))},
    'rel.closest::personal': {'direction': 'both', 'rowExtensions': {
        'partners': {**PARTNERS, 'fields': {**PARTNERS['fields'],
                                            'sent': 'optional number', 'received': 'optional number'}}}},
    'meme.repeat::personal': {'rowExtensions': {
        'examples': REPEAT_EXAMPLES,
        'startedExamples': {**REPEAT_EXAMPLES, 'selection': 'This person initiated the published segment.'},
        'followedExamples': {**REPEAT_EXAMPLES, 'selection': 'This person joined a segment initiated by another published person.'}},
        'projection': 'Each list is selected independently before its eight-text limit; examples cover qualifying published segments, not every follow counted (which also includes two-message and self repeats).'},
    'play.mbti::main': {'context': {
        'longMessageChars': {'type': 'int', 'optional': True, 'meaning': 'Long-message threshold for the current classification.'},
        'behaviorMaps': {'type': 'array', 'length': 2,
                         'fields': ['xAxis', 'yAxis', 'xLabel', 'yLabel', 'xMax', 'yMax', 'xCutoff', 'yCutoff', 'xSplit', 'ySplit', 'points'],
                         'points': {'key': 'published person', 'x': 'number 0..1', 'y': 'number 0..1'}},
        'people': {'fields': {'key': 'published person', 'name': 'published name', 'type': 'string'}},
        'scale': 'Full eligible cohort, identical for lazy and full reading; never rescale a displayed subset.'}},
}


def contract(source):
    return {'path': 'data.reader.outputs[' + repr(source) + ']',
            'rows': 'published pid -> row; numeric value, formatted display, explicit state/n/minN, optional rank/of; plus declared extra fields',
            **deepcopy(EXTENSIONS.get(source, {}))}
