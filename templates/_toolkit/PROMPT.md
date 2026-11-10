# 可复用的主题开发任务

请为 GroupReport 创建或修改一个报告主题。先读 `templates/_toolkit/AGENT.md`、`CONTRACT.md` 与 `GUIDE.md`，使用 `tools/theme.py catalog` 查询本次涉及的输出。最小起点在 starter，完整样板在 standard。

继承本对话已确认的风格、内容与授权；业务含义不清时问我，普通实现自行推进。默认报告要有经过设计的阅读节奏，其余模块放编辑器选择。按每项数据含义选适合手机的图形，娱乐性和可读性兼顾；精确值可通过点选查看。

只使用当前 Analysis / Plan / Scene 和 `itemId::outputId`。实例从 payload / inputs 读取，固定组合用 inputs，可替换来源用 accepts，群聊/个人模块显式区分 scope 并共用 Scene 编排，个人版式写入 personalPlan 与 Plan.personal，半屏与三分屏为上下行槽。不要增加旧格式、字段别名、另一套数据拼装或业务重算。保持空值、样本状态、单位、顺序和隐私。

在 `_workshop/<id>` 创作，做出能打开的预览 HTML 和可上传的站点 ZIP（单文件≤25 MB、展开总和≤100 MB），运行检查、覆盖报告、全部模块浏览器验证，并实际点按关键交互。看过手机与桌面截图后修正再发布。在忽略目录保存真实数据测试结果，交付时说明默认内容、可选能力、已验证事项和实际限制。遵守我对本机发布、提交与远端推送的授权。
