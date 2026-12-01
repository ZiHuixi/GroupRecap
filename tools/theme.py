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
from app.deliver.site import build_site, site_archive
from tools.theme_catalog import catalog
from tools.theme_paged import check_paged_layout, paged_viewports
from tools.theme_reader import (
    MISSING_POSTER_SCOPES, MISSING_READER, READER_VIEWPORTS, check_reader_layout, show_paged_scene, verify_reader,
)
from tools import check_theme

THEMES = ROOT / 'templates'
WORKSHOP = THEMES / '_workshop'
TOOLKIT = THEMES / '_toolkit'
DATASET = TOOLKIT / 'dataset/analysis.json'
DATASET_AVATARS = DATASET.with_name('avatars.zip')
SEED = TOOLKIT / 'starter'


def require_id(value):
    if not isinstance(value, str) or not html.TEMPLATE_ID_RE.fullmatch(value):
        raise ValueError('主题 id 只能包含小写字母、数字、连字符和下划线，长度 1–32')
    return value


def folder_for(value, *, draft=False):
    name = require_id(value)
    root = WORKSHOP if draft else THEMES
    folder = root / name
    if not (folder / 'manifest.json').is_file() or folder.resolve().parent != root.resolve():
        raise ValueError(f'找不到{"工作区草稿" if draft else "已发布主题"}：{name}')
    return folder


def load_analysis(raw=''):
    path = Path(raw).resolve() if raw else DATASET
    snapshot = json.loads(path.read_text(encoding='utf-8-sig'))
    validate_analysis(snapshot)
    return snapshot


def preview_avatars(snapshot, path='', *, bundled=False):
    allowed = snapshot.get('addressing') == 'uin' and 'avatar' not in snapshot.get('privacy', {}).get('hide', [])
    if not path and bundled and allowed and DATASET_AVATARS.is_file():
        path = DATASET_AVATARS
    if not path:
        return {}
    if not allowed:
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


def browser_open(playwright, executable='', *, engine='chromium'):
    try:
        if engine == 'webkit':
            return playwright.webkit.launch(executable_path=executable or None, headless=True)
        if executable:
            return playwright.chromium.launch(executable_path=executable, headless=True)
        try:
            return playwright.chromium.launch(headless=True)
        except Exception:
            return playwright.chromium.launch(channel='chrome', headless=True)
    except Exception as error:
        raise ValueError(f'无法启动浏览器；请安装 Playwright {engine} 或用 --browser 指定浏览器。\n{error}') from error


# Match each instance at its Scene/slot address, rather than counting a hidden
# or duplicated node elsewhere in the deck as rendered.
BROWSER_INSTANCE_VISIBILITY = r'''
    function candidates(probe) {
        const scene = document.querySelector(`[data-scene="${CSS.escape(probe.scene)}"]`);
        const owner = probe.slot === null ? scene : scene?.querySelector(`[data-slot="${probe.slot}"]`);
        return owner ? Array.from(owner.querySelectorAll(`[data-mod="${CSS.escape(probe.module)}"]`)) : [];
    }
    function visible(element) {
        return element.checkVisibility({opacityProperty: true, visibilityProperty: true})
            && Array.from(element.getClientRects()).some(rect => rect.width > 0 && rect.height > 0);
    }
    function visibleText(element, marker) {
        const walker = document.createTreeWalker(element, NodeFilter.SHOW_TEXT);
        while (walker.nextNode()) {
            const node = walker.currentNode;
            if (!node.data.includes(marker) || !visible(node.parentElement)) continue;
            const style = getComputedStyle(node.parentElement);
            if (parseFloat(style.fontSize) === 0 || style.color === 'rgba(0, 0, 0, 0)') continue;
            const range = document.createRange();
            range.selectNodeContents(node);
            if (Array.from(range.getClientRects()).some(rect => rect.width > 0 && rect.height > 0)) return true;
        }
        return false;
    }
'''


