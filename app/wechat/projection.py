"""Project retained WeChat rows into the shared analysis model."""
from __future__ import annotations

import base64
from collections import Counter
import re
from xml.etree import ElementTree

import zstandard

from ..ingest.models import (
    Interact,
    Mention,
    MessageKind,
    NormalizedMessage,
    ReplyRef,
    Resource,
    SenderRef,
    hour_from_ms,
)
from .faces import extract_faces
from .source import stable_member

MEDIA = {3: 'image', 34: 'audio', 43: 'video', 47: 'sticker', 62: 'video'}
MEDIA_TAG = {'image': 'img', 'audio': 'voicemsg', 'video': 'videomsg', 'sticker': 'emoji'}
MEDIA_KIND = {kind.value: kind for kind in MessageKind}
MAX_DECODE_BYTES = 16 * 1024 * 1024
ZSTD = b'\x28\xb5\x2f\xfd'
DOCTYPE = re.compile(r'<!\s*(?:DOCTYPE|ENTITY)', re.I)
MEMBER = re.compile(r'[^\s,<>&@:]{1,256}\Z')
URL_RE = re.compile(r'https?://|www\.', re.I)
JOIN_HINT = re.compile(r'邀请|加入群聊|扫码加入|加入了群聊')


def server_key(value):
    try:
        ident = int(value) if type(value) in (str, int) else 0
    except ValueError:
        return ''
    return f's:{ident}' if 0 < ident < 2**64 else ''


def integer(value):
    if isinstance(value, str) and value.isascii() and value.isdecimal() and len(value) <= 19:
        value = int(value)
    return value if type(value) is int and 0 <= value < 2**63 else 0


def _text(value):
    if value is None:
        return ''
    if isinstance(value, str):
        return value
    if not isinstance(value, dict) or 'blob' not in value:
        raise ValueError
    content = base64.b64decode(value['blob'])
    if content.startswith(ZSTD):
        if zstandard.frame_content_size(content) > MAX_DECODE_BYTES:
            raise ValueError
        with zstandard.ZstdDecompressor(max_window_size=MAX_DECODE_BYTES).stream_reader(content) as reader:
            content = reader.read(MAX_DECODE_BYTES + 1)
    if len(content) > MAX_DECODE_BYTES:
        raise ValueError
    return content.decode('utf-8')


def _xml(text):
    if not text or len(text) > MAX_DECODE_BYTES or DOCTYPE.search(text):
        raise ValueError
    return ElementTree.fromstring(text.lstrip())


def _find(root, path):
    return root.findtext(path, '') if root is not None else ''


def _payload(columns, warnings):
    for key in ('message_content', 'compress_content'):
        try:
            text = _text(columns.get(key))
            if text:
                return text
        except (ValueError, zstandard.ZstdError):
            warnings['decodeFailures'] = 1
    return ''


def _forward_records(node, warnings, depth=0):
    if node is None:
        warnings['unexpandedForwards'] += 1
        return []
    try:
        if node.text and node.text.lstrip().startswith('<') and not len(node):
            node = _xml(node.text)
        if depth >= 8:
            raise ValueError
    except (ValueError, ElementTree.ParseError):
        warnings['unexpandedForwards'] += 1
        return []
    if node.tag == 'datalist':
        data = node
    else:
        data = node.find('./datalist')
        if data is None:
            data = node.find('./recordinfo/datalist')
    if data is None or not data.findall('./dataitem'):
        warnings['unexpandedForwards'] += 1
        return []
    seen = set()
    items = []
    for row in data.findall('./dataitem'):
        ident = row.get('dataid', '')
        if ident and ident in seen:
            continue
        if ident:
            seen.add(ident)
        item = {'id': ident, 'type': row.get('datatype', ''),
                'text': _find(row, './datadesc'), 'sourceTime': _find(row, './sourcetime')}
        nested = row.find('./recordinfo')
        if nested is None:
            nested = row.find('./recorditem')
        if nested is not None or item['type'] == '17':
            item['children'] = _forward_records(nested, warnings, depth + 1)
        items.append(item)
    return items


def _duration(metadata):
    """Playback length in whole seconds.

    WeChat states voice length in milliseconds and video length in seconds.
    Anything under a second still counts as one, so a short clip is not lost.
    """
    if metadata.get('voicelength'):
        milliseconds = integer(metadata['voicelength'])
        return (milliseconds + 999) // 1000 if milliseconds else 0
    return integer(metadata.get('playlength'))


