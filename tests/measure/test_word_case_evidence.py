"""A folded word still cites unmodified source messages from every spelling."""
from app.measure.evidence import phrase_evidence


def test_word_evidence_combines_case_spellings_without_rewriting_source_or_other_domains():
    rows = [('one', 1, 5, '谈谈GPT', 0), ('two', 2, 5, '谈谈gpt', 0),
            ('two', 3, 9, '再谈Gpt和GPT', 0)]
    folded = phrase_evidence(rows, ['gpt'], fold_ascii_case=True)['gpt']
    assert folded['samples'] == ['谈谈GPT', '谈谈gpt', '再谈Gpt和GPT']
    assert folded['senders'] == [{'pid': 'two', 'count': 2}, {'pid': 'one', 'count': 1}]
    assert phrase_evidence(rows, ['gpt'])['gpt']['samples'] == ['谈谈gpt']
    assert phrase_evidence([('one', 1, 1, 'İ', 0)], ['i'], fold_ascii_case=True)['i']['samples'] == []
