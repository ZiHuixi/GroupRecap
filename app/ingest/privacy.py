# -*- coding: utf-8 -*-
"""隐私裁剪：在**生成 report.json 时**就抹掉敏感字段，而不是渲染时打码。

为什么不在渲染时打码：打码只是把内容盖住，数据仍然在 JSON 里。用户把报告
发给别人、或者以后上传到分享站，原始 JSON 一旦外泄，打码等于没打。所以
隐私必须在**数据层**生效——渲染层拿不到某个字段，就自然不渲染那一块版面，
也不会出现「一块黑色马赛克反而更显眼」的问题。

三种模式（字段清单见 docs/UX-UPGRADE-PLAN.md 3.10）：

| 模式    | 隐藏                                      | 适用           |
|---------|-------------------------------------------|----------------|
| private | 什么都不隐藏（默认）                      | 自己看 / 本地  |
| share   | 群号 + 成员 uin + 资源链接 + 文件名       | 发群里 / 发给朋友 |
| public  | share 的全部 + 群名 + 精确时间 + 头像     | 公开平台 / 托管站 |

关键的实现细节：**隐藏 uin 不能只删字段**。榜单、头像、发言统计都靠 uin 关联，
直接删会让同一个人在不同榜单里变成不同的匿名，报告就碎了。所以这里做的是
「换键」：按发言量降序把 uin 映射成稳定的假名（群友 01、群友 02 ...），
所有引用同一份映射。
"""

from __future__ import annotations

import copy
import hashlib
import re
from dataclasses import dataclass, field
from typing import Any, Dict, FrozenSet, Iterable, List, Mapping, Optional, Sequence, Tuple

#: 可隐藏字段 -> 三种模式各自是否隐藏。
#: 键名与 report.json 的结构无关，纯粹是「概念字段」。
MODE_FIELDS: Dict[str, FrozenSet[str]] = {
    #: 自己看的那份报告不该被动手脚：uin、群名、头像全留着，否则榜单上
    #: 全是「群友 07」，用户第一眼就会以为程序坏了。隐私是**导出分享时**的事。
    "private": frozenset(),
    "share": frozenset({"group_id", "uin", "resource_url", "filename"}),
    "public": frozenset(
        {"group_name", "group_id", "uin", "resource_url", "filename", "precise_time", "avatar"}
    ),
}

#: 界面上的开关名称与说明（前端直接渲染这张表，不写死文案）。
FIELD_LABELS: Tuple[Tuple[str, str, str], ...] = (
    ("group_name", "群名称", "群名出现在标题和页脚"),
    ("group_id", "群号", "群号可以直接搜到群"),
    ("uin", "成员 QQ 号", "换成「群友 01」这样的假名，保持同一人前后一致"),
    ("resource_url", "资源链接", "图片/文件链接里带 fileid，能反查"),
    ("filename", "文件名", "群友上传的文件名经常含真名"),
    ("precise_time", "精确时间", "只保留到「日」，不暴露几点几分"),
    ("avatar", "头像", "头像本身可以识别人"),
)

#: 分享模式下的假名前缀
ANON_PREFIX = "群友"

#: 原始 QQ 号的形状（纯数字）。assert_clean 用它区分「真 uin」与「群友07」。
_RAW_UIN_RE = re.compile(r"^\d{4,}$")


@dataclass(frozen=True, slots=True)
class PrivacyPolicy:
    """用户选定的隐私口径。

    hide 是最终生效的集合：既可以是预设模式，也可以是用户逐项勾选的结果。
    两者的关系是「预设给默认值，勾选覆盖」——所以这里同时保留 mode 与 hide，
    mode 只用于显示「你改过默认值」。
    """

    mode: str = "private"
    hide: FrozenSet[str] = field(default_factory=lambda: MODE_FIELDS["private"])

    @classmethod
    def from_mode(cls, mode: str) -> "PrivacyPolicy":
        if mode not in MODE_FIELDS:
            raise ValueError("未知隐私模式: %s（可选 %s）" % (mode, "/".join(MODE_FIELDS)))
        return cls(mode=mode, hide=MODE_FIELDS[mode])

    @classmethod
    def custom(cls, hide: Iterable[str], *, mode: str = "private") -> "PrivacyPolicy":
        unknown = set(hide) - {name for name, _, _ in FIELD_LABELS}
        if unknown:
            raise ValueError("未知隐私字段: %s" % ", ".join(sorted(unknown)))
        return cls(mode=mode, hide=frozenset(hide))

    def hides(self, name_: str) -> bool:
        return name_ in self.hide

    def as_dict(self) -> Dict[str, Any]:
        return {
            "mode": self.mode,
            "hide": sorted(self.hide),
            "labels": [
                {"key": key, "label": label, "hint": hint, "hidden": key in self.hide}
                for key, label, hint in FIELD_LABELS
            ],
        }


