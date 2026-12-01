"""Read a frozen dataset from a built-in NapCat capture task."""
import json
from pathlib import Path

from app.corpus.snapshot import open_export


def load_capture(task_state):
    path = Path(task_state).resolve()
    if path.name != 'state.json' or path.parent.parent.name != 'tasks':
        raise ValueError('Select a native NapCat task state from napcat/tasks/<id>/state.json')
    state = json.loads(path.read_text(encoding='utf-8'))
    if state.get('status') not in ('complete', 'complete_with_warnings') or not state.get('dataset'):
        raise ValueError('The capture needs a completed native dataset')
    return open_export(path.parents[2], state['dataset'])
