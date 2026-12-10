"""Resource aggregations, computed once for all inventory and media recipes."""

from collections import Counter, defaultdict
from dataclasses import dataclass
from os.path import splitext
from .context import date_label, domain_of, local_day
from .datasets.frozen import freeze

APP_HINTS = (
    ("哔哩哔哩", ("bilibili", "b23.tv")),
    ("抖音", ("douyin", "iesdouyin")),
    ("网易云音乐", ("music.163", "163cn")),
    ("QQ音乐", ("y.qq.com", "qqmusic")),
    ("知乎", ("zhihu",)),
    ("微博", ("weibo",)),
    ("小红书", ("xiaohongshu", "xhslink")),
    ("GitHub", ("github",)),
    ("淘宝", ("taobao", "tmall")),
    ("微信", ("weixin", "mp.weixin")),
    ("YouTube", ("youtube", "youtu.be")),
)
EXT_GROUPS = (
    ("图片", ("jpg", "jpeg", "png", "webp", "gif", "bmp", "heic")),
    ("视频", ("mp4", "mov", "mkv", "avi", "webm")),
    ("音频", ("mp3", "amr", "m4a", "wav", "ogg", "silk")),
    ("文档", ("pdf", "doc", "docx", "xls", "xlsx", "ppt", "pptx", "txt", "md")),
    ("压缩包", ("zip", "rar", "7z", "tar", "gz")),
    ("代码", ("py", "js", "ts", "java", "c", "cpp", "go", "rs", "html", "css", "json")),
)


def app_of(url):
    host = domain_of(url)
    return next(
        (name for name, hints in APP_HINTS if any((hint in host for hint in hints))), host or "其他"
    )


def group_of(ext):
    return next((name for name, exts in EXT_GROUPS if ext in exts), "其他" if ext else "无扩展名")


def month_of(ts):
    return date_label(local_day(ts))[:7]


@dataclass(frozen=True, slots=True)
class StickerSummary:
    inventory: object
    people: object
    sends: object
    new_images: object
    personal_months: object
    personal_new: object
    solo: object
    sent_bytes: int
    sizes: tuple
    observed: object


def stickers(dataset):
    people, months, personal_new = (
        defaultdict(Counter),
        defaultdict(Counter),
        defaultdict(Counter),
    )
    sends, new, solo = (Counter(), Counter(), Counter())
    sent_bytes = 0
    observed = {}
    for md5, pid, ts, size in dataset.sticker_events:
        entry = observed.setdefault(md5, {"first_pid": pid, "first_ts": ts, "last_ts": ts})
        if ts < entry["first_ts"]:
            entry["first_ts"], entry["first_pid"] = ts, pid
        entry["last_ts"] = max(entry["last_ts"], ts)
        month = month_of(ts)
        sends[month] += 1
        sent_bytes += size
        if pid:
            people[pid][md5] += 1
            months[pid][month] += 1
    for row in dataset.stickers.values():
        month = month_of(row.first_ts)
        new[month] += 1
        for pid in row.people:
            personal_new[pid][month] += 1
        if len(row.people) == 1:
            solo[row.people[0]] += 1
    return StickerSummary(
        dataset.stickers,
        freeze(people),
        freeze(sends),
        freeze(new),
        freeze(months),
        freeze(personal_new),
        freeze(solo),
        sent_bytes,
        tuple((row.size for row in dataset.stickers.values() if row.size)),
        freeze(observed),
    )


@dataclass(frozen=True, slots=True)
class StickerSpread:
    pairs: object
    personal: object


def sticker_spread(dataset, *, max_hours):
    uses = defaultdict(list)
    for md5, pid, ts, _ in dataset.sticker_events:
        if pid:
            uses[md5].append((ts, pid))
    pairs, personal = (defaultdict(list), defaultdict(list))
    for md5, events in uses.items():
        events.sort()
        first_ts, first = events[0]
        for ts, second in events[1:]:
            if second != first:
                hours = (ts - first_ts) / 3600000
                if hours <= max_hours:
                    pairs[first, second].append((hours, md5))
                    personal[first].append((second, hours))
                break
    return StickerSpread(freeze(pairs), freeze(personal))