def sticker_locators(record):
    """Yield (digest, locator, aeskey) for the stickers in one archived row.

    The locator stays out of the analysis model on purpose. Only an explicit
    download reads it back from the archive, so a report never carries a
    vendor address.

    A non-empty `aeskey` means that address serves ciphertext rather than the
    picture itself. WeChat states both addresses on the same node, so the plain
    one is preferred and this is the fallback.
    """
    columns = record['columns']
    sender = record.get('sender') or ''
    prefix = sender + ':\n'
    for key in ('message_content', 'compress_content'):
        try:
            text = _text(columns.get(key))
        except (ValueError, zstandard.ZstdError):
            continue
        if not text:
            continue
        # A group message carries the sender in front of its payload. describe()
        # strips it the same way, and an XML parser cannot step over it.
        if sender and text.startswith(prefix):
            text = text[len(prefix):]
        try:
            root = _xml(text)
        except (ValueError, ElementTree.ParseError):
            continue
        node = root if root.tag == 'emoji' else root.find('./emoji')
        if node is None:
            continue
        digest = (node.get('md5') or '').lower()
        if not re.fullmatch(r'[0-9a-f]{32}', digest):
            continue
        if url := node.get('cdnurl'):
            yield digest, url, ''
        if (url := node.get('encrypturl')) and re.fullmatch(r'[0-9a-fA-F]{32}', node.get('aeskey') or ''):
            yield digest, url, (node.get('aeskey') or '').lower()


def _media(kind, node, warnings):
    metadata = {}
    if node is not None:
        for key in ('md5', 'filemd5', 'length', 'len', 'width', 'height', 'voicelength', 'playlength',
                    'totallen', 'fileext', 'cdnthumburl', 'thumburl'):
            value = node.get(key) or _find(node, './' + key)
            if value:
                # A thumbnail locator proves metadata only. Never propagate the locator.
                metadata[key] = True if key.endswith('url') else value
    state = 'metadataOnly' if metadata else 'sourceMissing'
    warnings['media.' + kind + '.' + state] += 1
    digest = metadata.get('md5') or metadata.get('filemd5') or ''
    digest = digest.lower() if re.fullmatch(r'[0-9a-fA-F]{32}', digest) else ''
    # Stickers state their size as `len`; pictures and files use length/totallen.
    size = integer(metadata.get('totallen') or metadata.get('length') or metadata.get('len'))
    return {'kind': kind, 'status': state, 'metadata': metadata}, Resource(
        kind, size=size,
        width=integer(metadata.get('width')), height=integer(metadata.get('height')), md5=digest,
        duration=_duration(metadata))


def _shared_title(base, root):
    """The name a shared contact or a shared place is shown under.

    Both carry it as an attribute, and both may nest the element one level down.
    """
    if root is None:
        return ''
    if base == 42:
        node = root if root.tag == 'msg' else root.find('./msg')
        return (node.get('nickname') or node.get('alias') or '') if node is not None else ''
    node = root if root.tag == 'location' else root.find('./location')
    return (node.get('poiname') or node.get('label') or '') if node is not None else ''


def _pat_interact(root, group_id):
    pat = root if root.tag == 'pat' else root.find('./pat')
    if pat is None:
        return None
    from_user = _find(pat, './fromusername').strip()
    to_user = _find(pat, './pattedusername').strip()
    if not (MEMBER.fullmatch(from_user) and MEMBER.fullmatch(to_user)):
        return None
    template = _find(pat, './template').strip()
    tail = ''
    if '拍了拍' in template:
        after = template.split('拍了拍', 1)[1]
        tail = re.sub(r'\$\{[^}]+\}', '', after).strip(' "“”')
    return Interact(
        verb='拍了拍',
        from_uid=stable_member(group_id, from_user),
        to_uid=stable_member(group_id, to_user),
        tail=tail,
    )


def _joined_members(root, group_id, template_text):
    if not JOIN_HINT.search(template_text or ''):
        return ()
    links = root.findall('./sysmsgtemplate/content_template/link_list/link')
    joined = []
    seen = set()
    for link in links:
        name = (link.get('name') or '').lower()
        if name not in ('names', 'other', 'adder', 'invitees', 'members') and 'name' not in name:
            continue
        for member in link.findall('./memberlist/member'):
            username = _find(member, './username').strip()
            if not MEMBER.fullmatch(username) or username.endswith('@chatroom') or username in seen:
                continue
            seen.add(username)
            joined.append(SenderRef(uid=stable_member(group_id, username), name=_find(member, './nickname').strip()))
    return tuple(joined)


def _source_name(root, app):
    return (
        _find(app, './sourcedisplayname').strip()
        or _find(root, './appinfo/appname').strip()
        or _find(app, './appinfo/appname').strip()
        or _find(app, './weappinfo/sourcedisplayname').strip()
    )


