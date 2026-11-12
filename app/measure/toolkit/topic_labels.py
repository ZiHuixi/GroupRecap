from ..context import domain_of

POSITIVE_WORDS = frozenset(
    "开心 高兴 快乐 喜欢 爱 好棒 厉害 牛 强 赞 完美 优秀 满意 舒服 幸福 期待 惊喜 可爱 好看 好听 好玩 有趣 感动 温暖 贴心 靠谱 给力 太强 无敌 美滋滋 爽 治愈 好评 支持 加油 谢谢 感谢 辛苦 不错".split()
)
NEGATIVE_WORDS = frozenset(
    "难过 伤心 生气 烦 累 崩 破防 无语 恶心 讨厌 难受 焦虑 压力 绝望 摆烂 躺平 麻了 完了 糟糕 失败 垃圾 坑 烂 差 惨 哭死 想哭 心累 头疼 折磨 抑郁 沮丧 失望 遗憾 抱怨 吐槽 疯了 吐了 烦躁 委屈".split()
)
LINK_TYPES = (
    (
        "视频",
        ("bilibili", "b23.tv", "youtube", "youtu.be", "douyin", "iesdouyin", "vimeo", "ixigua"),
    ),
    ("代码仓库", ("github", "gitee", "gitlab", "stackoverflow")),
    ("文章/问答", ("zhihu", "juejin", "csdn", "cnblogs", "medium", "sspai", "weixin", "mp.weixin")),
    ("社交", ("weibo", "xiaohongshu", "xhslink", "tieba", "douban", "twitter", "x.com")),
    ("音乐", ("music.163", "y.qq.com", "qqmusic", "spotify")),
    ("购物", ("taobao", "tmall", "jd.com", "pinduoduo")),
    ("文档/网盘", ("pan.baidu", "docs.qq", "shimo", "notion", "yuque")),
    ("游戏", ("steam", "nga", "miyoushe", "hoyolab")),
)


def _link_type(url: str) -> str:
    host = domain_of(url)
    if not host:
        return ""
    for name, hints in LINK_TYPES:
        for hint in hints:
            if hint in host:
                return name
    return "其他"
