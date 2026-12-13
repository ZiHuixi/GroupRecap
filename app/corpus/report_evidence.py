"""Private candidate pools and public review projections, outside report JSON."""
from __future__ import annotations

from dataclasses import asdict
from collections import OrderedDict
from contextlib import closing
import json
import re
import sqlite3
import zstandard

from .codec import dumps

POOLS = ('allCandidates','suppressedCandidates','discoveryEvidence')
DDL = '''
CREATE TABLE IF NOT EXISTS report_pools(analysis_id TEXT,item TEXT,output TEXT,payload BLOB,
    PRIMARY KEY(analysis_id,item,output)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS review_catalog(analysis_id TEXT,domain TEXT,word TEXT,rank INTEGER,summary TEXT,
    PRIMARY KEY(analysis_id,domain,word)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS review_order ON review_catalog(analysis_id,rank);
CREATE TABLE IF NOT EXISTS review_patterns(analysis_id TEXT,domain TEXT,word TEXT,variant INTEGER,spec TEXT,scope TEXT,
    PRIMARY KEY(analysis_id,domain,word,variant)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS numeric_context(analysis_id TEXT PRIMARY KEY,payload TEXT);
CREATE TABLE IF NOT EXISTS review_meta(analysis_id TEXT PRIMARY KEY,families TEXT);
'''


def initialize(store):
    with store.connect() as db:
        db.executescript(DDL)


def exact_variant_key(owner, word):
    return '\0' + dumps([owner, word])


def save_pattern(db,analysis_id,domain,word,variant,pattern,scope,snapshot):
    from ..view.text_review_context import _ExactExpressionPattern,_NumericPattern,_ValidatedBodyPattern,_NormalizedPattern
    if isinstance(pattern,_NumericPattern):
        spec = dict(kind='numeric',word=word,signature=pattern.pattern[2])
        if db.execute('SELECT 1 FROM numeric_context WHERE analysis_id=?',(analysis_id,)).fetchone() is None:
            payload = dict(expressions=list(pattern.expressions.values()),signature=pattern.pattern[2],
                params={item:snapshot['params'].get(item,{}) for item in ('meme.hot','meme.stats')})
            db.execute('INSERT INTO numeric_context VALUES(?,?)',(analysis_id,dumps(payload)))
    elif isinstance(pattern,_ExactExpressionPattern):
        spec = dict(kind='positions',key=pattern.pattern)
    elif isinstance(pattern,_ValidatedBodyPattern):
        spec = dict(kind='bodies',terms=sorted(pattern.terms))
    elif isinstance(pattern,_NormalizedPattern):
        spec = dict(kind='normalized',terms=sorted(pattern.terms),options=asdict(pattern.options), expressionVariants=True)
    else:
        spec = dict(kind='regex',pattern=pattern.pattern,flags=pattern.flags)
    db.execute('INSERT OR REPLACE INTO review_patterns VALUES(?,?,?,?,?,?)',
        (analysis_id,domain,word,int(variant),dumps(spec),dumps(scope)))


def numeric_pattern(store,analysis_id,word,signature=None):
    from ..view.text_review_context import _NumericPattern,_ExpressionCoverage
    cache = getattr(store,'_numeric_contexts',None)
    if cache is None:
        cache = store._numeric_contexts = OrderedDict()
    if analysis_id in cache:
        payload,coverage,charge = cache[analysis_id]
        cache.move_to_end(analysis_id)
    else:
        with store.connect() as db:
            row = db.execute('SELECT payload FROM numeric_context WHERE analysis_id=?',(analysis_id,)).fetchone()
        if row is None:
            return None
        payload = json.loads(row[0])
        payload['expressions'] = {value['word']:value for value in payload['expressions']}
        coverage = _ExpressionCoverage(payload['expressions'].values(),payload['params'])
        charge = len(row[0].encode('utf-8'))*8
        if charge<=16*1024**2:
            while cache and (len(cache)>=2 or sum(value[2] for value in cache.values())+charge>16*1024**2):
                cache.popitem(last=False)
            cache[analysis_id] = payload,coverage,charge
    return _NumericPattern(word,payload['expressions'],coverage,signature or payload['signature'])


