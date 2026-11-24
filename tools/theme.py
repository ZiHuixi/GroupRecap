"""Agent-facing theme workspace, catalog, verification and publishing commands."""
from __future__ import annotations
import argparse
from copy import deepcopy
import json
from pathlib import Path
import shutil
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app.compose.expand import expand
from app.compose.manifest import accepts
from app.declare.analysis import validate_analysis
from app.declare.registry import OUTPUTS_BY_REF
from app.deliver import html
from app.deliver.analysis import render_analysis
from app.deliver.site import site_archive
from tools.theme_catalog import catalog
from tools import check_theme

THEMES = ROOT / 'templates'
WORKSHOP = THEMES / '_workshop'
TOOLKIT = THEMES / '_toolkit'
DATASET = TOOLKIT / 'dataset/analysis.json'
SEED = TOOLKIT / 'starter'


def require_id(value):
    if not isinstance(value, str) or not html.TEMPLATE_ID_RE.fullmatch(value):
        raise ValueError('主题 id 只能包含小写字母、数字、连字符和下划线，长度 1–32')
    return value


def folder_for(value):
    # A published ID always means the shipped theme. A workshop checkout may
    # share that ID, so require an explicit local path when testing that draft.
    explicit = Path(value)
    if (explicit.is_absolute() or '/' in value or '\\' in value) and (explicit / 'manifest.json').is_file():
        return explicit.resolve()
    name = require_id(value)
    for folder in (THEMES / name, WORKSHOP / name):
        if (folder / 'manifest.json').is_file():
            return folder
    raise ValueError('找不到主题：' + name)


def load_analysis(raw=''):
    path = Path(raw).resolve() if raw else DATASET
    snapshot = json.loads(path.read_text(encoding='utf-8-sig'))
    validate_analysis(snapshot)
    return snapshot


def preview_avatars(snapshot, path=''):
    if not path:
        return {}
    if snapshot.get('addressing') != 'uin' or 'avatar' in snapshot.get('privacy', {}).get('hide', []):
        raise ValueError('头像 zip 预览需要保留账号且允许显示头像的 Analysis')
    if not Path(path).is_file():
        raise ValueError('找不到头像 zip：' + str(path))
    from app.deliver.assets import load_avatars
    return load_avatars(path, [row['pid'] for row in snapshot['roster']]).as_data_uris()


def payload_files(folder, manifest):
    document, styles, scripts = html.resolve_entry(folder, manifest)
    files = [folder / 'manifest.json', document, *styles, *scripts]
    preview = html.template_preview(folder)
    if preview is not None:
        files.append(preview)
    for asset in manifest.get('assets', []):
        path = (folder / asset['path']).resolve()
        if not path.is_relative_to(folder.resolve()) or not path.is_file():
            raise ValueError('资源路径无效：' + str(asset.get('path')))
        files.append(path)
    return list(dict.fromkeys(files))


def copy_payload(source, target, manifest):
    for path in payload_files(source, manifest):
        relative = path.resolve().relative_to(source.resolve())
        output = target / relative
        output.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, output)


def module_node(manifest, module_id, serial=0, source=None):
    module = manifest['modules'][module_id]
    node = {'module': module_id}
    if module.get('accepts'):
        if source is None:
            source = next((ref for ref in OUTPUTS_BY_REF if accepts(module, {'itemId': ref[0], 'outputId': ref[1]})), None)
            source = '::'.join(source) if source else ''
        if source:
            node['source'] = source
    tier = module['tier']
    if tier == 'full':
        return dict(node, id='module-' + str(serial))
    background = next((key for key, spec in manifest.get('slotModules', {}).items() if spec['tier'] == tier), None)
    if background is None:
        raise ValueError(module_id + ' 没有同档位槽位模块')
    slots = manifest['slotModules'][background]['slots']
    return {'id': 'module-' + str(serial), 'background': background,
            'modules': [node] + [{'module': ''} for _ in slots[1:]]}


def coverage(manifest):
    refs = []
    for item_id, output_id in OUTPUTS_BY_REF:
        ref = {'itemId': item_id, 'outputId': output_id}
        matches = [key for key, spec in manifest['modules'].items()
                   if accepts(spec, ref) or item_id + '::' + output_id in spec.get('inputs', {}).values()]
        refs.append({'ref': item_id + '::' + output_id, 'modules': matches})
    return {'total': len(refs), 'covered': sum(bool(row['modules']) for row in refs),
            'missing': [row['ref'] for row in refs if not row['modules']], 'outputs': refs}