@dataclass(slots=True)
class PrivacyStats:
    """裁剪了什么、动了多少行——写进 meta 让用户能自己核对。"""

    mode: str = "share"
    hidden: List[str] = field(default_factory=list)
    anonymized_senders: int = 0
    stripped_avatars: int = 0
    stripped_urls: int = 0
    stripped_filenames: int = 0
    coarsened_times: int = 0

    def as_dict(self) -> Dict[str, Any]:
        return {
            "mode": self.mode,
            "hidden": list(self.hidden),
            "anonymized_senders": self.anonymized_senders,
            "stripped_avatars": self.stripped_avatars,
            "stripped_urls": self.stripped_urls,
            "stripped_filenames": self.stripped_filenames,
            "coarsened_times": self.coarsened_times,
        }


def _pseudonym(index: int) -> str:
    return "%s%02d" % (ANON_PREFIX, index + 1)


def build_alias_map(senders: Sequence[Mapping[str, Any]]) -> Dict[str, str]:
    """发言人 -> 假名。按 message_count 降序编号，保证同一份数据每次生成都一致。

    排序里带 uin 兜底，避免两个同票的人互换编号导致两次导出的截图对不上。
    """

    ordered = sorted(
        senders,
        key=lambda s: (-int(s.get("message_count") or 0), str(s.get("uin") or s.get("key") or "")),
    )
    return {str(s.get("key")): _pseudonym(i) for i, s in enumerate(ordered)}


def _strip_url(resource: Mapping[str, Any]) -> Dict[str, Any]:
    out = dict(resource)
    out["url"] = ""
    return out


def _coarsen_iso(value: str) -> str:
    """把 ISO 时间戳粗化到「日」。解析不了就原样返回，不假装成功。"""

    if not value or len(value) < 10:
        return value
    return value[:10]


