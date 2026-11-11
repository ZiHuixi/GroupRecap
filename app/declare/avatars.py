"""Allowed remote avatar address; no network access is performed here."""
import re

REMOTE_AVATAR = re.compile(r"https://q1\.qlogo\.cn/g\?b=qq&nk=[0-9]{5,12}&s=140\Z")


def remote_avatar(uin):
    value = str(uin or "")
    return f"https://q1.qlogo.cn/g?b=qq&nk={value}&s=140" if re.fullmatch(r"[0-9]{5,12}", value) else ""