@dataclass(frozen=True, slots=True)
class MediaSummary:
    image_counts: object
    image_people: object
    person_images: object
    image_total: int
    files: object
    apps: object
    person_apps: object
    hosts: object
    person_hosts: object
    months: object
    person_months: object
    groups: object
    person_groups: object
    extensions: object
    person_extensions: object
    person_bytes: object
    kind_bytes: object
    image_urls: object
    person_voice_count: object
    person_voice_seconds: object
    voice_total: int
    voice_seconds: int
    voice_longest: object


def media(dataset):
    image_counts, image_people, person_images = (
        Counter(),
        defaultdict(Counter),
        defaultdict(Counter),
    )
    image_total = 0
    image_urls = {}
    files = {}
    apps, hosts, months, groups, extensions = (Counter() for _ in range(5))
    person_apps, person_hosts, person_months, person_groups, person_extensions = (
        defaultdict(Counter) for _ in range(5)
    )
    person_voice_count, person_voice_seconds = defaultdict(int), defaultdict(int)
    voice_total = voice_seconds = 0
    voice_longest = (0, "", 0)
    for pid, title, url in dataset.cards:
        apps[app_of(url)] += 1
        if pid:
            person_apps[pid][app_of(url)] += 1
        host = domain_of(url)
        if host:
            hosts[host] += 1
            if pid:
                person_hosts[pid][host] += 1
    for pid, ts, resource in dataset.resource_events:
        if resource.kind == "audio":
            raw_duration = getattr(resource, "duration", 0) or 0
            if not raw_duration and str(resource.subtype or "").isdigit():
                raw_duration = int(resource.subtype)
            seconds = max(0, int(raw_duration))
            voice_total += 1
            voice_seconds += seconds
            if pid:
                person_voice_count[pid] += 1
                if seconds > 0:
                    person_voice_seconds[pid] += seconds
            if seconds > voice_longest[0]:
                voice_longest = (seconds, pid, ts)
        if resource.kind == "image":
            image_total += 1
            if resource.md5:
                image_counts[resource.md5] += 1
                if resource.url.startswith(("https://", "http://")):
                    image_urls.setdefault(resource.md5, resource.url)
                if pid:
                    image_people[resource.md5][pid] += 1
                    person_images[pid][resource.md5] += 1
        if pid and resource.kind == "file" and (resource.size > files.get(pid, (0, ""))[0]):
            files[pid] = (resource.size, resource.filename or "（无名文件）")
        host = domain_of(resource.url)
        if host:
            hosts[host] += 1
            if pid:
                person_hosts[pid][host] += 1
        if resource.size > 0:
            month = month_of(ts)
            months[month] += resource.size
            if pid:
                person_months[pid][month] += resource.size
        ext = splitext(resource.filename or "")[1].lower().lstrip(".")
        group = group_of(ext)
        groups[group] += 1
        if pid:
            person_groups[pid][group] += 1
        if ext:
            extensions[ext] += 1
            if pid:
                person_extensions[pid][ext] += 1
    return MediaSummary(
        *(
            freeze(value)
            for value in (
                image_counts,
                image_people,
                person_images,
                image_total,
                files,
                apps,
                person_apps,
                hosts,
                person_hosts,
                months,
                person_months,
                groups,
                person_groups,
                extensions,
                person_extensions,
                dataset.person_bytes,
                dataset.kind_bytes,
                image_urls,
                person_voice_count,
                person_voice_seconds,
                voice_total,
                voice_seconds,
                voice_longest,
            )
        )
    )


def link_types(dataset):
    from .toolkit.topic_labels import _link_type

    group, personal = (Counter(), defaultdict(Counter))
    for pid, title, url in dataset.cards:
        kind = _link_type(url)
        if kind:
            group[kind] += 1
            if pid:
                personal[pid][kind] += 1
    for pid, ts, resource in dataset.resource_events:
        kind = _link_type(resource.url)
        if kind:
            group[kind] += 1
            if pid:
                personal[pid][kind] += 1
    return freeze((group, personal))