def _describe_appmsg(root, app, subtype, detail, values):
    title = _find(app, './title').strip()
    url = _find(app, './url').strip()
    source_name = _source_name(root, app)
    if subtype in (33, 36):
        weapp = app.find('./weappinfo') if app is not None else None
        app_id = _find(weapp, './appid').strip()
        name = source_name or _find(weapp, './weappiconurl').strip() and '' or title
        detail['mini_app'] = {'appId': app_id, 'name': name or title, 'title': title}
    elif subtype in (51, 63):
        feed = app.find('./finderFeed') if app is not None else None
        live = app.find('./finderLive') if app is not None else None
        node = live if live is not None else feed
        author = _find(node, './nickname').strip() or source_name
        desc = _find(node, './desc').strip() or title
        detail['video_feed'] = {'author': author, 'live': subtype == 63 or live is not None, 'title': desc}
        if not title:
            title = desc or author
    elif subtype == 5:
        detail['article'] = {'source': source_name, 'title': title}
    elif subtype == 53:
        first_line = title.splitlines()[0].strip() if title else ''
        detail['solitaire'] = {'title': first_line}
    values['card_title'] = title
    if url:
        values['card_url'] = url
        values['has_link'] = True


def _apply_text_signals(text, values):
    if text and URL_RE.search(text):
        values['has_link'] = True
    faces = extract_faces(text)
    if faces:
        values['faces'] = faces
        values['face_count'] = len(faces)


def describe(record, group_id, *, lookup=None):
    """Return derived fields and content-free diagnostics. Raw bytes stay in the archive."""
    columns = record['columns']
    warnings = Counter()
    if not record['sender']:
        warnings['unknownSenders'] = 1
    raw_type = columns['local_type']
    base = raw_type & 0xffffffff if type(raw_type) is int else 0
    msg = _payload(columns, warnings)
    prefix = record['sender'] + ':\n'
    if record['sender'] and msg.startswith(prefix):
        msg = msg[len(prefix):]

    detail = {}
    values = {}
    kind = MessageKind.EMPTY
    text = ''
    if base == 1:
        # XML escaping belongs to structural payloads. Keep ordinary text
        # byte-for-byte after removing the source's sender prefix.
        text, kind = msg, MessageKind.TEXT
        _apply_text_signals(text, values)
    elif base in (10000, 10002):
        text, kind = msg, MessageKind.SYSTEM
        if msg.lstrip().startswith('<'):
            try:
                root = _xml(msg)
                sys_type = (root.get('type') or '').lower()
                if sys_type == 'revokemsg' or root.find('./revokemsg') is not None:
                    values['is_recalled'] = True
                if sys_type == 'pat' or root.find('./pat') is not None:
                    interact = _pat_interact(root, group_id)
                    if interact is not None:
                        values['interact'] = interact
                template_text = _find(root, './sysmsgtemplate/content_template/template')
                if template_text:
                    joined = _joined_members(root, group_id, template_text)
                    if joined:
                        values['joined_members'] = joined
                text = _find(root, './revokemsg/replacemsg') or template_text or _find(root, './pat/template')
            except (ValueError, ElementTree.ParseError):
                warnings['parseFailures'] = 1
        elif '撤回了一条消息' in msg:
            values['is_recalled'] = True
        warnings['systemMessages'] = 1
        values['is_system'] = True
    elif base in MEDIA or base == 49:
        subtype = (raw_type >> 32) & 0xffffffff
        root = None
        if msg:
            try:
                root = _xml(msg)
            except (ValueError, ElementTree.ParseError):
                warnings['parseFailures'] = 1
        app = root.find('./appmsg') if root is not None and root.tag != 'appmsg' else root
        subtype = integer(_find(app, './type')) or subtype
        if base == 49 and subtype == 57:
            kind, text = MessageKind.TEXT, _find(app, './title')
            _apply_text_signals(text, values)
            refer = app.find('./refermsg') if app is not None else None
            target = server_key(_find(refer, './svrid'))
            resolved = lookup(target) if target and lookup else None
            status = 'resolved' if resolved else 'unresolved'
            warnings['quotes.' + status] = 1
            detail['quote'] = {'target': target, 'status': status}
            chatusr = _find(refer, './chatusr').strip()
            target_uid = stable_member(group_id, chatusr) if MEMBER.fullmatch(chatusr) and not chatusr.endswith('@chatroom') else ''
            # When target_uid is known, omit refermsg/displayname because WeChat writes the local user's private remark there.
            refer_name = '' if target_uid else _find(refer, './displayname').strip()
            values['reply_to'] = ReplyRef(target, None, refer_name, _find(refer, './content'), sender_uid=target_uid)
        elif base == 49 and subtype in (19, 24):
            kind = MessageKind.FORWARD
            record_item = app.find('./recorditem') if app is not None else None
            tree = _forward_records(record_item, warnings)
            detail['forward'] = tree
            warnings['forwards'] = 1
            values.update(forward_count=1, forward_message_count=len(tree), forward_unknown_count=int(not tree))
        elif base == 49 and subtype in (2000, 2001):
            # A transfer or a red packet. It carries no readable body, and its
            # title is a greeting rather than something the sender wrote.
            kind = MessageKind.WALLET
            values['has_wallet'] = True
            wallet_kind = 'transfer' if subtype == 2000 else 'red_packet'
            greeting = _find(app, './wcpayinfo/sendertitle').strip() or _find(app, './title').strip()
            detail['wallet'] = {'kind': wallet_kind, **({'greeting': greeting} if greeting else {})}
        elif base in MEDIA or subtype == 6:
            media_kind = MEDIA[base] if base in MEDIA else 'file'
            kind = MEDIA_KIND[media_kind]
            tag = MEDIA_TAG.get(media_kind)
            node = (root if root.tag == tag else root.find('./' + tag)) if root is not None and tag else (
                app.find('./appattach') if app is not None and media_kind == 'file' else None)
            detail['media'], resource = _media(media_kind, node, warnings)
            if media_kind == 'file':
                resource = Resource('file', filename=_find(app, './title'), size=resource.size, md5=resource.md5)
                if resource.filename and detail['media']['status'] == 'sourceMissing':
                    warnings.pop('media.file.sourceMissing')
                    warnings['media.file.metadataOnly'] = 1
                    detail['media']['status'] = 'metadataOnly'
            values['resources'] = (resource,)
            values.update(image_count=int(media_kind == 'image'), sticker_count=int(media_kind == 'sticker'),
                          has_file=media_kind == 'file', has_video=media_kind == 'video', has_audio=media_kind == 'audio')
        else:
            kind = MessageKind.CARD
            _describe_appmsg(root, app, subtype, detail, values)
    elif base in (42, 48):
        # A shared contact and a shared location are both "a thing someone sent".
        # The model already carries that shape as a card, so they stop being unknown.
        root = None
        if msg:
            try:
                root = _xml(msg)
            except (ValueError, ElementTree.ParseError):
                warnings['parseFailures'] = 1
        kind = MessageKind.CARD
        shared_name = _shared_title(base, root)
        values['card_title'] = shared_name
        if base == 42 and shared_name:
            detail['contact_card'] = {'name': shared_name}
        elif base == 48 and shared_name:
            detail['location'] = {'name': shared_name}
    elif base == 50:
        # Voice / video call event. Kept out of unknownTypes and audio/video media counts.
        kind = MessageKind.EMPTY
        mode = 'video' if ('video' in msg.lower() or '视频' in msg) else 'voice'
        detail['call'] = {'mode': mode}
    else:
        warnings['unknownTypes'] = 1

    if base in (1, 49) and columns.get('source'):
        try:
            source = _xml(_text(columns['source']))
            at = _find(source, './atuserlist')
            mentions = tuple(Mention(at_type=1) if user == 'notify@all' else
                             Mention(uid=stable_member(group_id, user), at_type=2)
                             for user in dict.fromkeys(at.split(','))
                             if user == 'notify@all' or MEMBER.fullmatch(user))
            if mentions:
                values['mentions'] = mentions
                warnings['mentions'] = len(mentions)
        except (ValueError, ElementTree.ParseError, zstandard.ZstdError):
            warnings['sourceParseFailures'] = 1
    return kind, text, detail, values, warnings


