"""Size limits for deployed site files and the local export archive."""

MB = 1_000_000
LIMITS_KEY = "export_limits"
DEFAULT_LIMITS = {"fileLimitMb": 200, "totalLimitMb": 500, "zipLimitMb": 500}
MAX_LIMIT_MB = (2**53 - 1) // MB


def validate_limits(value):
    if (not isinstance(value, dict) or value.keys() != DEFAULT_LIMITS.keys()
            or any(type(mb) is not int or not 1 <= mb <= MAX_LIMIT_MB for mb in value.values())):
        raise ValueError("请为单文件、站点总大小和 ZIP 上限分别填写有效的正整数 MB。")
    return value


def export_limits(db):
    return validate_limits({**DEFAULT_LIMITS, **db.get_setting(LIMITS_KEY, {})})