def layout_instances(layout):
    for scene in layout['scenes']:
        for slot, instance in enumerate(scene['modules']):
            if instance['module']:
                yield {'scene': scene['id'], 'slot': slot if scene.get('background') else None,
                       'module': instance['module']}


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
    missing = page.evaluate('probes => {' + BROWSER_INSTANCE_VISIBILITY + '''
        return probes.filter(probe => !candidates(probe).some(
            module => visible(module) && visibleText(module, probe.marker)));
    }''', probes)
    return [f'{row["scene"]} · {row["module"]}.{row["key"]} 没有显示修改后的文案'
            for row in missing]


def verify_browser(folder, snapshot, *, all_modules=False, executable='', engine='chromium', shots=None, pages=None,
                   avatars=None, scope="group", member=None, editor=False, reader_ui=False, failure_shots=None):
    try:
        from playwright.sync_api import TimeoutError as BrowserTimeout, sync_playwright
    except ImportError as error:
        raise ValueError('浏览器验收需要 Playwright；请运行 python -m pip install playwright。') from error
    manifest = html.read_manifest(folder)
    if reader_ui and 'posterScopes' not in manifest:
        raise ValueError(MISSING_POSTER_SCOPES)
    entry, _, _ = html.resolve_entry(folder, manifest)
    entry_text = entry.read_text(encoding='utf-8')
    shared_reader = bool(html.READER_ROOT.search(entry_text))
    paged_sizes = paged_viewports(entry_text) if shots is None else ()
    if reader_ui and not shared_reader:
        raise ValueError(MISSING_READER)
    plans = [None]
    keys = []
    if all_modules:
        keys = [key for key, spec in manifest['modules'].items() if spec.get('scope', 'group') == scope]
        # Every declared module, including compact variants, uses the real composer.
        plans += [{'theme': manifest['id'], 'mode': 'custom',
                   'items': [module_node(manifest, key, i) for i, key in enumerate(keys[start:start+50])]}
                  for start in range(0, len(keys), 50)]
    if scope == 'person':
        plans = [{'theme': manifest['id'], 'personal': plan} if plan else None for plan in plans]
    report = {'theme': manifest['id'], 'scope': scope, 'engine': engine, 'checks': [], 'errors': []}
    rendered, skipped = set(), {}
    with tempfile.TemporaryDirectory(prefix='theme-verify-') as tmp, sync_playwright() as pw:
        browser = browser_open(pw, executable, engine=engine)
        try:
            for batch, plan in enumerate(plans):
                previous_errors = len(report['errors'])
                layout = expand(manifest, snapshot, plan, scope=scope, member=member)
                instances = list(layout_instances(layout))
                if not batch and not instances:
                    report['errors'].append('默认版式没有可显示的模块，请检查编排或使用覆盖所需数据的 Analysis')
                for issue in layout['issues']:
                    if issue['code'] != 'no_display_data':
                        report['errors'].append(f'{issue["where"]} · {issue["message"]}')
                if batch:
                    batch_keys = keys[(batch - 1) * 50:batch * 50]
                    reasons = {issue['where'].split('.')[0]: issue['message'] for issue in layout['issues']}
                    assembled = {instance['module'] for scene in layout['scenes'] for instance in scene['modules'] if instance['module']}
                    for i, key in enumerate(batch_keys):
                        if key not in assembled:
                            reason = reasons.get(f'module-{i}')
                            if reason is None and member is not None and manifest['modules'][key].get('personalWhen'):
                                reason = '该成员未达到模块显示条件'
                            if reason is None:
                                report['errors'].append(f'{key} 未编排且缺少原因')
                                reason = '未编排且缺少原因'
                            skipped[key] = reason
                document = render_analysis(snapshot, layout, root=folder.parent, avatars=avatars)
                target = Path(tmp) / ('batch-' + str(batch) + '.html')
                if reader_ui and not batch:
                    files, _ = build_site(document)
                    target = Path(tmp) / 'site' / 'index.html'
                    for name, content in files.items():
                        file = target.parent / name
                        file.parent.mkdir(parents=True, exist_ok=True)
                        file.write_bytes(content)
                else:
                    target.write_text(document, encoding='utf-8')
                viewports = [(390, 844), (1440, 1000)]
                if not batch and shots is None:
                    viewports = READER_VIEWPORTS if shared_reader else [
                        (360, 780), (390, 844), (393, 852), (430, 932), (1440, 1000)]
                if paged_sizes:
                    viewports = list(dict.fromkeys((*paged_sizes, *viewports))) if not batch else list(paged_sizes)
                width_reference = {}
                for width, height in viewports:
                    paged_check = (width, height) in paged_sizes
                    mobile = width <= 768
                    page = browser.new_page(viewport={'width': width, 'height': height}, reduced_motion='reduce',
                                            is_mobile=mobile, has_touch=mobile)
                    errors = []
                    page.on('pageerror', lambda error: errors.append(str(error)))
                    page.goto(target.as_uri())
                    if layout['scenes']:
                        try:
                            page.wait_for_selector('[data-scene]', state='attached', timeout=12000)
                        except BrowserTimeout:
                            errors.append('浏览器未生成报告页面')
                    page.wait_for_timeout(100)
                    count = page.locator('[data-scene]').count()
                    if count != len(layout['scenes']):
                        errors.append('DOM 屏数与 Scene 不一致')
                    overflow = page.evaluate('''() => Array.from(document.querySelectorAll('[data-scene]')).filter(p=>p.scrollWidth>p.clientWidth+2 || p.scrollHeight>p.clientHeight+2).map(p=>p.dataset.scene)''')
                    if overflow and not paged_check:
                        errors.append('页面越界：' + ','.join(overflow))
                    if shared_reader and count:
                        errors.extend(check_reader_layout(page, width, height, check_credit=not batch))
                    if batch and not paged_check:
                        for scene_node in page.locator('[data-scene]').all():
                            show_paged_scene(scene_node)
                            scene_node.scroll_into_view_if_needed()
                            page.wait_for_timeout(20)
                        page.wait_for_timeout(80)
                    if count:
                        missing = page.evaluate('instances => {' + BROWSER_INSTANCE_VISIBILITY + '''
                            return instances.filter(instance => !candidates(instance).some(visible));
                        }''', instances)
                        errors.extend(f'{row["scene"]} · {row["module"]} 已编排但不可见或未渲染' for row in missing)
                        if batch and width == 390:
                            rendered.update(assembled - {row['module'] for row in missing})
                    covered = page.evaluate('''() => {const p=document.querySelector('[data-scene]');if(!p)return false;const r=p.getBoundingClientRect();const cx=Math.max(1,Math.min(innerWidth-1,r.x+r.width/2));const cy=Math.max(1,Math.min(innerHeight-1,r.y+r.height/2));const hit=document.elementFromPoint(cx,cy);return !!hit && !!hit.closest('.stage-overlay');}''')
                    if covered:
                        errors.append('舞台覆盖层遮挡了报告')
                    bad = page.locator('.stage-fail').count()
                    if bad:
                        errors.append('主题启动失败')
                    check = {'batch': batch, 'width': width, 'height': height, 'scenes': count,
                             'issues': layout['issues']}
                    if paged_check and count:
                        screenshots = failure_shots / f'batch-{batch}' if failure_shots else None
                        same_width = [h for w, h in paged_sizes if w == width]
                        taller = max(same_width) if len(same_width) > 1 and height == min(same_width) else None
                        paging = check_paged_layout(page, width, height, instances, width_reference,
                                                    screenshots=screenshots, taller=taller)
                        check['paging'] = paging
                        errors.extend(f'{width}x{issue.get("height", height)} · {issue["scene"] or "deck"} · {issue["state"]} · '
                                      f'{issue["element"]} · {issue["message"]}' for issue in paging['issues'])
                    reader_ui_size = ((width, height) in ((390, 844), (1440, 900)) if paged_sizes
                                      else width in (390, 1440))
                    if reader_ui and batch == 0 and reader_ui_size and not errors:
                        check['readerUI'], reader_errors = verify_reader(page, manifest, snapshot, scope)
                        errors.extend(reader_errors)
                    report['checks'].append(check)
                    report['errors'].extend(errors)
                    if batch == 0 and shots:
                        shots.mkdir(parents=True, exist_ok=True)
                        selected = pages or list(range(1, min(count, 5)+1))
                        for number in selected:
                            if not 1 <= number <= count:
                                raise ValueError('截图屏号超出范围：' + str(number))
                            node = page.locator('[data-scene]').nth(number-1)
                            show_paged_scene(node)
                            node.scroll_into_view_if_needed()
                            page.wait_for_timeout(120)
                            node.screenshot(path=str(shots / f'{width}-{number:03d}.png'))
                    page.close()
                if editor and len(report['errors']) == previous_errors:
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
    if all_modules:
        report['modules'] = {'declared': len(keys), 'rendered': len(rendered), 'skipped': skipped}
    return report