def coverage_plan(manifest, scope="group"):
    # One dedicated full module per output. General themes may cover fewer outputs.
    nodes = []
    for row in coverage(manifest)['outputs']:
        candidates = [key for key in row['modules'] if manifest['modules'][key].get('scope', 'group') == scope and manifest['modules'][key]['tier'] == 'full'
                      and row['ref'] in manifest['modules'][key].get('accepts', [])]
        if candidates:
            chosen = candidates[0]
            nodes.append(module_node(manifest, chosen, len(nodes), row['ref']))
    plan = {'theme': manifest['id'], 'mode': 'custom', 'items': nodes}
    return {'theme': manifest['id'], 'personal': plan} if scope == 'person' else plan


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(path)


def browser_open(playwright, executable=''):
    if executable:
        return playwright.chromium.launch(executable_path=executable, headless=True)
    try:
        return playwright.chromium.launch(headless=True)
    except Exception:
        return playwright.chromium.launch(channel='chrome', headless=True)


def editor_probes(manifest, layout, plan, scope):
    """Apply unique text edits through the same Plan overrides the inspector uses."""
    edited = deepcopy(plan) if plan is not None else {"theme": manifest["id"]}
    scoped = edited.setdefault("personal", {"theme": manifest["id"]}) if scope == "person" else edited
    overrides = scoped.setdefault("overrides", {})
    probes = []
    for scene in layout["scenes"]:
        for slot, instance in enumerate(scene["modules"]):
            module = manifest["modules"].get(instance["module"], {})
            address = f'{scene["id"]}.{slot}' if scene.get("background") else scene["id"]
            fields = [("options", key) for key, spec in module.get("options", {}).items()
                      if spec["type"] in ("text", "longtext")]
            if "note" in module.get("dataControls", []):
                fields.append(("data", "note"))
            for field, key in fields:
                marker = f"编辑校验 {len(probes) + 1:04d}·"
                overrides.setdefault(address, {}).setdefault(field, {})[key] = marker
                probes.append({"scene": scene["id"], "slot": slot if scene.get("background") else None,
                               "module": instance["module"], "key": key, "marker": marker})
    return edited, probes


def verify_editor_browser(page, target, probes):
    page.goto(target.as_uri())
    page.wait_for_selector('[data-scene]', state='attached')
    missing = page.evaluate('''probes => probes.filter(probe => {
        const scene = document.querySelector(`[data-scene="${CSS.escape(probe.scene)}"]`);
        const owner = probe.slot === null ? scene : scene?.querySelector(`[data-slot="${probe.slot}"]`);
        const module = owner?.querySelector(`[data-mod="${CSS.escape(probe.module)}"]`);
        return !module?.textContent.includes(probe.marker);
    })''', probes)
    return [f'{row["scene"]} · {row["module"]}.{row["key"]} 没有在模块中渲染修改后的文案'
            for row in missing]


