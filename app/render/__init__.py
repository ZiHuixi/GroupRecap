"""报告渲染层：头像压缩 / report.json 组装。"""

from .avatars import AvatarAsset, AvatarBundle, load_avatars, uin_from_filename
from .report import TimingBreakdown, build_report

__all__ = [
    "AvatarAsset",
    "AvatarBundle",
    "TimingBreakdown",
    "build_report",
    "load_avatars",
    "uin_from_filename",
]
