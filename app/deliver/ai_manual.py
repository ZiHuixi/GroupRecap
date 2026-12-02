"""Portable prompts and bounded answer parsing; never invokes a model."""
from copy import deepcopy
import io
import json
import re
import zipfile

from .assets import image_color_mode
from .ai import request_messages
from ..infra import asset_store


def prompt(package, index):
    tasks = deepcopy(package['batches'][index])
    by_key = {r['key']: r for r in package['resources']}
    for task in tasks:
        files = [{'file': by_key[k]['attachment'], **task.get('_imageUsage', {}).get(k, {})}
                 for k in task.get('_imageKeys', []) if k in by_key]
        if files:
            task['contentEvidence'] = [*task.get('contentEvidence', []), {'attachedImages': files,
                'boundary': 'file 是附件路径，position 是本槽位原图表序号，count 是该图次数。缺图保留序号缺口，不可根据文件排列猜最常用。请实际打开或查看上传图片后再使用画面；文件名不证明画面，画面不证明发送意图。'}]
    messages = request_messages(tasks)
    return (f"# GroupRecap 手动文案任务 · 第 {index+1}/{len(package['batches'])} 批\n\n"
            "请完成下面的文案任务。若你是可读取文件的 Agent，可直接读取本文件及引用的 images 附件，"
            "把结果写到 manifest.json 对应的 results 文件；若使用网页 AI，粘贴本提示词，必要时随同上传引用图片。"
            "没有看到实际附件就只用统计、文本素材或已有画面描述。\n\n"
            "## 写作要求\n"+messages[0]['content']+"\n\n## 本批事实与槽位\n"+messages[1]['content']+
            '\n\n## 交付格式\n只返回一个 JSON 对象，不加解释。原样保留 packageId 与每个槽位 id，不返回成员姓名或账号；'
            'text 是你写的短评。每个 id 恰好一次。返回格式：\n'+
            json.dumps({'packageId': package['id'], 'items': [{'id': '本批原始槽位id', 'text': '评价文案'}]}, ensure_ascii=False)+
            '\n本任务只生成待检查草稿，不能修改项目代码或其它文件。\n')


def package_view(package, index=0):
    count = len(package['batches'])
    if type(index) is not int or index < 0 or (count and index >= count):
        raise ValueError('提示词批次超出范围')
    return {'id': package['id'], 'batchCount': count, 'batchIndex': index,
            'slots': sum(len(b) for b in package['batches']), 'imageCount': len({r['attachment'] for r in package['resources']}),
            'prompt': prompt(package, index) if count else '', 'createdAt': package['createdAt'],
            'mode': package['mode'], 'scope': package['scope'], 'member': package['member']}


def archive(package, paths):
    from PIL import Image, ImageOps
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as output:
        manifest = {'format': 'groupreport.manual.v1', 'packageId': package['id'], 'createdAt': package['createdAt'],
                    'batches': [{'index': i+1, 'prompt': f'prompts/{i+1:04}.md', 'result': f'results/{i+1:04}.json', 'slots': len(batch)}
                                for i, batch in enumerate(package['batches'])]}
        output.writestr('manifest.json', json.dumps(manifest, ensure_ascii=False, indent=2))
        output.writestr('README.md', '# GroupRecap 手动生成包\n\n打开 manifest.json，按批次读取 prompts。图片相对压缩包根目录定位。\n'
                        '每批独立生成，按提示词原样保留 packageId 和 id，把结果写到对应 results 文件；不要把一批的成员事实挪到另一批。\n'
                        '网页 AI 用户可逐批粘贴提示词，另上传该批引用的 images 文件。复制文字本身不会附带图片。\n'
                        '回到同一份 Recap 的 AI 文案工作台，粘贴 JSON 或多选导入结果文件，再检查并采用。\n'
                        '本包没有密钥、API 地址或直接的成员身份映射；内容节选和图片仍可能包含可识别信息。\n'
                        '导入仅按原始槽位 id 归属，并检查当前数据指纹，过期、未知、重复与不合格项不会覆盖原有草稿。\n')
        for i in range(len(package['batches'])):
            output.writestr(f'prompts/{i+1:04}.md', prompt(package, i))
        written = set()
        for resource in package['resources']:
            if resource['attachment'] in written:
                continue
            data = asset_store.read(paths.assets, resource['inputId'], resource['resourceId'])
            with Image.open(io.BytesIO(data)) as source:
                image = image_color_mode(ImageOps.exif_transpose(source))
                image.thumbnail((256, 256))
                target = io.BytesIO();image.save(target, 'WEBP', quality=80)
            output.writestr(resource['attachment'], target.getvalue())
            written.add(resource['attachment'])
    return buffer.getvalue()


def answers(contents, package_id):
    """Accept JSON, fenced web answers and multiple selected result files."""
    if not isinstance(contents, list) or not contents or len(contents) > 1000 or any(not isinstance(c, str) for c in contents):
        raise ValueError('请粘贴 JSON 结果，或选择 JSON／TXT／Markdown 文件')
    if sum(len(c) for c in contents) > 20_000_000:
        raise ValueError('本次结果超过 2000 万字符，请分批导入')
    rows = []
    for text in contents:
        text = text.strip().lstrip('\ufeff').strip()
        try:
            values = [json.loads(text)]
        except ValueError:
            blocks = re.findall(r'```(?:json)?\s*\n?([\s\S]*?)\n?```', text, flags=re.I)
            values = []
            for block in blocks:
                try:
                    value = json.loads(block.strip())
                except ValueError:
                    continue
                if isinstance(value, list) or isinstance(value, dict) and 'items' in value:
                    values.append(value)
            if not values:
                raise ValueError('未找到有效的 JSON 结果。请复制完整的 {"packageId":…, "items":[…]} 或 JSON 代码块') from None
        for value in values:
            if isinstance(value, dict) and value.get('packageId', package_id) != package_id:
                raise ValueError('结果来自另一个提示词包，请先切换到对应包，不能按顺序猜测归属')
            items = value.get('items') if isinstance(value, dict) else value
            if not isinstance(items, list):
                raise ValueError('结果需要包含 items 数组，每条有原始 id 和 text')
            rows.extend(items)
    if not rows or len(rows) > 100_000:
        raise ValueError('结果 items 为空或超过 10 万条，请分批导入')
    return rows
