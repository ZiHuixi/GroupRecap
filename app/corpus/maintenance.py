"""Reachability collection for private run evidence, under idle worker leases."""
from pathlib import Path
import json
import sqlite3

from .evidence import prune_match_groups


def prune_evidence(path, data_root):
    path, data_root = Path(path), Path(data_root)
    if not path.exists():
        return 0
    live = {file.stem for file in (data_root/'analyses').glob('*.json')}
    for state in (data_root/'jobs').glob('*.state.json'):
        value = json.loads(state.read_text(encoding='utf-8'))
        if not value.get('done'):
            live.add(value['analysisId'])
    # Retain queued owners too: they pin inputs before starting a worker.
    for request in (data_root/'jobs').glob('*.request.json'):
        ident = request.name.removesuffix('.request.json')
        if not (data_root/'jobs'/(ident+'.state.json')).exists():
            live.add(ident)
    with sqlite3.connect(path) as db:
        db.execute('PRAGMA foreign_keys=ON')
        db.execute('CREATE TEMP TABLE live(analysis_id TEXT PRIMARY KEY)')
        db.executemany('INSERT INTO live VALUES(?)',((ident,) for ident in live))
        removed = db.execute('SELECT count(DISTINCT analysis_id) FROM review_patterns WHERE analysis_id NOT IN (SELECT analysis_id FROM live)').fetchone()[0]
        for table in ('report_pools','review_catalog','review_patterns','numeric_context','review_meta','review_query_pins','review_scope_pins'):
            db.execute(f'DELETE FROM {table} WHERE analysis_id NOT IN (SELECT analysis_id FROM live)')
        db.execute('DELETE FROM review_queries WHERE signature IS NULL OR signature NOT IN (SELECT signature FROM review_query_pins)')
        prune_match_groups(db)
        db.execute('DELETE FROM review_rosters WHERE signature NOT IN (SELECT signature FROM review_scope_pins)')
    return removed