def load_pattern(store,analysis_id,domain,word,variant):
    from ..view.text_review_context import _ExactExpressionPattern,_ValidatedBodyPattern,_NormalizedPattern
    from ..measure.toolkit.memes import MemeOptions
    with store.connect() as db:
        row = db.execute('SELECT spec,scope FROM review_patterns WHERE analysis_id=? AND domain=? AND word=? AND variant=?',
            (analysis_id,domain,word,int(variant))).fetchone()
        if row is None:
            return None
        spec,scope = json.loads(row[0]),json.loads(row[1])
    if spec['kind'] == 'regex':
        pattern = re.compile(spec['pattern'],spec['flags'])
    elif spec['kind'] == 'positions':
        pattern = _ExactExpressionPattern(spec['key'])
    elif spec['kind'] == 'bodies':
        pattern = _ValidatedBodyPattern(spec['terms'])
    elif spec['kind'] == 'normalized':
        pattern = _NormalizedPattern(spec['terms'],{},options=MemeOptions(**spec['options']))
        if not spec.get('expressionVariants'):
            raise ValueError('文字审计索引格式无效，请重新分析')
    else:
        pattern = numeric_pattern(store,analysis_id,word,spec['signature'])
    return pattern,scope


def publish_projection(store,private,published):
    from ..view.text_review import candidates,family_groups
    initialize(store)
    ident = private['analysisId']
    with store.connect() as db:
        for item,outputs in private['measures'].items():
            for output,measure in outputs.items():
                values = {key:measure.get('facts',{})[key] for key in POOLS if key in measure.get('facts',{})}
                if values:
                    db.execute('INSERT OR REPLACE INTO report_pools VALUES(?,?,?,?)',
                        (ident,item,output,zstandard.ZstdCompressor(level=3).compress(dumps(values).encode())))
        db.execute('DELETE FROM review_catalog WHERE analysis_id=?',(ident,))
        for rank,row in enumerate(candidates(published)):
            db.execute('INSERT INTO review_catalog VALUES(?,?,?,?,?)',(ident,row['domain'],row['word'],rank,dumps(row)))
        db.execute('INSERT OR REPLACE INTO review_meta VALUES(?,?)',
                   (ident, dumps(dict(families=family_groups(published)))))
    for outputs in published['measures'].values():
        for measure in outputs.values():
            for key in POOLS:
                pool = measure.get('facts',{}).pop(key,None)
                if pool is not None:
                    measure['facts'][key+'Count'] = len(pool)
    published['provenance']['localEvidence'] = True


def restore_pools(path,snapshot):
    with sqlite3.connect(path) as db:
        rows = db.execute('SELECT item,output,payload FROM report_pools WHERE analysis_id=?',(snapshot['analysisId'],)).fetchall()
    for item,output,payload in rows:
        values = json.loads(zstandard.ZstdDecompressor().decompress(payload))
        facts = snapshot['measures'][item][output]['facts']
        for key,value in values.items():
            facts.pop(key+'Count',None)
            facts[key] = value


def require_projection(path, ident):
    with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True)) as db:
        if db.execute('SELECT 1 FROM review_meta WHERE analysis_id=?', (ident,)).fetchone() is None:
            raise ValueError('报告缺少文字审计数据')


def report_expressions(path, ident):
    """Read only the text and frequency from the audit's expression category."""
    with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True)) as db:
        db.create_function('is_decimal', 1, str.isdecimal, deterministic=True)
        rows = db.execute("""SELECT word, json_extract(summary,'$.count') FROM review_catalog
            WHERE analysis_id=? AND domain='meme' AND NOT is_decimal(word) ORDER BY rank""", (ident,))
        return [dict(text=text, value=count) for text, count in rows]


def final_word_counts(path, ident):
    from ..core.word_keys import word_key

    with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True)) as db:
        if db.execute('SELECT 1 FROM review_meta WHERE analysis_id=?', (ident,)).fetchone() is None:
            raise ValueError('报告缺少文字审计数据')
        rows = db.execute("""SELECT word, json_extract(summary, '$.wordFrequency')
            FROM review_catalog WHERE analysis_id=? AND domain='word'""", (ident,))
        return {word_key(word): (word, count) for word, count in rows if count is not None}


def review_word_frequency(store, analysis_id, word):
    from ..measure.toolkit.word_keys import word_key

    with store.connect() as db:
        row = db.execute("SELECT summary FROM review_catalog WHERE analysis_id=? AND domain='word' AND word=?",
                         (analysis_id, word)).fetchone()
        if row is None:
            # The review key folds ASCII case only.
            rows = db.execute("SELECT word,summary FROM review_catalog WHERE analysis_id=? AND domain='word' "
                              "AND lower(word)=lower(?)", (analysis_id, word))
            row = next(((payload,) for spelling, payload in rows if word_key(spelling) == word_key(word)), None)
    return json.loads(row[0]).get('wordFrequency') if row is not None else None


