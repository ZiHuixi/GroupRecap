"""Explicit maintainer command: refresh bounded QQ illustrations and Unicode groups.

No network calls run during report generation. Pin source checksums in provenance.
"""
import hashlib
import json
from pathlib import Path
import sys
import urllib.request
from io import BytesIO
from concurrent.futures import ThreadPoolExecutor

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def download(url):
    last = None
    for _ in range(3):
        try:
            with urllib.request.urlopen(url, timeout=30) as response:
                return response.read()
        except OSError as error:
            last = error
    raise last


def main():
    root = ROOT / 'templates/standard'
    assets = root / 'assets/faces'
    assets.mkdir(parents=True, exist_ok=True)
    base = 'https://koishi.js.org/QFace/'
    raw = download(base + 'assets/qq_emoji/_index.v2.json')
    index = json.loads(raw)
    entries = [(key, row['describe'].lstrip('/'), picture['path'])
               for key, row in index['emojis'].items() if key.isdigit()
               and row.get('describe')
               and (picture := next((a for a in row['assets'] if a['type'] == 'png'), None))]

    def fetch(entry):
        key, name, path = entry
        target = assets / (key + '.png')
        body = target.read_bytes() if target.exists() else download(base + path)
        if not body.startswith(b'\x89PNG') or len(body) > 2_000_000:
            raise ValueError('Unexpected face asset ' + key)
        from PIL import Image
        with Image.open(BytesIO(body)) as image:
            image = image.convert('RGBA')
            image.thumbnail((128, 128), Image.Resampling.LANCZOS)
            image.save(target, format='PNG', optimize=True)
        return name, 'assets/faces/' + key + '.png'

    with ThreadPoolExecutor(max_workers=4) as pool:
        mapping = dict(pool.map(fetch, entries))
    (root / 'faces.js').write_text(
        '/* QFace QQ illustrations; assets/faces/NOTICE.md */\nwindow.STANDARD_FACE_ASSETS=' +
        json.dumps(mapping, ensure_ascii=False, separators=(',', ':')) + ';\n', encoding='utf8')
    (assets / 'NOTICE.md').write_text(
        'QQ 系统表情图像来自 https://github.com/koishijs/QFace 。原图属于腾讯 QQ，'
        'QFace 仓库代码采用 MIT。捆绑经典 PNG 用于识别同名 QQ 表情，'
        '不从自定义图片 MD5 猜图。\n索引 SHA256: ' + hashlib.sha256(raw).hexdigest() + '\n', encoding='utf8')
    (assets / 'QFace-LICENSE.txt').write_bytes(download('https://raw.githubusercontent.com/koishijs/QFace/master/LICENSE'))
    face_script = root / 'faces.js'
    license_text = (assets / 'QFace-LICENSE.txt').read_text(encoding='utf8').replace('*/', '* /')
    face_script.write_text('/* QFace source license; QQ artwork belongs to Tencent.\n' + license_text + '\n*/\n' + face_script.read_text(encoding='utf8'), encoding='utf8')
    path = root / 'manifest.json'
    manifest = json.loads(path.read_text(encoding='utf8'))
    if 'faces.js' not in manifest['entry']['scripts']:
        manifest['entry']['scripts'].insert(1, 'faces.js')
    manifest['assets'] = [a for a in manifest.get('assets', []) if not a['path'].startswith('assets/faces/')] + [dict(path=asset) for asset in mapping.values()]
    path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n', encoding='utf8')
    print('faces', len(mapping), 'bytes', sum(p.stat().st_size for p in assets.glob('*.png')), flush=True)

    raw = download('https://unicode.org/Public/emoji/16.0/emoji-test.txt')
    from app.measure.toolkit.emoji import norm
    names = dict(zip(('Smileys & Emotion', 'People & Body', 'Component', 'Animals & Nature',
                      'Food & Drink', 'Travel & Places', 'Activities', 'Objects', 'Symbols', 'Flags'),
                     ('面部与情感符号', '人物与身体', '组合部件', '动物与自然', '食物与饮品',
                      '旅行与地点', '活动', '物品', '符号', '旗帜')))
    mapping, group = {}, '其他'
    for line in raw.decode('utf8').splitlines():
        if line.startswith('# group: '):
            group = names[line[9:]]
        elif ';' in line and not line.startswith('#'):
            glyph = ''.join(chr(int(code, 16)) for code in line.split(';')[0].split())
            mapping[norm(glyph)] = group
    path = ROOT / 'app/measure/toolkit/emoji_groups.py'
    path.write_text('"""Unicode Emoji 16.0 illustrative groups; not human emotions.\n'
                    'Source: https://unicode.org/Public/emoji/16.0/emoji-test.txt\n'
                    'License: UNICODE-LICENSE.txt\nSHA256: ' + hashlib.sha256(raw).hexdigest() + '\n"""\n'
                    'GROUPS = ' + repr(mapping) + '\n', encoding='utf8')
    path.with_name('UNICODE-LICENSE.txt').write_bytes(download('https://www.unicode.org/license.txt'))
    print('unicodeGroups', len(mapping), flush=True)


if __name__ == '__main__':
    main()
