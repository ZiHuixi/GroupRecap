"""Shared material selected from the resolved scenes at delivery time."""
from __future__ import annotations

import base64
from functools import lru_cache
import json
import math
from pathlib import Path
from urllib.parse import quote


def shared_asset_path(root, relative):
    from .html import _safe_member

    return _safe_member(Path(root) / '_shared' / 'assets', relative, 'shared assets')


@lru_cache(maxsize=16)
def _load_catalog(path, modified):
    return json.loads(path.read_text(encoding='utf-8'))


def catalog(root, collection):
    path = shared_asset_path(root, collection + '/index.json')
    if not path.is_file():
        return {}
    return _load_catalog(path, path.stat().st_mtime_ns)


def _rows(payload):
    if not isinstance(payload, dict):
        return []
    return next((payload[key] for key in ('rows', 'words', 'items')
                 if isinstance(payload.get(key), list)), [])


def _row_key(row, rule):
    return row.get(rule.get('idField')) or row.get(rule.get('field', 'label')) or row.get('word') or row.get('key')


def _keys(data, layout, key, rule):
    for scene in layout.get('scenes', []):
        for module in scene.get('modules', []):
            if module.get('module') != key:
                continue
            options = module.get('options', {})
            if options.get(rule.get('enabledOption')) is False:
                continue
            source = rule.get('source')
            limit = rule.get('limit')
            option_value = options.get(rule.get('limitOption'))
            if isinstance(option_value, (int, float)) and math.isfinite(option_value):
                if limit is not None:
                    limit = max(1, min(limit, math.floor(option_value + 0.5)))
                elif option_value > 0:
                    limit = math.floor(option_value)
            if rule.get('personalChoices'):
                people = data.get('reader', {}).get('outputs', {}).get(source, {}).get('rows', {})
                allowed = data.get('personalSceneIds')
                for member, row in people.items():
                    if row.get('state'):
                        continue
                    if layout.get('member') and layout['member'] != member:
                        continue
                    if allowed is not None and scene['id'] not in allowed.get(member, []):
                        continue
                    choices = [choice for choice in row.get('top', [])
                               if choice.get('label') and choice.get('count', 0) > 0]
                    yield from (_row_key(choice, rule) for choice in choices[:limit])
                    if not choices and row.get('value', 0) > 0:
                        yield _row_key(row, rule)
                continue
            payload = module.get('inputs', {}).get(rule.get('input'))
            if not payload and (not source or module.get('source') == source):
                payload = module.get('payload')
            rows = [row for row in _rows(payload) if not row.get('state')]
            minimum = options.get(rule.get('minimumOption'))
            if isinstance(minimum, (int, float)) and minimum > 0:
                rows = [row for row in rows
                        if type(row.get('value')) in (int, float) and row['value'] >= minimum]
            for row in rows[:limit]:
                yield _row_key(row, rule)


def _resolve_collection(data, layout, key, rule):
    default = rule['collection']
    path_expr = rule.get('collectionFrom')
    if not path_expr:
        return default
    if path_expr == 'provider.faceCollection':
        if isinstance(data.get('faceCollection'), str) and data['faceCollection'].strip():
            return data['faceCollection'].strip()
        from .. import providers
        provider_id = data.get('provider') or (data.get('provenance') or {}).get('provider')
        collection = providers.get(provider_id).face_collection
        return collection or default
    for scene in layout.get('scenes', []):
        for module in scene.get('modules', []):
            if module.get('module') != key:
                continue
            payload = module.get('inputs', {}).get(rule.get('input')) or module.get('payload')
            if not isinstance(payload, dict):
                continue
            cursor = payload
            for part in path_expr.split('.'):
                cursor = cursor.get(part) if isinstance(cursor, dict) else None
            if isinstance(cursor, str) and cursor.strip():
                return cursor.strip()
    return default


def prepare(root, manifest, data, layout, *, preview=False, deferred_scenes=False):
    from .html import ASSET_MAX_BYTES, TemplateError, asset_media_type

    groups = {}
    dynamic = set()
    for key, module in manifest.get('modules', {}).items():
        for rule in module.get('sharedAssets', []):
            collection = _resolve_collection(data, layout, key, rule)
            selected = groups.setdefault(collection, set())
            if preview and deferred_scenes:
                # The editor sends scenes after boot and can change bindings without a reload.
                dynamic.add(collection)
                continue
            current = layout
            if rule.get('personalChoices') and layout.get('scope') != 'person':
                current = data.get('personalLayout', {})
                if preview and any(instance.get('module') == key for scene in current.get('scenes', [])
                                   for instance in scene.get('modules', [])):
                    # Group preview loads individual reader data when members are opened.
                    dynamic.add(collection)
                    continue
            selected.update(str(label).strip('[]/') for label in _keys(data, current, key, rule) if label)
    bundled, files = {}, {}

    def add(relative):
        path = shared_asset_path(root, relative)
        if relative not in files:
            if preview:
                files[relative] = '/api/templates/shared-assets/' + quote(relative, safe='/')
            else:
                try:
                    raw = path.read_bytes()
                except OSError as error:
                    raise TemplateError(f'共享资源读不出来: {relative}') from error
                if len(raw) > ASSET_MAX_BYTES:
                    raise TemplateError(f'共享资源超过内联上限: {relative}')
                mime = asset_media_type(path)
                files[relative] = f'data:{mime};base64,' + base64.b64encode(raw).decode('ascii')
        return relative

    for relative in manifest.get('sharedAssets', []):
        add(relative)
    for collection, selected in groups.items():
        entire_catalog = collection in dynamic
        if not entire_catalog and not selected:
            continue
        entries = bundled.setdefault(collection, {})
        catalog_rows = catalog(root, collection)
        for asset_id, row in catalog_rows.items():
            label = row.get('label', asset_id)
            variants = {kind: filename for kind, filename in row.items() if kind != 'label'}
            if not variants:
                continue
            if (entire_catalog or label in selected) and (label == asset_id or label not in catalog_rows):
                entries[label] = variants
            if entire_catalog or asset_id in selected:
                entries[asset_id] = variants
        for key, variants in entries.items():
            entries[key] = {kind: add(collection + '/' + filename) for kind, filename in variants.items()}
    if files:
        return {'art': bundled, 'files': files}
    return {}
