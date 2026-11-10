# 模板创作任务说明

为 GroupReport 设计或修改报告模板。先阅读本目录 GUIDE.md、AGENT.md 与项目架构文档，以 ring 为当前示例。

明确目标读者、视觉风格、内容重点、手机与电脑阅读方式；根据用户已有说明继续推进，缺少关键业务含义时再提问。制作可视预览，记录选定方向和验收结果。

只使用当前 Analysis、Plan 与 Scene。数据引用必须写 `itemId::outputId`；模块能力由 inputs、accepts、slots 声明。Plan 使用 theme、items、tier、data；实例数据由 Compose 提供。不要添加代次字段、历史文件读入、字段别名或转换层。

在 templates/_workshop/<id>/ 创作，通过 tools/theme.py check 后生成 HTML 和截图检查，再使用 publish 发布。事实、参数和隐私规则由应用负责，模板只决定呈现。