def verify_for_publish(folder, snapshot, executable):
    manifest = html.read_manifest(folder)
    if 'posterScopes' not in manifest:
        raise ValueError(MISSING_POSTER_SCOPES)
    scopes = [scope for scope, field in (('group', 'defaultPlan'), ('person', 'personalPlan'))
              if manifest.get(field)]
    if not scopes:
        raise ValueError('发布前至少需要一份非空的群聊或个人默认版式')
    for scope in scopes:
        report = verify_browser(folder, snapshot, all_modules=True, editor=True, reader_ui=True,
                                executable=executable, scope=scope,
                                failure_shots=ROOT / 'tools/out' / f'{manifest["id"]}-publish-failures' / scope)
        if report['errors']:
            first = '\n'.join(dict.fromkeys(report['errors'][:12]))
            screenshot = next((check.get('paging', {}).get('screenshot') for check in report['checks']
                               if check.get('paging', {}).get('screenshot')), None)
            if screenshot:
                first += f'\n失败截图 {screenshot}'
            raise ValueError(f'发布前浏览器验收失败（{scope}，{len(report["errors"])} 条）：\n{first}')
        modules = report['modules']
        print(f'发布验收 {scope}：{len(report["checks"])} 组检查；'
              f'{modules["rendered"]}/{modules["declared"]} 个模块可见，跳过 {len(modules["skipped"])} 个')