def _catalog_order(domain, order, source):
    # rank was assigned using the maximum observation across all sources.
    # A high adjacent-pair count is not a high final token frequency.
    if source:
        return "(SELECT value FROM json_each(summary, '$.counts') WHERE key=?) DESC, rank", [source]
    if order == 'rank':
        return 'rank', []
    if domain == 'word':
        priority = "json_extract(summary,'$.wordFrequency') IS NOT NULL DESC, " if order == 'cloud' else ''
        return priority + """coalesce(json_extract(summary,'$.wordFrequency'),
            json_extract(summary,'$.deduplicatedWordFrequency'),
            json_extract(summary,'$.counts."word.abbrev::main"'),
            json_extract(summary,'$.counts."word.kaomoji::main"')) DESC, rank""", []
    return """coalesce(
        CASE WHEN json_extract(summary,'$.supportScope')='review_positions'
            THEN json_extract(summary,'$.counts."meme.hot::main"') END,
        json_extract(summary,'$.counts."meme.stats::main::allCandidates"'),
        json_extract(summary,'$.counts."meme.hot::main"'),
        json_extract(summary,'$.counts."meme.numeric::main"')) DESC, rank""", []


def projection(path,ident,*,offset=0,limit=200,domain='',query='',admitted=False,kind='',source='',order='rank'):
    with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True)) as db:
        meta = db.execute('SELECT families FROM review_meta WHERE analysis_id=?',(ident,)).fetchone()
        if meta is None:
            raise ValueError('报告缺少文字审计数据')
        saved = json.loads(meta[0])
        if not isinstance(saved, dict) or not isinstance(saved.get('families'), list):
            raise ValueError('文字审计索引格式无效，请重新分析')
        families = saved['families']
        where,args = 'analysis_id=?',[ident]
        if domain:
            where += ' AND domain=?'
            args.append(domain)
        if kind:
            db.create_function('is_decimal',1,str.isdecimal,deterministic=True)
            where += ' AND is_decimal(word)=?'
            args.append(kind == 'numeric')
        if admitted:
            where += """ AND EXISTS (SELECT 1 FROM json_each(json_extract(summary,'$.sources')) source
                WHERE source.value NOT LIKE 'word.pairs::%'
                AND source.value NOT LIKE '%::suppressedCandidates'
                AND source.value NOT LIKE '%::family::%')"""
        # Offer sources from the entire tab, even when a search has no hits.
        extra = {}
        if order != 'rank' and offset == 0:
            refs = db.execute("SELECT DISTINCT ref.value FROM review_catalog, json_each(summary,'$.sources') ref "
                              "WHERE " + where + " ORDER BY ref.value", args)
            extra['availableSources'] = [ref for ref, in refs]
        if source:
            where += " AND EXISTS (SELECT 1 FROM json_each(summary,'$.sources') WHERE value=?)"
            args.append(source)
        if query:
            where += ''' AND (instr(lower(word),lower(?))>0 OR EXISTS(
                SELECT 1 FROM json_each(json_extract(summary,'$.variants')) term
                WHERE instr(lower(json_extract(term.value,'$.text')),lower(?))>0) OR EXISTS(
                SELECT 1 FROM json_each(json_extract(summary,'$.expressionFamilies')) family
                WHERE instr(lower(json_extract(family.value,'$.template')),lower(?))>0 OR EXISTS(
                    SELECT 1 FROM json_each(family.value,'$.members') member
                    WHERE instr(lower(json_extract(member.value,'$.text')),lower(?))>0)))'''
            args.extend([query]*4)
        total = db.execute('SELECT COUNT(*) FROM review_catalog WHERE '+where,args).fetchone()[0]
        ordering, params = _catalog_order(domain, order, source)
        rows = db.execute('SELECT summary FROM review_catalog WHERE '+where+' ORDER BY '+ordering+' LIMIT ? OFFSET ?',
                          [*args,*params,limit,offset]).fetchall()
    return dict(candidates=[json.loads(row[0]) for row in rows],familyGroups=families,
        total=total,hasMore=offset+limit<total,**extra)
