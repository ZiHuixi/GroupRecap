# -*- coding: utf-8 -*-
"""groupreport 测试包。

放一个 __init__.py 是刻意的：它让 pytest 以「包内模块」的方式导入 tests.*,
从而 `from tests._helpers import ...` 这类绝对导入在 CI 与本地都稳定，
不依赖 pytest 的 rootdir 插入顺序。
"""
