"""File count and size limits for deployed sites and local archives."""

MIB = 1024 * 1024
LIMITS_KEY = "export_limits"
DEFAULT_LIMITS = {"fileLimitMb": 200, "totalLimitMb": 500, "zipLimitMb": 200, "fileCountLimit": 2000}
MAX_SAFE_INTEGER = 2**53 - 1
MAX_LIMIT_MB = MAX_SAFE_INTEGER // MIB


def validate_limits(value):
    if not isinstance(value, dict) or value.keys() != DEFAULT_LIMITS.keys():
        raise ValueError("请填写文件数量、单文件、站点总大小和 ZIP 上限。")
    for key, limit in value.items():
        if key == "fileCountLimit":
            if type(limit) is not int or not 2 <= limit <= MAX_SAFE_INTEGER:
                raise ValueError("文件总数上限必须是至少为 2 的整数。")
        elif type(limit) is not int or not 1 <= limit <= MAX_LIMIT_MB:
            raise ValueError("请为单文件、站点总大小和 ZIP 上限分别填写有效的正整数 MiB。")
    return value


def export_limits(db):
    return validate_limits({**DEFAULT_LIMITS, **db.get_setting(LIMITS_KEY, {})})