class Parser:
    def __init__(self, corpus, ids):
        self.corpus = corpus
        self.ids = ids
        self.warnings = Counter()

    def normalize(self, raw, index):
        from .archive import read_raw
        ident, seq, stamp = raw['msgId'], raw['msgSeq'], raw['msgTime']
        uid = raw.get('senderUid')
        kind, text, detail, values, warnings = describe(read_raw(self.corpus, raw['wechatRow']), self.corpus.meta['group'],
                                                        lookup=self.ids.get)
        self.warnings.update(warnings)
        names = {}
        if uid:
            for field in ('groupNickname', 'wechatNickname'):
                row = self.corpus.db.execute('''SELECT value FROM wechat_names WHERE uid=? AND field=?
                    ORDER BY observed DESC,evidence DESC,value DESC LIMIT 1''', (uid, field)).fetchone()
                if row:
                    names[field] = row[0]
        sender = SenderRef(uid=uid, name='群友 ' + uid[3:15] if uid and not names else '',
                           group_card=names.get('groupNickname', ''), nickname=names.get('wechatNickname', ''))
        timestamp_ms = stamp * 1000
        return NormalizedMessage(index, ident, str(seq), timestamp_ms, hour_from_ms(timestamp_ms),
                                 kind, text, sender, source_details=detail, **values)
