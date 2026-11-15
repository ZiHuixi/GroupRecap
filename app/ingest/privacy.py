"""Privacy policy and stable identity anonymization for analysis facts."""
from dataclasses import dataclass, field
from typing import Any, Dict, FrozenSet, Iterable, Mapping, Sequence, Tuple
import re
MODE_FIELDS: Dict[str, FrozenSet[str]] = {
    "private": frozenset(),
    "share": frozenset(),
    "public": frozenset({"group_name", "group_id", "uin", "nickname", "filename", "precise_time", "avatar", "excerpts", "personal_entry"}),
}

FIELD_LABELS: Tuple[Tuple[str, str, str], ...] = (
    ("group_name", "群名称", "隐藏报告标题、页脚及群资料中的群名称"),
    ("group_id", "群号", "不发布可用于搜索群聊的群号码"),
    ("uin", "成员 QQ 号", "用稳定内部代号替换号码，保留昵称；远程头像地址也会移除"),
    ("nickname", "成员昵称与历史昵称", "用群友代号替换昵称，成员之间的统计关系保留"),
    ("avatar", "成员头像", "移除头像和头像资源引用"),
    ("excerpts", "聊天原文与例句", "保留统计、词语和梗本身，移除原消息摘录与例句"),
    ("filename", "文件名", "保留文件统计，移除文件名"),
    ("precise_time", "精确时间", "事件时间仅保留到日期，小时/月度汇总仍保留"),
    ("personal_entry", "个人报告", "不发布个人报告入口、个人阅读数据和个人版式"),
)

#: 分享模式下的假名前缀
ANON_PREFIX = "群友"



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


def _coarsen_iso(value: str) -> str:
    """把 ISO 时间戳粗化到「日」。解析不了就原样返回，不假装成功。"""

    if not value or len(value) < 10:
        return value
    return value[:10]