def apply_privacy(
    report: Mapping[str, Any],
    policy: PrivacyPolicy,
    *,
    avatar_by_uin: Optional[Mapping[str, str]] = None,
) -> Tuple[Dict[str, Any], PrivacyStats]:
    """返回裁剪后的 report（深拷贝，不改入参）与统计。

    avatar_by_uin 是原始 uin -> data URI 的映射。隐藏 uin 时需要把它重建成
    假名 -> data URI，否则前端按 uin 取头像会全部落空。
    """

    data = copy.deepcopy(dict(report))
    stats = PrivacyStats(mode=policy.mode, hidden=sorted(policy.hide))
    meta = data.setdefault("meta", {})

    hide_uin = policy.hides("uin")
    hide_avatar = policy.hides("avatar")
    hide_url = policy.hides("resource_url")
    hide_filename = policy.hides("filename")
    hide_time = policy.hides("precise_time")

    senders: List[Dict[str, Any]] = list(data.get("senders") or [])
    alias: Dict[str, str] = build_alias_map(senders) if hide_uin else {}
    if hide_uin:
        stats.anonymized_senders = len(alias)
        # uin 也要能查到假名：榜单条目/头像/接龙发起人只带 uin
        for row in senders:
            uin = str(row.get("uin") or "")
            name = alias.get(str(row.get("key") or ""))
            if uin and name:
                alias.setdefault(uin, name)

    # ---- 顶层 chatInfo 派生字段
    if policy.hides("group_name"):
        meta["group_name"] = ""
    if policy.hides("group_id"):
        meta["group_id"] = ""
    if hide_time:
        time_range = meta.get("time_range") or {}
        if time_range:
            for key in ("start", "end"):
                if time_range.get(key):
                    time_range[key] = _coarsen_iso(str(time_range[key]))
                    stats.coarsened_times += 1
            time_range.pop("start_ms", None)
            time_range.pop("end_ms", None)
        if meta.get("generated_at"):
            meta["generated_at"] = _coarsen_iso(str(meta["generated_at"]))
            stats.coarsened_times += 1

    # ---- 发言人
    for row in senders:
        original_key = str(row.get("key") or "")
        if hide_uin:
            row["uin"] = ""
            row["key"] = alias.get(original_key, row.get("key"))
            row["name"] = alias.get(original_key, row.get("name"))
            # 群名片/昵称/备注全是真名线索，一起抹掉
            row["aliases"] = []
            row["group_cards"] = []
            row["nicknames"] = []
            row["remarks"] = []
    data["senders"] = senders

    # ---- 榜单：把 uin/sender_key/name 换成假名
    leaderboards = data.get("leaderboards") or {}
    for board in leaderboards.values():
        if not isinstance(board, dict):
            continue
        for entry in board.get("entries") or []:
            key = str(entry.get("sender_key") or "")
            if hide_uin:
                entry["uin"] = ""
                entry["sender_key"] = ""
                entry["name"] = alias.get(key, entry.get("name"))
        for item in board.get("items") or []:
            uin = str(item.get("uin") or "")
            initiator_uin = str(item.get("initiator_uin") or "")
            if hide_uin and (uin or initiator_uin):
                item["uin"] = ""
                item["initiator_uin"] = ""
                if item.get("name") and uin:
                    item["name"] = alias.get(uin, item["name"])
                if item.get("initiator") and initiator_uin:
                    item["initiator"] = alias.get(initiator_uin, item["initiator"])
                if item.get("participants"):
                    item["participants"] = [
                        alias.get(str(p), str(p)) if str(p) in alias else "" for p in item["participants"]
                    ]
            if hide_filename and item.get("filename"):
                item["filename"] = "（已隐藏）"
                stats.stripped_filenames += 1
            if hide_url and item.get("url"):
                item["url"] = ""
                stats.stripped_urls += 1
            if hide_time and item.get("ts") is not None:
                item["ts"] = None
                stats.coarsened_times += 1

    # ---- 头像
    avatars = data.get("avatars") or {}
    if hide_avatar:
        stats.stripped_avatars = len(avatars)
        data["avatars"] = {}
    elif hide_uin and avatars:
        source = avatar_by_uin if avatar_by_uin is not None else avatars
        rebuilt: Dict[str, str] = {}
        for uin, uri in source.items():
            target_key = alias.get(str(uin)) or alias.get("uin:" + str(uin))
            if target_key:
                rebuilt[target_key] = uri
        data["avatars"] = rebuilt
    else:
        data["avatars"] = dict(avatars)

    # ---- 热词：每条热词的 topSender/topSenderName 也是真名线索
    #: 这一块早先漏了：public 模式下 senders 已经变成「群友NN」，热词表里却还写着
    #: 原始 uin 与原始群名片，等于把最常说话的人直接点名（BUGS-FOUND privacy 条）。
    if hide_uin:
        for key in ("topWords", "topWordsNoRepeat"):
            rows = data.get(key) or []
            if not isinstance(rows, list):
                continue
            for row in rows:
                if not isinstance(row, dict):
                    continue
                sender = str(row.get("topSender") or "")
                if sender:
                    row["topSender"] = alias.get(sender, "")
                if row.get("topSenderName"):
                    row["topSenderName"] = alias.get(sender, "") or ""

    # ---- 过滤统计里的 bot 名单同样含 uin
    bots = meta.get("bots") or []
    if hide_uin:
        meta["bots"] = [alias.get(str(b), "") for b in bots]
        detail = meta.get("bots_detail") or []
        for row in detail:
            row["uin"] = ""
            row["key"] = alias.get(str(row.get("key") or ""), "")
            row["name"] = alias.get(str(row.get("key") or ""), row.get("name"))

    meta["privacy"] = stats.as_dict()
    return data, stats


def assert_clean(report: Mapping[str, Any], policy: PrivacyPolicy) -> List[str]:
    """自检：扫一遍 report，返回仍然存在的敏感值。测试与上线前校验用。

    这不是「防注入」级别的检查，只是防止某个新加的字段忘了走裁剪。
    """

    problems: List[str] = []
    meta = report.get("meta") or {}
    if policy.hides("group_id") and meta.get("group_id"):
        problems.append("meta.group_id 仍在")
    if policy.hides("group_name") and meta.get("group_name"):
        problems.append("meta.group_name 仍在")
    if policy.hides("uin"):
        for row in report.get("senders") or []:
            if row.get("uin"):
                problems.append("senders[].uin 仍在: %s" % row.get("uin"))
                break
        for board in (report.get("leaderboards") or {}).values():
            for entry in (board or {}).get("entries") or []:
                if entry.get("uin"):
                    problems.append("leaderboards[].entries[].uin 仍在")
                    break
    if policy.hides("uin"):
        #: 热词表也要查：这里曾经是漏网的一整块（senders 脱敏了、热词里还留着真名）。
        #: 只把「纯数字」当泄露——脱敏后的「群友07」也是非空字符串，不能一概算脏。
        for key in ("topWords", "topWordsNoRepeat"):
            for row in report.get(key) or []:
                if not isinstance(row, dict):
                    continue
                sender = str(row.get("topSender") or "")
                if _RAW_UIN_RE.match(sender):
                    problems.append("%s[].topSender 仍是原始 uin: %s" % (key, sender))
                    break
    if policy.hides("avatar") and (report.get("avatars") or {}):
        problems.append("avatars 非空")
    return problems