def verify_browser(folder, snapshot, *, all_modules=False, executable='', shots=None, pages=None,
                   avatars=None, scope="group", member=None, editor=False):
    from playwright.sync_api import sync_playwright
    manifest = html.read_manifest(folder)
    plans = [None]
    if all_modules:
        keys = [key for key, spec in manifest['modules'].items() if spec.get('scope', 'group') == scope]
        # Every declared module, including compact variants, uses the real composer.
        plans += [{'theme': manifest['id'], 'mode': 'custom',
                   'items': [module_node(manifest, key, i) for i, key in enumerate(keys[start:start+50])]}
                  for start in range(0, len(keys), 50)]
    if scope == 'person':
        plans = [{'theme': manifest['id'], 'personal': plan} if plan else None for plan in plans]
    report = {'theme': manifest['id'], 'modules': len(manifest['modules']), 'checks': [], 'errors': []}
    with tempfile.TemporaryDirectory(prefix='theme-verify-') as tmp, sync_playwright() as pw:
        browser = browser_open(pw, executable)
        try:
            for batch, plan in enumerate(plans):
                layout = expand(manifest, snapshot, plan, scope=scope, member=member)
                target = Path(tmp) / ('batch-' + str(batch) + '.html')
                target.write_text(render_analysis(snapshot, layout, root=folder.parent, avatars=avatars), encoding='utf-8')
                for width, height in [(390, 844), (1440, 1000)]:
                    page = browser.new_page(viewport={'width': width, 'height': height}, reduced_motion='reduce')
                    errors = []
                    page.on('pageerror', lambda error: errors.append(str(error)))
                    page.goto(target.as_uri())
                    page.wait_for_selector('[data-scene]')
                    page.wait_for_timeout(100)
                    count = page.locator('[data-scene]').count()
                    if count != len(layout['scenes']):
                        errors.append('DOM 屏数与 Scene 不一致')
                    overflow = page.evaluate('''() => Array.from(document.querySelectorAll('[data-scene]')).filter(p=>p.scrollWidth>p.clientWidth+2 || p.scrollHeight>p.clientHeight+2).map(p=>p.dataset.scene)''')
                    if overflow:
                        errors.append('页面越界：' + ','.join(overflow))
                    if all_modules:
                        for scene_node in page.locator('[data-scene]').all():
                            scene_node.scroll_into_view_if_needed()
                            page.wait_for_timeout(20)
                        page.wait_for_timeout(80)
                    covered = page.evaluate('''() => {const p=document.querySelector('[data-scene]');if(!p)return false;const r=p.getBoundingClientRect();const cx=Math.max(1,Math.min(innerWidth-1,r.x+r.width/2));const cy=Math.max(1,Math.min(innerHeight-1,r.y+r.height/2));const hit=document.elementFromPoint(cx,cy);return !!hit && !!hit.closest('.stage-overlay');}''')
                    if covered:
                        errors.append('舞台覆盖层遮挡了报告')
                    bad = page.locator('.stage-fail').count()
                    if bad:
                        errors.append('主题启动失败')
                    report['checks'].append({'batch': batch, 'width': width, 'scenes': count, 'issues': layout['issues']})
                    report['errors'].extend(errors)
                    if batch == 0 and shots:
                        shots.mkdir(parents=True, exist_ok=True)
                        selected = pages or list(range(1, min(count, 5)+1))
                        for number in selected:
                            if not 1 <= number <= count:
                                raise ValueError('截图屏号超出范围：' + str(number))
                            node = page.locator('[data-scene]').nth(number-1)
                            node.scroll_into_view_if_needed()
                            page.wait_for_timeout(120)
                            node.screenshot(path=str(shots / f'{width}-{number:03d}.png'))
                    page.close()
                if editor:
                    edited, probes = editor_probes(manifest, layout, plan, scope)
                    if not probes:
                        continue
                    edited_layout = expand(manifest, snapshot, edited, scope=scope, member=member)
                    target = Path(tmp) / f'editor-{batch}.html'
                    target.write_text(render_analysis(snapshot, edited_layout, root=folder.parent, avatars=avatars),
                                      encoding='utf-8')
                    page = browser.new_page(viewport={'width': 390, 'height': 844}, reduced_motion='reduce')
                    try:
                        page.on('pageerror', lambda error: report['errors'].append(str(error)))
                        report['errors'].extend(verify_editor_browser(page, target, probes))
                        report['checks'].append({'batch': batch, 'editorProbes': len(probes)})
                    finally:
                        page.close()
        finally:
            browser.close()
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description='主题创作：目录、脚手架、覆盖、预览、浏览器验证、发布')
    subs = parser.add_subparsers(dest='command', required=True)
    subs.add_parser('list')
    new = subs.add_parser('new');new.add_argument('id');new.add_argument('--name', default='');new.add_argument('--from', dest='source', default='')
    refs = subs.add_parser('refs');refs.add_argument('id')
    cat = subs.add_parser('catalog');cat.add_argument('--analysis', default='');cat.add_argument('--out', default=str(ROOT / 'tools/out/catalog.json'));cat.add_argument('--item',default='',help='只导出指定分析项，逗号分隔')
    for name in ('check', 'coverage', 'render', 'export', 'shoot', 'verify', 'publish'):
        sub = subs.add_parser(name);sub.add_argument('id')
        if name in ('render','export','shoot','verify'):
            sub.add_argument('--scope', choices=['group','person'], default='group');sub.add_argument('--member', default=None)
            sub.add_argument('--analysis', default='');sub.add_argument('--out', default='')
            sub.add_argument('--avatars', default='', help='可选本机头像 zip，仅按允许公开的账号匹配并内嵌')
        if name in ('shoot','verify'):
            sub.add_argument('--browser', default='', help='可选浏览器可执行文件路径');sub.add_argument('--pages', default='')
        if name in ('render','verify'):
            sub.add_argument('--all-modules', action='store_true')
        if name == 'verify':
            sub.add_argument('--editor', action='store_true', help='验证模板声明的文案控件是否实际渲染修改')
        if name == 'coverage':
            sub.add_argument('--require-all', action='store_true');sub.add_argument('--out', default='')
        if name == 'publish':
            sub.add_argument('--force', action='store_true')
    args=parser.parse_args(argv)
    if args.command == 'list':
        for base in (THEMES,WORKSHOP):
            if base.exists():
                for path in sorted(base.iterdir()):
                    if not path.name.startswith(('_','.')) and (path/'manifest.json').is_file():
                        print(('工作区' if base==WORKSHOP else '已发布')+' '+path.name)
        return 0
    if args.command == 'catalog':
        result=catalog(load_analysis(args.analysis))
        if args.item:
            wanted=set(args.item.split(','));result['items']=[i for i in result['items'] if i['id'] in wanted]
            if wanted-set(i['id'] for i in result['items']):raise ValueError('不存在的分析项')
            result['counts']={'items':len(result['items']),'outputs':sum(len(i['outputs']) for i in result['items'])}
        write_json(args.out,result);return 0
    name=require_id(args.id)
    if args.command == 'refs':
        target=WORKSHOP/'refs'/name;target.mkdir(parents=True,exist_ok=True)
        print(target)
        for path in sorted(target.iterdir()):print('  '+path.name)
        return 0
    if args.command == 'new':
        target=WORKSHOP/name
        if target.exists():raise ValueError('工作区已存在，不覆盖：'+str(target))
        source=folder_for(args.source) if args.source else SEED
        manifest=html.read_manifest(source)
        target.mkdir(parents=True)
        copy_payload(source,target,manifest)
        manifest.update(id=name,name=args.name or name,default=False)
        write_json(target/'manifest.json',manifest)
        (target/'.devlog').mkdir()
        (target/'.devlog/DECISIONS.md').write_text('# 设计决定\n\n记录目标、数据选择、默认版式与验证结果。\n',encoding='utf-8')
        print('下一步：python tools/theme.py check '+name)
        return 0
    folder=folder_for(name);manifest=html.read_manifest(folder)
    if args.command == 'check':
        errors=check_theme.check(folder)
        for error in errors:print(error)
        print(name+(': FAIL' if errors else ': OK'));return int(bool(errors))
    if args.command == 'coverage':
        result=coverage(manifest)
        if args.out:write_json(args.out,result)
        print(f"覆盖 {result['covered']} / {result['total']} 个输出")
        for ref in result['missing']:print('  缺少 '+ref)
        return int(args.require_all and bool(result['missing']))
    if args.command == 'publish':
        if folder.parent.resolve()!=WORKSHOP.resolve():raise ValueError('只能从工作区发布')
        errors=check_theme.check(folder)
        if errors:raise ValueError('\n'.join(errors))
        target=THEMES/name
        if target.exists() and not args.force:raise ValueError('正式主题已存在，覆盖需 --force')
        with tempfile.TemporaryDirectory(prefix='.theme-publish-',dir=THEMES) as tmp:
            prepared=Path(tmp)/name;prepared.mkdir();copy_payload(folder,prepared,manifest)
            errors=check_theme.check(prepared)
            if errors:raise ValueError('\n'.join(errors))
            # Validate all targets before replacing the explicitly named theme.
            if target.resolve().parent!=THEMES.resolve():raise ValueError('发布目标越界')
            if target.exists():shutil.rmtree(target)
            shutil.move(str(prepared),str(target))
        print('已发布 '+str(target));return 0
    snapshot=load_analysis(args.analysis)
    avatars=preview_avatars(snapshot,args.avatars)
    if args.command in ('render','export'):
        plan=coverage_plan(manifest,args.scope) if getattr(args,'all_modules',False) else None
        layout=expand(manifest,snapshot,plan,scope=args.scope,member=args.member)
        target=Path(args.out).resolve() if args.out else ROOT/'tools/out'/f'{name}.html'
        target.parent.mkdir(parents=True,exist_ok=True)
        document=render_analysis(snapshot,layout,root=folder.parent,avatars=avatars)
        if args.command=='export':
            target=target.with_suffix('.zip');payload,size=site_archive(document);target.write_bytes(payload);print(json.dumps(size,ensure_ascii=False))
        else:target.write_text(document,encoding='utf-8')
        print(f'{target} · {len(layout["scenes"])} 屏 · {len(layout["issues"])} 条诊断')
        return 0
    shots=Path(args.out).resolve() if args.command=='shoot' and args.out else folder/'.devlog/shots' if args.command=='shoot' else None
    pages=[int(v) for v in args.pages.split(',') if v.strip()] or None
    result=verify_browser(folder, snapshot, all_modules=getattr(args, 'all_modules', False),
                          executable=args.browser, shots=shots, pages=pages, avatars=avatars,
                          scope=args.scope, member=args.member, editor=getattr(args, 'editor', False))
    target=Path(args.out).resolve() if args.command=='verify' and args.out else ROOT/'tools/out'/f'{name}-verification.json'
    write_json(target,result)
    print(f"{len(result['checks'])} 组浏览器检查，{len(result['errors'])} 个错误")
    return int(bool(result['errors']))

if __name__=='__main__':
    try:raise SystemExit(main())
    except (ValueError,OSError,html.TemplateError) as error:raise SystemExit(str(error))
