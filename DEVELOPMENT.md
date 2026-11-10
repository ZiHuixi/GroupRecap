# 开发说明

程序只维护一套当前数据契约，不导入或转换已停用的报告格式。结构不符合当前声明的数据需要用原始聊天导出重新分析。

## 当前数据流

`QCE 导出 → ingest → measure → Analysis → view → compose → Scene → deliver → HTML`

- `declare` 声明分析项、具名输出、参数和依赖。当前有 207 项分析，165 项有个人输出。
- `analyses/<analysisId>.json` 是唯一事实文件。参数按项保存，消息范围和成员筛选由整份报告统一设置。
- `view` 直接从事实生成榜单、名单、个人卡；没有报告、候选、台账和个人切片的第二份存储。
- `plans/<analysisId>.json` 保存用户版面，使用 `theme / mode / items / overrides`。
- 数据源写成 `itemId::outputId`，例如 `msg.count::main`；不猜测省略的输出名。
- 模板通过 `inputs / accepts / slots` 声明能力，使用 `tier / data / options`，不声明模块类型。
- 重新分析生成新的分析标识，成功后才切换页面；计算修订和输入签名用于防止错误复用。
- 头像独立存储并受分析隐私设置约束，交付 HTML 时内联。
- 本机数据库仅保存设置、词典、私有配置、原始输入引用和导出记录。

## 启动与验证

```powershell
npm --prefix web install
npm --prefix web run build
python -m app.main
```

开发前端可用 `npm --prefix web run dev`，同时启动后端。后端提供构建后的工作台，离线报告由模板生成。

```powershell
python -m pytest -ra
npm --prefix web run build
npm --prefix web test
python tools/check_theme.py
python tools/preview.py --analysis templates/_toolkit/dataset/analysis.json
```

主要接口位于 `/api/analysis`，包括上传、任务状态、重新分析、视图、版面、资源和导出；模板、设置和应用控制有各自入口。个人卡统一通过 `/api/analysis/{id}/members/{address}` 读取，QQ 号查找通过同目录的 `lookup` 完成。

## 已确认的业务口径

- 每个分析项独立调整算法和预处理参数；报告的消息范围、成员与机器人筛选统一设置。
- 词云和热词明细使用同一套质量筛选；原消息与剔除复读的词表分别作为具名输出。
- 活跃跨度与沉默时长按互不重叠的自然日区间分桶。
- 表情分时、分月、星期、热力和逐日丝带统一累计四类表情，全群与个人口径相同。
- 名单只保留报告范围内参与的成员，明确排除的成员不会通过互动关系重新进入。
- 期间对半比较使用“前半段 vs 后半段”。月环比使用相邻自然月；首月是否纳入由起始日期阈值控制，不推断导出是否完整。

## 后续工作

先用实际数据评估实验性分析项的可解释性、样本门槛和性能，再决定保留哪些分析。报告入口、编辑器交互与功能完善另行推进。

## 主题开发

默认主题为 `standard`，提供逐输出适配与离线交互图表。主题作者与 agent 从 [开发套件](templates/_toolkit/README.md) 开始；当前契约和脚手架随仓库提供。运行 `python tools/theme.py coverage standard --require-all` 核对绑定，`verify standard --all-modules` 检查全部模块的手机与桌面运行情况。真实分析与报告只放忽略目录。
