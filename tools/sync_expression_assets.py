"""Explicit maintainer command: refresh bounded QQ illustrations and Unicode groups.

No network calls run during report generation. Pin source checksums in provenance.
"""
import hashlib
import json
import re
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


QFACE_REVISION = 'f040ba23d94dd43f203ec2da75d6ee78a18b1dc4'
QFACE_SOURCE = 'https://raw.githubusercontent.com/koishijs/QFace/' + QFACE_REVISION + '/'
WECHAT_FACE_REVISION = 'a98f50e5cbc5e3a7ff17a5466150824d93e16051'
WECHAT_FACE_SOURCE = 'https://raw.githubusercontent.com/LinYanZhi/wechat-emoji/' + WECHAT_FACE_REVISION + '/'


def sync_faces():
    from PIL import Image, ImageSequence

    assets = ROOT / 'templates/_shared/assets/qq-faces'
    assets.mkdir(parents=True, exist_ok=True)
    raw = download(QFACE_SOURCE + 'public/assets/qq_emoji/_index.v2.json')
    index = json.loads(raw)
    entries = [(key, row) for key, row in index['emojis'].items()
               if key.isascii() and key.isdigit() and row.get('describe')]

    def fetch(entry):
        key, row = entry
        result = {'label': row['describe'].lstrip('/')}
        for kind, source_type in (('still', 'png'), ('motion', 'apng')):
            source = next((a['path'] for a in row['assets'] if a['type'] == source_type), None)
            if not source:
                continue
            filename = key + ('-motion.webp' if kind == 'motion' else '.webp')
            target = assets / filename
            if '--refresh' in sys.argv or not target.is_file():
                body = download(QFACE_SOURCE + 'public/' + source)
                if not body.startswith(b'\x89PNG') or len(body) > 3_000_000:
                    raise ValueError('Unexpected face asset ' + key)
                with Image.open(BytesIO(body)) as image:
                    frames, durations = [], []
                    for frame in ImageSequence.Iterator(image):
                        if image.info.get('default_image') and image.tell() == 0:
                            continue
                        duration = max(1, round(frame.info.get('duration', 100)))
                        if kind == 'motion' and durations and durations[-1] < 50:
                            durations[-1] += duration
                            continue
                        durations.append(duration)
                        frame = frame.convert('RGBA')
                        edge = 64 if kind == 'motion' else 96
                        frame.thumbnail((edge, edge), Image.Resampling.LANCZOS)
                        frames.append(frame)
                    if kind == 'motion' and len(frames) < 2:
                        continue
                    buf = BytesIO()
                    frames[0].save(buf, format='WEBP', save_all=len(frames)>1,
                                   append_images=frames[1:], duration=durations,
                                   loop=image.info.get('loop', 0), quality=64 if kind == 'motion' else 80, method=4)
                    if kind == 'motion':
                        with Image.open(buf) as compressed:
                            if compressed.n_frames < 2:
                                continue
                    target.write_bytes(buf.getvalue())
            result[kind] = filename
        return key, result

    with ThreadPoolExecutor(max_workers=12) as pool:
        catalog = dict(pool.map(fetch, entries))
    (assets / 'index.json').write_text(json.dumps(catalog, ensure_ascii=False, indent=2) + '\n', encoding='utf8')
    tracked = {filename for row in catalog.values() for kind, filename in row.items() if kind != 'label'}
    for path in assets.glob('*.webp'):
        if re.fullmatch(r'[0-9]+(?:-motion)?\.webp', path.name) and path.name not in tracked:
            path.unlink()
    (assets / 'LICENSE.txt').write_bytes(download(QFACE_SOURCE + 'LICENSE'))
    (assets / 'NOTICE.md').write_text(
        'QFace QQ system emoji. QQ artwork belongs to Tencent.\n\n'
        'Source: https://github.com/koishijs/QFace/tree/' + QFACE_REVISION + '\n'
        'Index SHA-256: ' + hashlib.sha256(raw).hexdigest() + '\n', encoding='utf8')
    print('faces', len(catalog), 'bytes', sum(p.stat().st_size for p in assets.glob('*.webp')), flush=True)


def sync_wechat_faces():
    from urllib.parse import quote
    from PIL import Image

    assets = ROOT / 'templates/_shared/assets/wechat-faces'
    assets.mkdir(parents=True, exist_ok=True)
    raw = download(WECHAT_FACE_SOURCE + 'manifest.json')
    entries = json.loads(raw)

    def fetch(row):
        key = str(row['order'])
        label = str(row['name']).lstrip('/').strip('[]')
        filename = key + '.webp'
        target = assets / filename
        if '--refresh' in sys.argv or not target.is_file():
            source_file = quote(str(row['file']))
            body = download(WECHAT_FACE_SOURCE + 'assets/' + source_file)
            if not body.startswith(b'\x89PNG') or len(body) > 3_000_000:
                raise ValueError('Unexpected WeChat face asset ' + key)
            with Image.open(BytesIO(body)) as image:
                frame = image.convert('RGBA')
                frame.thumbnail((96, 96), Image.Resampling.LANCZOS)
                buf = BytesIO()
                frame.save(buf, format='WEBP', quality=82, method=4)
                target.write_bytes(buf.getvalue())
        return key, {'label': label, 'still': filename}

    with ThreadPoolExecutor(max_workers=12) as pool:
        catalog = dict(pool.map(fetch, entries))
    (assets / 'index.json').write_text(json.dumps(catalog, ensure_ascii=False, indent=2) + '\n', encoding='utf8')
    tracked = {filename for row in catalog.values() for kind, filename in row.items() if kind != 'label'}
    for path in assets.glob('*.webp'):
        if re.fullmatch(r'[0-9]+\.webp', path.name) and path.name not in tracked:
            path.unlink()
    (assets / 'NOTICE.md').write_text(
        'WeChat system emoji. WeChat artwork belongs to Tencent.\n\n'
        'Source: https://github.com/LinYanZhi/wechat-emoji/tree/' + WECHAT_FACE_REVISION + '\n'
        'Manifest SHA-256: ' + hashlib.sha256(raw).hexdigest() + '\n',
        encoding='utf8',
    )
    print('wechatFaces', len(catalog), 'bytes', sum(p.stat().st_size for p in assets.glob('*.webp')), flush=True)


def main():
    if '--wechat-only' in sys.argv:
        sync_wechat_faces()
        return
    sync_faces()
    sync_wechat_faces()
    if '--faces-only' in sys.argv:
        return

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