def main(argv=None):
    parser = argparse.ArgumentParser(description='主题创作：目录、脚手架、覆盖、预览、浏览器验证、发布')
    subs = parser.add_subparsers(dest='command', required=True)
    subs.add_parser('list')
    new = subs.add_parser('new');new.add_argument('id');new.add_argument('--name', default='');new.add_argument('--from', dest='source', default='')
    refs = subs.add_parser('refs');refs.add_argument('id')
    cat = subs.add_parser('catalog');cat.add_argument('--analysis', default='');cat.add_argument('--out', default=str(ROOT / 'tools/out/catalog.json'));cat.add_argument('--item',default='',help='只导出指定分析项，逗号分隔')
    for name in ('check', 'coverage', 'render', 'export', 'shoot', 'verify', 'publish'):
        sub = subs.add_parser(name);sub.add_argument('id')
        if name != 'publish':
            sub.add_argument('--draft', action='store_true', help='使用工作区草稿')
        if name in ('render','export','shoot','verify'):
            sub.add_argument('--scope', choices=['group','person'], default='group');sub.add_argument('--member', default=None)
            sub.add_argument('--analysis', default='');sub.add_argument('--out', default='')
            sub.add_argument('--avatars', default='', help='自带样例自动加载合成头像，也可指定其他本机头像 zip')
        if name in ('shoot','verify'):
            sub.add_argument('--browser', default='', help='可选浏览器可执行文件路径');sub.add_argument('--pages', default='')
            sub.add_argument('--engine', choices=['chromium', 'webkit'], default='chromium')
        if name in ('render','verify'):
            sub.add_argument('--all-modules', action='store_true')
        if name == 'verify':
            sub.add_argument('--editor', action='store_true', help='验证模板声明的文案控件是否实际渲染修改')
        if name == 'coverage':
            sub.add_argument('--require-all', action='store_true');sub.add_argument('--out', default='')
        if name == 'publish':
            sub.add_argument('--force', action='store_true')
            sub.add_argument('--browser', default='', help='浏览器可执行文件路径')
            sub.add_argument('--analysis', default='', help='发布验收使用的当前 Analysis；默认使用合成数据')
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
        shutil.copyfile(TOOLKIT / 'DESIGN-RECORD.md', target / '.devlog/DECISIONS.md')
        print('下一步：python tools/theme.py check '+name+' --draft')
        return 0
    folder=folder_for(name, draft=args.command == 'publish' or args.draft);manifest=html.read_manifest(folder)
    if args.command == 'check':
        errors=check_theme.check(folder)
        if args.draft:
            if not errors:
                entry, _, _ = html.resolve_entry(folder, manifest)
                if not html.READER_ROOT.search(entry.read_text(encoding='utf-8')):
                    errors.append(MISSING_READER)
            if 'posterScopes' not in manifest:
                errors.append(MISSING_POSTER_SCOPES)
        for error in errors:print(error)
        print(name+(': FAIL' if errors else ': OK'));return int(bool(errors))
    if args.command == 'coverage':
        result=coverage(manifest)
        if args.out:write_json(args.out,result)
        print(f"覆盖 {result['covered']} / {result['total']} 个输出")
        for ref in result['missing']:print('  缺少 '+ref)
        return int(args.require_all and bool(result['missing']))
    if args.command == 'publish':
        if 'posterScopes' not in manifest:
            raise ValueError(MISSING_POSTER_SCOPES)
        errors=check_theme.check(folder)
        if errors:raise ValueError('\n'.join(errors))
        target=THEMES/name
        if target.is_symlink() or target.resolve().parent != THEMES.resolve():
            raise ValueError('发布目标越界')
        if target.exists() and not args.force:raise ValueError('正式主题已存在，覆盖需 --force')
        with tempfile.TemporaryDirectory(prefix='.theme-publish-',dir=THEMES) as tmp:
            prepared=Path(tmp)/name;prepared.mkdir();copy_payload(folder,prepared,manifest)
            errors=check_theme.check(prepared)
            if errors:raise ValueError('\n'.join(errors))
            verify_for_publish(prepared, load_analysis(args.analysis), args.browser)
            backup = THEMES / (Path(tmp).name + '-previous')
            if target.exists():
                if not args.force:
                    raise ValueError('正式主题已存在，覆盖需 --force')
                target.rename(backup)
            try:
                prepared.rename(target)
            except OSError:
                if backup.exists():
                    try:
                        backup.rename(target)
                    except OSError as error:
                        raise ValueError(f'恢复原主题失败，原主题保存在 {backup}') from error
                raise
            if backup.exists():
                backup.rename(Path(tmp) / '.previous')
        print('已发布 '+str(target));return 0
    snapshot=load_analysis(args.analysis)
    avatars = preview_avatars(snapshot, args.avatars, bundled=not args.analysis)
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
                          executable=args.browser, engine=args.engine, shots=shots, pages=pages, avatars=avatars,
                          scope=args.scope, member=args.member, editor=getattr(args, 'editor', False),
                          reader_ui=args.command == 'verify' and (args.draft or 'posterScopes' in manifest),
                          failure_shots=(ROOT / 'tools/out' / f'{name}-{args.scope}-{args.engine}-verify-failures')
                          if args.command == 'verify' else None)
    target=Path(args.out).resolve() if args.command=='verify' and args.out else ROOT/'tools/out'/f'{name}-verification.json'
    write_json(target,result)
    print(f"{len(result['checks'])} 组浏览器检查，{len(result['errors'])} 个错误")
    if 'modules' in result:
        modules = result['modules']
        print(f"渲染 {modules['rendered']} / {modules['declared']} 个模块，跳过 {len(modules['skipped'])} 个")
        for key, reason in modules['skipped'].items():
            print(f'  {key}：{reason}')
    return int(bool(result['errors']))

if __name__=='__main__':
    try:raise SystemExit(main())
    except (ValueError,OSError,html.TemplateError) as error:raise SystemExit(str(error))
