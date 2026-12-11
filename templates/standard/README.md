# 群聊纪事

`manifest.json` 声明默认群聊与个人版式、具名输出绑定、素材及 AI 槽位。统一 Scene 编排器根据成员和数据资格决定实际显示的页面。

## 运行文件

| 文件 | 用途 |
| --- | --- |
| `recap.js`、`recap.css`、`recap-scenes.css` | 群聊叙事、数据总览、交互与详情 |
| `personal.js`、`personal-recap.js` 及样式 | 个人阅读入口、成员切换与个人构图 |
| `recap-motion.js` | 相邻页面的共享元素过渡，遵循减少动画偏好 |
| `recap-poster.js` 及样式 | 群聊和个人 PNG 海报，正式站点可带群聊报告入口二维码 |
| `renderers.js`、`adaptations.js`、`stories.js`、`charts.js` | Scene、整屏／半屏／三分屏与离线图表适配 |
| [`../_shared/assets/qq-faces/`](../_shared/assets/qq-faces/) | QQ 自带表情与资源声明 |
| [`../_shared/assets/wechat-faces/`](../_shared/assets/wechat-faces/) | 微信自带表情与资源声明 |

## 默认报告的章节

群聊默认版式按五组阅读，配图、互动和例句随数据来源与隐私变化。模块是否出现由编排器根据数据资格决定。

| 章节 | 当前顺序 |
| --- | --- |
| 开场与表达 | 封面、消息总量、多位发言成员、常用表情包、词云、表情包使用库存、复读现场 |
| 名字与习惯 | 曾用名字、成员表达习惯、发言时段、常见梗、互动动作、逐日热度、群聊行为字母卡、新成员 |
| 对话与记录 | 互动搭档、话题突增、数字表达、回复关系、消息长度、表情包先后使用、分享来源、常用表情、长消息、隔了很久的引用、合并转发 |
| 更多数据 | 语言与发言习惯、互动、表情包和分享三组数据总览 |
| Recap | 用已有消息量、词语、表情包和表达等读数收尾 |

个人版式依次是行为名片、常用图片、词语与表达、发言时段、互动对象、消息长度、复读、聊天纪录、补充数据和收尾。缺少行为字母时，名片仍可展示发言读数。图片、表达、互动、复读和纪录等页按该成员的有效输入取舍。主题设计和编辑时使用清单中的群聊 `defaultPlan`、个人 `personalPlan` 和模块输入作为准据。[版式清单](manifest.json) · [统计口径](../../docs/ANALYSIS_CATALOG.md)

## 数据与交互

- 排行榜保留原名次与并列，舞台高度服务构图，精确值单独标注。
- 群聊与个人版式沿用已发布的读数，包括样本不足和有效零值。阅读页提供成员选择和返回，关闭分享中的个人入口也会移除个人阅读数据和海报入口。
- 群聊行为字母卡展示互动与长消息、视觉资源与活跃日两组象限，个人名片使用相同的群内分界和字母。选中头像可看成员读数，图例提供各维度释义。[行为字母卡的统计口径](../../docs/ANALYSIS_CATALOG.md#item-play-mbti)
- 已确认的新群友以入群证据计数，重复入群按成员去重；合并转发分别展示份数和已知内含消息。媒体缺失时保留统计和占位。词语、表达与复读的页面沿用各自的计数口径。
- AI 短评使用清单的主题语气和逐屏任务。海报只复用当前成员已采用且仍有效的收尾短评。开启内容联动时可从预览确认将发送的节选或图片。[主题 AI 契约](../_toolkit/AI.md) · [费用与数据](../../docs/AI-COST.md)

## 验证

```powershell
python tools/theme.py check standard
python tools/theme.py coverage standard --require-all
python tools/theme.py verify standard --editor --scope group
python tools/theme.py verify standard --editor --scope person
python tools/check_standard_interactions.py
python tools/check_site.py
```

核对两种阅读视角、隐私后的入口、长文本、缺图、成员选择、前后翻页、减少动画和 PNG 下载。真实分析、样本及截图放在本地忽略目录。[主题契约](../_toolkit/CONTRACT.md) · [群员选择与 PNG 海报](../_toolkit/READER-UI.md) · [QQ 表情素材声明](../_shared/assets/qq-faces/NOTICE.md) · [微信表情素材声明](../_shared/assets/wechat-faces/NOTICE.md)
