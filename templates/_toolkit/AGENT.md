# 模板创作流程

先读 [GUIDE.md](GUIDE.md) 与 [架构文档](../../../docs/ARCHITECTURE.md)，实现参考 `../ring/`。清单、Plan 和 Scene 只使用当前契约。

1. 用 `python tools/theme.py refs <id>` 建参考目录，整理用户提供的图片、文案与目标读者。参考原稿保持原样。
2. 参考 [QUESTIONING.md](QUESTIONING.md) 澄清内容重点、视觉方向、阅读节奏及设备。尊重用户已明确授权的选择，不重复提问。
3. 在工作区输出可看的视觉方案，使用真实合成数据；记录决策与约束。需要用户选择时先给可比较的成品预览。
4. 用 `python tools/theme.py new <id>` 建骨架，或 `--from ring` 从现有实现开始；清单 id 与目录名一致。
5. 在 `templates/_workshop/<id>/` 写 HTML、样式、渲染器和资源。数据固定绑定用 inputs，可替换绑定用 accepts，槽位用 slots。所有引用都指定具名输出。
6. 用 `python tools/theme.py check <id>` 检查，再用 render/shoot 生成 HTML 与截图。检查空槽、缺数据、长昵称、原文转义、手机和电脑尺寸。
7. 在 `.devlog/DECISIONS.md`、`.devlog/ROUNDS.md` 记录最终决策与验证结果；不要把实现细节放进用户报告。
8. 通过检查后用 `python tools/theme.py publish <id>` 发布正式模板。发布工具只复制入口和资源声明的文件，草稿与参考不进入运行时。

一般模板创作不修改 `_shared` 和 `_toolkit`；应用维护与契约变更需要同步这些资源时，按当前任务授权进行。不要为模板保留旧数据读取器，也不要扫描原始导出重算。
