"""Deliver analysis facts and composed scenes directly to a template."""
from copy import deepcopy
from .html import render
from ..view.reader import reader
from ..compose.expand import expand
from .html import read_manifest, template_dir


PROJECT_NAME = "GroupRecap"
PROJECT_URL = "https://github.com/ZiHuixi/GroupRecap"

def allow_review_expressions(analysis, manifest, scope):
    hide = analysis.get('privacy', {}).get('hide', [])
    return scope == 'group' and manifest.get('reviewExpressions', False) and not set(hide).intersection(
        {'excerpts', 'nickname', 'uin', 'group_name', 'group_id', 'filename', 'precise_time'}
    )


def _without_copy_drafts(value):
    """Publish resolved copy only; editable plans may retain stale or hidden drafts."""
    if isinstance(value, dict):
        return {key: _without_copy_drafts(child) for key, child in value.items() if key != "_aiCopy"}
    if isinstance(value, list):
        return [_without_copy_drafts(child) for child in value]
    return value


def render_analysis(analysis, layout, *, root=None, avatars=None, preview=False, media=None, preview_usage=None,
                    avatar_cache=None, review_expressions=None, deferred_scenes=False):
    data = {key: deepcopy(analysis[key]) for key in
            ("analysisId", "group", "roster", "addressing", "privacy") if key in analysis}
    provider_id = (analysis.get("provenance") or {}).get("provider")
    declared_caps = (analysis.get("provenance") or {}).get("capabilities")
    if provider_id:
        from .. import providers
        spec = providers.get(provider_id)
        data["provider"] = spec.id
        if spec.face_collection:
            data["faceCollection"] = spec.face_collection
        if spec.face_label:
            data["faceLabel"] = spec.face_label
        caps = declared_caps if isinstance(declared_caps, list) else sorted(spec.static_capabilities)
        data["capabilities"] = sorted(set(caps))
    elif isinstance(declared_caps, list):
        data["capabilities"] = sorted(set(declared_caps))
    hide = set(analysis.get("privacy", {}).get("hide", []))
    raw_avatars = {} if "avatar" in hide else deepcopy(avatars or {})
    group_avatar_uri = raw_avatars.pop("__group__", "")
    if group_avatar_uri and isinstance(data.get("group"), dict) and not hide.intersection({"group_name", "group_id", "avatar"}):
        data["group"]["avatarUrl"] = group_avatar_uri
    data["avatars"] = raw_avatars
    data["media"] = deepcopy(media or {"images": {}, "personal": {}, "summary": {}})
    if analysis.get("addressing") == "uin" and not {"uin", "avatar"}.intersection(analysis.get("privacy", {}).get("hide", [])):
        for row in analysis.get("roster", []):
            if row.get("avatarUrl"):
                data["avatars"].setdefault(row["pid"], row["avatarUrl"])
    manifest = read_manifest(template_dir(layout["theme"], root))
    if "personal_entry" not in hide:
        image_limit = max(10, manifest.get("personalImageLimit", 10))
        data["reader"] = reader(analysis, member=(layout.get("member") or "") if preview else None,
                                personal_image_limit=image_limit)
        if preview:
            data["readerUrl"] = "/api/analysis/" + analysis["analysisId"] + "/preview-reader/" + manifest["id"] + "/"
    if allow_review_expressions(analysis, manifest, layout.get('scope', 'group')):
        if review_expressions is None:
            from ..view.text_review import candidates
            review_expressions = [dict(text=row['word'], value=row['count']) for row in candidates(analysis)
                                  if row['domain'] == 'meme' and not row['word'].isdecimal()]
        excluded = set(analysis.get('provenance', {}).get('inputSettings', {}).get('excludedMemes', []))
        data['reviewExpressions'] = [row for row in review_expressions if row['text'] not in excluded]
    attribution = {
        "project": {"name": PROJECT_NAME, "url": PROJECT_URL},
        "template": manifest.get("name") or manifest["id"],
    }
    if "author" in manifest:
        attribution["author"] = manifest["author"]
    data["attribution"] = attribution
    if manifest.get('rasterAvatars'):
        if preview:
            from urllib.parse import quote
            data['rasterAvatarsUrl'] = '/api/analysis/' + analysis['analysisId'] + '/preview-raster-avatars?template=' + quote(layout['theme'], safe='')
        else:
            from .raster_avatars import prepare
            raster = prepare(analysis, layout, manifest, data['avatars'], cache=avatar_cache)
            data['media']['rasterAvatars'] = raster
            for pid in raster:
                data['avatars'].pop(pid, None)
            for row in data['roster']:
                if row['pid'] in raster:
                    row.pop('avatarUrl', None)
    elif not preview and avatar_cache is not None:
        for pid, url in data['avatars'].items():
            if url.startswith('https:'):
                data['avatars'][pid] = avatar_cache.read(url) or url
    if "personalPlan" in manifest and "personal_entry" not in hide:
        plan = {'theme': manifest['id'], 'personal': layout.get('plan')} if layout.get('scope') == 'person' else layout.get('plan')
        data["personalLayout"] = expand(manifest, analysis, plan, scope="person")
        if any(it.get('personalWhen') for sc in data['personalLayout']['scenes'] for it in sc['modules']):
            from ..compose.visibility import scene_ids
            reading = reader(analysis) if preview else data['reader']
            data['personalSceneIds'] = {m['pid']: scene_ids(data['personalLayout'], reading, m['pid']) for m in data['roster']}
    if "personal_entry" in hide:
        data.pop("reader", None)
        data.pop("readerUrl", None)
        data.pop("personalSceneIds", None)
        data.pop("personalLayout", None)
        data["media"]["personal"] = {}
    if preview_usage is not None:
        has_group_copy = any(instance.get("copy", {}).get("texts")
                             for scene in layout["scenes"] for instance in scene["modules"])
        personal_ids = {pid: set(ids) for pid, ids in data.get("personalSceneIds", {}).items()}
        has_personal_copy = any(
            pid not in personal_ids or scene["id"] in personal_ids[pid]
            for scene in data.get("personalLayout", {}).get("scenes", [])
            for instance in scene["modules"] for pid in instance.get("copy", {}).get("texts", {})
        )
        preview_usage.update(copy=has_group_copy or has_personal_copy,
                             media=len(data["media"]["images"]),
                             media_selected=data["media"]["summary"].get("selected", 0))
    if "personalLayout" in data:
        data["personalLayout"] = _without_copy_drafts(data["personalLayout"])
    published_layout = _without_copy_drafts(layout)
    if not preview:
        # Resolved scenes are sufficient for a published report. Editable plans
        # contain exclusions, stale text and IDs that must not be shipped.
        published_layout.pop("plan", None)
        if "personalLayout" in data:
            data["personalLayout"].pop("plan", None)
    return render(layout["theme"], data, published_layout, root=root,
                  deferred_scenes=deferred_scenes, asset_url_prefix=("/api/templates/" + layout["theme"] + "/assets/") if preview else None)
