# 分析项目录

当前注册表包含 **24 个域、162 个分析项、226 个具名输出**。每项说明统计方法和输出形态。「按成员」表示结果以成员为统计对象，可以用于群聊排行或个人回顾。

消息日期按北京时间理解。报告范围、来源字段、样本、主题和分享隐私共同决定实际展示。解读结果时请区分有效的零值、样本不足、未计算和不适用。[项目流程与架构](ANALYSIS_ARCHITECTURE.md)

## 按域查找

| 分析域 | 项数 |
| --- | ---: |
| [群级元信息](#domain-group) · `group` | 7 |
| [时间作息](#domain-time) · `time` | 9 |
| [消息行为](#domain-msg) · `msg` | 13 |
| [社交网络](#domain-social) · `social` | 18 |
| [关系情感](#domain-rel) · `rel` | 8 |
| [语言文本](#domain-word) · `word` | 9 |
| [话题语义](#domain-topic) · `topic` | 7 |
| [媒体文件](#domain-media) · `media` | 12 |
| [分享内容](#domain-share) · `share` | 3 |
| [表情总览](#domain-emote) · `emote` | 7 |
| [自带表情](#domain-face) · `face` | 2 |
| [商城表情](#domain-market) · `market` | 1 |
| [表情包](#domain-pack) · `pack` | 10 |
| [Unicode 表情](#domain-emoji) · `emoji` | 3 |
| [梗文化](#domain-meme) · `meme` | 9 |
| [行为画像](#domain-person) · `person` | 4 |
| [生命周期](#domain-life) · `life` | 9 |
| [极端纪录](#domain-rec) · `rec` | 8 |
| [对比排名](#domain-cmp) · `cmp` | 5 |
| [可玩性](#domain-play) · `play` | 4 |
| [结构统计](#domain-struct) · `struct` | 1 |
| [群史考古](#domain-hist) · `hist` | 3 |
| [跨维度](#domain-cross) · `cross` | 4 |
| [数据质量](#domain-qa) · `qa` | 6 |

<a name="domain-group"></a>

## 群级元信息 · group

交代群身份、统计范围与整体体量，并记录输入筛选、身份归并和数据提示。发言人数按报告范围计算，成员总数取决于采集来源。

<a name="item-group-profile"></a>

### 群身份 · `group.profile`

读取导出 chatInfo 的群名/群号、导出工具/版本/时间。发言人数取统计成员数。成员总数优先 memberCount，否则读取器回退到 statistics.senders 数量，因此覆盖率并不总可靠。

输出为 `main`（群聊 · 信息与诊断）。

<a name="item-group-span"></a>

### 时间跨度 · `group.span`

对过滤后有发言的自然日去重：跨度=末日−首日+1。沉默日=跨度−活跃日。最长沉默=相邻活跃日差−1的最大值。

输出为 `main`（群聊 · 信息与诊断）。

<a name="item-group-volume"></a>

### 体量 · `group.volume`

对过滤后消息计条数、正文字符总数、参与人数。日均=总条数÷有发言日数，人均=总条数÷参与人数，平均每条=字符数÷所有消息数。

输出为 `main`（群聊 · 信息与诊断）。

<a name="item-group-filter"></a>

### 剔除明细 · `group.filter`

读取输入筛选统计：保留率=kept÷totalInput。逐原因列 dropped，并列出检测出的机器人。不是重新从报告展示数据推算。

输出为 `main`（群聊 · 信息与诊断）。

<a name="item-group-identity"></a>

### 身份合并 · `group.identity`

读取身份归并索引中的成员数、多名片身份数、合并数、改昵称数、名字回填条数、缺账号/完全无身份条数。

输出为 `main`（群聊 · 信息与诊断）。

<a name="item-group-resources"></a>

### 资源体积 · `group.resources`

按类型累计资源出现次数与声明字节数，已有输入文件大小时一并显示。每次发送都计入总量，读数表示聊天中的资源使用量。

输出为 `main`（群聊 · 信息与诊断）。

<a name="item-group-notices"></a>

### 分析提示 · `group.notices`

整份导出扫描已知字段质量规则，再将缺失、解析失败、零时长等诊断投影到报告。未命中只能称未发现已知缺陷，不能证明数据完整。

输出为 `main`（群聊 · 信息与诊断）。

<a name="domain-time"></a>

## 时间作息 · time

按北京时间观察发言节奏。日期、星期和小时分布反映消息记录，作息标签描述发言时段。

<a name="item-time-rhythm"></a>

### 昼夜节律指纹 · `time.rhythm`

个人24小时发言向量归一化，与人工给定的晨型/夜型/双峰/全天/脉冲五条原型求余弦相似度。取最高相似度及标签，不是聚类或睡眠检测。

五种类型来自人工原型，不是学习出的分类，也不代表真实睡眠或人格。

输出为 `main`（按成员 · 排行）。

<a name="item-time-night"></a>

### 深夜份额 · `time.night`

将个人在设定深夜区间内的消息数除以个人总消息数，区间可以跨午夜，包含起点且不含终点。读数可用于夜间发言排行和个人对照。

这是发消息的时间分布，不能证明睡眠时长。

输出为 `main`（按成员 · 排行）。

<a name="item-time-weekend"></a>

### 周末偏移 · `time.weekend`

个人周六日消息占比−全群周六日消息占比。标签按个人份额>40%为周末型、<20%为工作日型，其余均衡。没有比较两套小时作息。

没有按周末和平日的天数归一化，不代表每天的聊天强度。

输出为 `main`（按成员 · 排行）。

<a name="item-time-golden"></a>

### 黄金 15 分钟 · `time.golden`

滑动半开分钟窗口[start,start+15)，按条数降序、时间升序贪心取最多10个互不重叠窗口，附3条摘录。不是最优窗口集合。

分钟桶采用终点不含的十五分钟区间，不推断消息意义。

输出为 `main`（群聊 · 纪录）、`personal`（按成员 · 个人读数）。

<a name="item-time-lunch"></a>

### 午休塌陷 · `time.lunch`

午间均量=(12点量+13点量)÷2。邻近均量=(10/11/14/15点量)÷4。v=午间÷邻近。<0.95标低谷，>1.05标高峰，其余持平。

这是发消息量的对照，不能据此证明是否午休。

输出为 `main`（群聊 · 汇总）。

<a name="item-time-hour"></a>

### 24 小时分布 · `time.hour`

按北京时间将消息放入 24 个自然小时桶，计算全群和个人的消息量。全群各桶还附图片数、四类表情次数、活跃成员和消息类型，小时均量以消息条数为主。

输出为 `main`（群聊 · 分布）、`personal`（按成员 · 个人读数）。

<a name="item-time-weekday"></a>

### 7 星期分布 · `time.weekday`

将所选范围内全群和个人的消息按周一至周日归入七个桶。结果是各星期几的累计次数，计算每日平均时需要各星期几分别出现的天数。

条数尚未按各星期在报告内的出现天数归一化。

输出为 `main`（群聊 · 分布）、`personal`（按成员 · 个人读数）。

<a name="item-time-month"></a>

### 月度分布 · `time.month`

按自然年月分别统计群聊和个人消息数，补齐首末观测月之间的空月。相邻自然月可查看环比。首月起始日晚于门槛时不参与比较，默认门槛为 10 日。零基线和样本不足有单独状态。

只表示所选导出范围，不等于完整自然月。

输出为 `main`（群聊 · 分布）、`personal`（按成员 · 个人读数）。

<a name="item-time-early"></a>

### 清晨份额 · `time.early`

取北京时间 05:00 至 08:00（不含 08:00）的个人消息数，除以个人总消息数。结果用于比较清晨发言份额。

早上发言不能证明早起，也不能推断职业。

输出为 `main`（按成员 · 排行）。

<a name="domain-msg"></a>

## 消息行为 · msg

从消息条数、字数、连续发送及等待间隔观察发言方式。每项采用相应的消息或正文样本。

<a name="item-msg-latency"></a>

### 等到引用的时间 · `msg.latency`

引用回复与可定位原消息的时间差，仅取0–24小时，按原消息作者归类取中位数。不是回复者反应速度。

输出为 `main`（按成员 · 排行）。

<a name="item-msg-deadair"></a>

### 冷场制造者 · `msg.deadAir`

发言至第一条他人消息的超时比例，末尾观察不足的事件排除。另累计超时相邻间隔作为不重叠沉默时长，前一发言者仅作索引，不作因果归因。

输出为 `main`（按成员 · 排行）。

<a name="item-msg-flood"></a>

### 最长连续发言 · `msg.flood`

同人连续发送、相邻≤阈值(默认60秒)、长度≥5条为事件。按最长段排序，同时输出总条数/段数及最长段摘录。

输出为 `main`（按成员 · 排行）。

<a name="item-msg-longpost"></a>

### 长文轰炸 · `msg.longPost`

按人累计正文长度达到长文最少字数的消息数，输出次数。文字长度来自 text 元素正文，不含媒体占位符。

输出为 `main`（按成员 · 排行）。

<a name="item-msg-short"></a>

### 极短回复率 · `msg.short`

仅统计非空正文。短句率=长度≤阈值的正文条数/非空正文条数，样本门槛也用文本条数。

输出为 `main`（按成员 · 排行）。

<a name="item-msg-punct"></a>

### 标点密度 · `msg.punct`

对实际文本消息逐条统计标点，并按对应发送者归属。空正文不会使文本下标与消息身份错位。标点率的分子为标点数、分母为正文字符数。

输出为 `main`（按成员 · 排行）。

<a name="item-msg-typing"></a>

### 连着聊的间隔 · `msg.typing`

本人相邻两次发言间隔在0–60秒内的算术平均。中间可以有别人发言，不是打字/回复速度。

输出为 `main`（按成员 · 排行）。

<a name="item-msg-particle"></a>

### 句尾语气词 · `msg.particle`

正文去尾部标点后，检查是否以给定语气词结尾。个人v=命中条数÷个人消息数，并给出最常用尾词。

输出为 `main`（群聊 · 词云）。

<a name="item-msg-count"></a>

### 按消息条数 · `msg.count`

按稳定成员标识累计过滤后消息条数。完整成员格包括零值，不把只有事件端点的成员当未导入。

输出为 `main`（按成员 · 排行）。

<a name="item-msg-chars"></a>

### 按文本字数 · `msg.chars`

按人累加归一化正文的 Unicode 码点数，含标点和正文内的完整链接。QQ 只拼接 text 元素，图片、@ 占位符、引用原文和转发包内原文不计入字数。

输出为 `main`（按成员 · 排行）。

<a name="item-msg-avgchars"></a>

### 按平均每条字数 · `msg.avgChars`

用个人正文字符总数除以个人所有消息条数，图片等无正文消息也计入分母。群聊和个人还保留消息长度分桶，包括零字和不同长度档。

输出为 `main`（按成员 · 排行）。

<a name="item-msg-recall"></a>

### 按撤回次数 · `msg.recall`

扫描报告时间/成员范围内的scoped消息：is_system且system_subtype=1，或is_recalled=True便计撤回，按可解析发送者累计。只反映导出可见的撤回，不是从正常消息缺号推断。

仅描述报告观测范围，不推断动机或因果。

输出为 `main`（按成员 · 排行）。

<a name="item-msg-lengthhour"></a>

### 每小时句长 · `msg.lengthHour`

东八区24个自然小时内，消息字数的算术平均。无正文媒体计0字，无样本小时不编造0均长。

输出为 `main`（群聊 · 分布）、`personal`（按成员 · 个人读数）。

<a name="domain-social"></a>

## 社交网络 · social

用可解析的 @、引用回复、合并转发与互动事件描述成员之间的往来。计数、方向和对象都有各自的读数。

<a name="item-social-pagerank"></a>

### @ 网络中心性 · `social.pagerank`

在有向@网络按边次数加权做固定轮数PageRank，初始1/节点数，阻尼由参数给定。当前没有完整重分配悬挂节点质量，不是标准库精确版。

输出为 `main`（按成员 · 排行）。

<a name="item-social-focus"></a>

### 互动专注度 · `social.focus`

合并本人发给他人的 @ 和引用回复，同一条消息对同一人只计一次。发言达标且至少发起 3 次互动才参与。用发给互动最多对象的次数除以本人发起的总次数（x.contacts）。

输出为 `main`（按成员 · 排行）。

<a name="item-social-cited"></a>

### 被引用频次 · `social.cited`

被引用次数÷发言条数×100，单位为次/百条。例如发言 10 条，被引用 15 次，折合每百条被引用 150 次。

同一条可被多次引用，每百条的被引用次数可以超过 100。

输出为 `main`（按成员 · 排行）。

<a name="item-social-triad"></a>

### 三元环 · `social.triad`

在无向互动图上数闭合三角形：主读数保留每个闭环的3个顶点参与数，另提供独立闭环数。不是三人关系亲密度或实际会话分组。

输出为 `main`（群聊 · 汇总）。

<a name="item-social-forward"></a>

### 搬运工 · `social.forward`

按人累计合并转发消息/元素数量。转发包内包含多少条另有字段，不能当成原创消息量。

输出为 `main`（按成员 · 排行）、`summary`（群聊 · 汇总）。

<a name="item-social-replysent"></a>

### 按回复条数 · `social.replySent`

按发送者累计带引用回复的消息数，非语义“回复”检测。没点引用的自然接话不会计入。

输出为 `main`（按成员 · 排行）。

<a name="item-social-replyrecv"></a>

### 按被回复次数 · `social.replyRecv`

将可解析引用的目标归到其作者，累计被引用次数。同一原消息被多人引用分别计数。

输出为 `main`（按成员 · 排行）。

<a name="item-social-atsent"></a>

### 按发出 @ 次数 · `social.atSent`

按发送者累计@动作，排除@全体并按身份索引解析目标。一条消息@多人可贡献多次。

输出为 `main`（按成员 · 排行）。

<a name="item-social-atrecv"></a>

### 按被 @ 次数 · `social.atRecv`

按接收者累计能解析到自己的@动作。与消息条数不同，需有可解析目标身份。

输出为 `main`（按成员 · 排行）。

<a name="item-social-linkcount"></a>

### 按带链接消息数 · `social.linkCount`

按人累计正文带链接标记的消息数。同条多个URL只计一条，不等于资源/卡片URL域名计数。

输出为 `main`（按成员 · 排行）。

<a name="item-social-interactsent"></a>

### 按发出互动次数 · `social.interactSent`

从可见系统互动事件解析发起者和受者，按发起者累计拍戳等次数。事件统计不受普通系统消息剔除方式简单等同。

输出为 `main`（按成员 · 排行）。

<a name="item-social-interactrecv"></a>

### 按被互动次数 · `social.interactRecv`

同一互动事件按受者累计次数。无法解析动作端点的事件不建立可靠个人计数。

输出为 `main`（按成员 · 排行）。

<a name="item-social-balance"></a>

### 双向对等度 · `social.balance`

合并 @ 和引用回复，同一消息对同一人只计一次。双方各发起至少 2 次且较少一方达到另一方的 80% 才计入。群级按合计次数排列，比例在 x.balance。个人取比例最高的达标搭档，并列取总量最大，个人 v 为 0–1 比例。

输出为 `main`（群聊 · 配对）、`personal`（按成员 · 个人读数）。

<a name="item-social-repeatfaction"></a>

### 复读派系 · `social.repeatFaction`

每个复读事件内的同一成员只计一次。任意两名不同成员在同一事件中出现，给该成员对加一次共同参与。配对读数用于查看经常在同一段复读中出现的人。

共同复读不能证明私交。

输出为 `main`（群聊 · 配对）、`personal`（按成员 · 个人读数）。

<a name="item-social-at"></a>

### @ 有向图 · `social.at`

按发送者→被@者累计有向边权，输出成员节点与边。多次同方向合并，不做语义关系判断。

输出为 `main`（群聊 · 网络）。

<a name="item-social-reply"></a>

### 回复网络 · `social.reply`

按引用发送者→目标作者累计有向边权，输出引用网络。找不到目标的引用会影响覆盖。

输出为 `main`（群聊 · 网络）。

<a name="item-social-interactverbs"></a>

### 互动动词分布 · `social.interactVerbs`

可见互动事件按动作动词分组计数，例如拍/戳/踢。个人取最多的动作及次数。

输出为 `main`（群聊 · 分布）、`personal`（按成员 · 个人读数）。

<a name="item-social-isolated"></a>

### 孤立者 · `social.isolated`

@与引用回复合成无向邻接，度数为不同对象数，双向同对象只计1。群页展示最低度人数与实例。

输出为 `main`（按成员 · 排行）。

<a name="domain-rel"></a>

## 关系情感 · rel

从具体互动事件看搭档、集中程度、方向差和后续发言。结果适用于报告范围内可观测的互动。

<a name="item-rel-ignored"></a>

### 被点名后没开口 · `rel.ignored`

按被@者统计窗口内未开口比例。导出末尾覆盖不足观察窗口的事件排除，不推断看见或故意无视。

输出为 `main`（按成员 · 排行）。

<a name="item-rel-chain"></a>

### 追着回复 · `rel.chain`

连续两次引用回复的发送者及目标均相同，后一次计1。附主要追着回复的对象和次数，非回复消息不重置引用序列。

输出为 `main`（按成员 · 排行）。

<a name="item-rel-selfreply"></a>

### 自回复 · `rel.selfReply`

引用中的sender_uin解析为本人时计数。当前不对缺sender_uin但可用message_id的自引用补判。

输出为 `main`（按成员 · 排行）。

<a name="item-rel-pet"></a>

### 被点名与互动的份额 · `rel.pet`

个人v=(收到@次数+收到拍戳等动作次数)÷个人发言量。不是单纯次数榜，不足发言门槛不比较，不能推断群宠/群欺。

输出为 `main`（按成员 · 排行）。

<a name="item-rel-replytendency"></a>

### 回复占比 · `rel.replyTendency`

个人引用回复发送数÷个人总消息数，达到最少发言量才参与。没有比较熟人/陌生人。

输出为 `main`（按成员 · 排行）。

<a name="item-rel-closest"></a>

### 互动最多的组合 · `rel.closest`

合并 @ 和引用回复，同一消息对同一人只计一次。按两人合计次数排列，包含单向互动。群级 forward、backward 分别记录从 a 到 b、从 b 到 a 的次数。个人取合计次数最高的对象，sent、received 分列本人发出、收到的次数。

输出为 `main`（群聊 · 配对）、`personal`（按成员 · 个人读数）。

<a name="item-rel-onearrow"></a>

### 互动方向差 · `rel.oneArrow`

合并 @ 和引用回复，同一消息对同一人只计一次。主向n达到minimum且n≥factor×反向back。评分=(n−back)×n/(n+back)，附原次数和方向份额，不解释为人际感情。

输出为 `main`（群聊 · 配对）、`personal`（按成员 · 个人读数）。

<a name="item-rel-interact"></a>

### 最常互动的搭档 · `rel.interact`

系统互动事件的发起→受者按无向配对双向合计。个人取与自己互动次数最多的搭档。

输出为 `main`（群聊 · 配对）、`personal`（按成员 · 个人读数）。

<a name="domain-word"></a>

## 语言文本 · word

通过分词、词频和文字规则观察用词与写法。词云和校对入口沿用各项的质量筛选与样本要求。

<a name="item-word-density"></a>

### 分词率实验 · `word.density`

个人分词命中的词条数除以本人文本消息数。一条消息可以命中多个词，数值可以大于1。它表示词条密度，不代表语言能力。

输出为 `main`（按成员 · 排行）。

<a name="item-word-repeatinmsg"></a>

### 单条内词重复 · `word.repeatInMsg`

每条分词后计各词次数，若某非标点词次数≥阈值，该消息给发送者+1。输出符合条件的消息条数，不是重复词的总次数。

输出为 `main`（按成员 · 排行）。

<a name="item-word-punctonly"></a>

### 纯标点消息 · `word.punctOnly`

去首尾空白后只剩预设标点和空白的消息给作者+1。按最少发言量门槛输出次数。

输出为 `main`（按成员 · 排行）。

<a name="item-word-cloud"></a>

### 关键词云 · `word.cloud`

基础分词后用频次、PMI 和邻接熵发现候选词。重复出现的片段可用更低频但结合紧密、上下文多样的完整词复原。新词候选的起止位置不能落在连续的英文字母和数字内部。重叠候选综合频次、长度和结合强度选取，同一原文位置只归入一个词。通过垃圾词、单字独立性和长度等质量筛选后，最多保留 topWords.keep。可选dedup输出先走复读折叠，词频v是次数。

输出为 `main`（群聊 · 词云）、`dedup`（群聊 · 词云）。

<a name="item-word-abbrev"></a>

### 缩写候选 · `word.abbrev`

过滤URL/路径和常见英文后，取2–10个全大写字母的缩写候选。不自动认定为黑话。

输出为 `main`（群聊 · 词云）。

<a name="item-word-habit"></a>

### 常用与特色词 · `word.habit`

按与群词云一致的最终分词计数。质量合格的2–16字词在本人消息中至少出现3次且跨2天。评分=sqrt(次数)×log1p(上限30的平滑个人/全群频率比)。

输出为 `main`（按成员 · 个人读数）。

<a name="item-word-punctpersona"></a>

### 标点人格 · `word.punctPersona`

构造个人17种标点每千字频率向量，固定初始化k-means分组，再按组特征给标签。v为类别编号，0是有效分类而非零行为。

输出为 `main`（按成员 · 个人读数）。

<a name="item-word-pairs"></a>

### 拼词建议 · `word.pairs`

先按标点切子句，枚举子句内相邻token对a/b。PMI=log2(对频次×相邻对总数÷[a在左位次数×b在右位次数])，同时求左右邻接熵−Σp·log2p，依频次/PMI/熵/长度/词典及功能词条件产拼词候选。群级v为候选频次，x仅写a/b/ab/PMI/评分，邻接熵未写入最终格。个人v为自己正文命中过的候选种数，非总命中次数。

输出为 `main`（群聊 · 配对）、`personal`（按成员 · 个人读数）。

<a name="item-word-kaomoji"></a>

### 颜文字 · `word.kaomoji`

每条正文正则查括号片段，限制内部长度、排除汉字及字母数字等。命中颜文字计频，不是完整Unicode颜文字标准识别。

输出为 `main`（群聊 · 词云）。

<a name="domain-topic"></a>

## 话题语义 · topic

按词语共现、时间突增、问句规则与分享来源观察话题线索。结论受词表、时间范围和输入字段影响。

<a name="item-topic-surge"></a>

### 话题突增 · `topic.surge`

按最终分词统计每天出现的次数，同一条消息中重复出现也逐次计数。日均包含统计区间内出现次数为零的日期。z=(峰值−日均)/总体标准差。群级套用总量和z门槛。个人按自身活跃起止和峰值门槛取最大z，z在12位小数内相同则优先峰值高、词典序小的词。

输出为 `main`（群聊 · 纪录）、`personal`（按成员 · 个人读数）。

<a name="item-topic-question"></a>

### 提问密度 · `topic.question`

按问号或预设句首/句尾疑问词规则识别疑似问句，按作者计数和样本门槛。没有语义模型。

输出为 `main`（按成员 · 排行）。

<a name="item-topic-answerrate"></a>

### 问句后续互动率 · `topic.answerRate`

问号/疑问词规则识别问句。其后10分钟内出现第一条其他成员消息即算被回答，不要求引用或语义相关。群级v=被回答问句数÷问句数×100，detail给两项计数及首次后继中位秒数。没有个人投影。

输出为 `main`（群聊 · 汇总）。

<a name="item-topic-proper"></a>

### 高频未登录词 · `topic.proper`

读取高频未登录词候选，按词典不包含及频率等门槛筛选并计频。不知道是不是人名、专名或群梗。

输出为 `main`（群聊 · 词云）。

<a name="item-topic-cooccur"></a>

### 词共现绑定 · `topic.cooccur`

限制高频前N词，每条消息按词集合两两计共现。达到共同出现次数后v=log2(共现次数×合格消息数÷左右词各自计数)，x保留次数。是PMI式指标。

输出为 `main`（群聊 · 配对）、`personal`（按成员 · 个人读数）。

<a name="item-topic-migration"></a>

### 话题迁移 · `topic.migration`

各月取频次最高的前N词，频次并列按词典序。相邻有词月份比较Jaccard交集/并集，并保留共有、新增和退出词。该项不是自然月环比。

输出为 `main`（群聊 · 对照）、`personal`（按成员 · 个人读数）。

<a name="item-topic-linktype"></a>

### 链接内容类型 · `topic.linkType`

提取卡片URL和资源URL，按域名子串匹配视频/代码/文章等类别，其他归其他。群级按类计次数，个人取最多类。

输出为 `main`（群聊 · 分布）、`personal`（按成员 · 个人读数）。

<a name="domain-media"></a>

## 媒体文件 · media

按图片、语音、通话、文件、链接和分享卡片统计出现次数、时长、来源与体积。体积和时长读数以资源自带的元数据为基础。

<a name="item-media-hotimage"></a>

### 全群最热图片 · `media.hotImage`

遍历kind=image且有MD5的资源，按MD5计发送次数，群级只列重复发送的图并附最常发者。个人取自己发最多的MD5。

群级展示至少出现两次的图片，个人保留自己的最常用。

输出为 `main`（群聊 · 排行）、`personal`（按成员 · 个人读数）。

<a name="item-media-space"></a>

### 空间账单 · `media.space`

按人和类型累加每次发送的已知资源字节数。视图按 1024 进位显示体积。旧分析若含未知大小占位值，隐藏受影响的成员统计并提示重新分析。多次发送同一资源重复累计。

仅统计导出提供的体积字段。

输出为 `main`（按成员 · 排行）。

<a name="item-media-cards"></a>

### 卡片来源榜 · `media.cards`

有卡片标题或地址的消息进入卡片统计。已识别的地址按平台汇总，其余保留可解析域名或归为其他。个人结果给出最常见的来源及次数。

平台由域名提示识别，不代表来源应用的精确识别。

输出为 `main`（群聊 · 排行）、`personal`（按成员 · 个人读数）。

<a name="item-media-links"></a>

### 链接域名谱 · `media.links`

从card_url及所有资源url解析域名并累加。未遍历普通正文的每个URL，所以不能泛称全部外链。个人取最多域名。

同一消息的多个链接分别计数，不是唯一消息数。

输出为 `main`（群聊 · 排行）、`personal`（按成员 · 个人读数）。

<a name="item-media-dedup"></a>

### 图片去重账本 · `media.dedup`

image总发送次数−非空MD5种数=重复量，重复率=重复量÷总发送数。缺MD5也会进入总量但不进种数，因此可能高估重复。

沿用图片总数减已知 MD5 种数口径。缺 MD5 时不能当作真实重复率。

输出为 `main`（群聊 · 汇总）。

<a name="item-media-imagecount"></a>

### 按图片张数 · `media.imageCount`

按个人bucket.images累计普通图片数（贴纸另计）。附注的资源图片总数可能包含其他image子类型，需区分。

个人普通图片计数和全群 image 资源总数范围不同，保留原口径。

输出为 `main`（按成员 · 排行）。

<a name="item-media-filesize"></a>

### 按单文件体积 · `media.fileSize`

遍历有有效体积的文件，每人取最大的单文件字节数和名字。排除 QQ 未知体积占位值。

只取体积已知的文件。QQ 未知体积占位值仍计入文件条数。

输出为 `main`（按成员 · 排行）。

<a name="item-media-spacetrend"></a>

### 每月上传体积 · `media.spaceTrend`

按消息所属YYYY-MM累计正size资源字节，v=字节÷1024²并保留bytes。个人取自己的最大上传月份。

年月不合并，缺资源体积不代表没有分享。

输出为 `main`（群聊 · 时间序列）、`personal`（按成员 · 个人读数）。

<a name="item-media-filetypes"></a>

### 文件类型谱 · `media.fileTypes`

从每个资源filename取扩展名并映射图片/视频/音频/文档/压缩包/代码/其他/无扩展名，按发送次数计数。个人取最高类型。

按文件名推断，不验证实际文件内容。

输出为 `main`（群聊 · 分布）、`personal`（按成员 · 个人读数）。

<a name="item-media-voice"></a>

### 谁最爱发语音 · `media.voice`

按成员累计语音资源发送条数，同时附总时长与平均时长。缺少时长字段的语音仍计入条数、按 0 秒计入时长。

时长取自消息自带字段。字段缺失的语音按 0 秒计，仍计入条数。

输出为 `main`（按成员 · 排行）。

<a name="item-media-voicelength"></a>

### 语音时长 · `media.voiceLength`

按成员累计语音资源总时长（秒），并记录全群单条最长语音及其发送者。缺少有效时长时按 0 秒处理。

只累计已知时长。缺失时长的语音不贡献秒数，条数仍计入平均值分母。

输出为 `main`（按成员 · 排行）。

<a name="item-media-call"></a>

### 群语音与视频通话 · `media.call`

从结构化通话记录统计音视频通话发起次数，并区分语音通话与视频通话类型。

仅统计消息记录中的通话发起记录。

输出为 `main`（按成员 · 排行）。

<a name="domain-share"></a>

## 分享内容 · share

按语义归类统计小程序、视频动态与直播、文章与公众号等结构化分享的来源、次数和参与成员。

<a name="item-share-miniapp"></a>

### 常分享的小程序 · `share.miniApp`

从结构化小程序分享提取应用名称与标题，按小程序聚合分享次数、参与人数及最常分享者。个人输出取最常分享的小程序。

仅统计携带结构化小程序信息的消息。

输出为 `main`（群聊 · 排行）、`personal`（按成员 · 个人读数）。

<a name="item-share-videofeed"></a>

### 视频动态与直播 · `share.videoFeed`

从结构化视频动态与直播分享提取作者名称，按作者聚合分享次数与参与人数，并区分直播记录。个人输出取最常分享的作者。

仅统计携带结构化视频动态信息的消息。

输出为 `main`（群聊 · 排行）、`personal`（按成员 · 个人读数）。

<a name="item-share-article"></a>

### 文章与公众号来源 · `share.article`

从结构化文章与公众号分享提取来源名称与标题，按来源聚合分享次数与参与人数。个人输出取最常分享的文章来源。

仅统计携带结构化文章来源信息的消息。

输出为 `main`（群聊 · 排行）、`personal`（按成员 · 个人读数）。

<a name="domain-emote"></a>

## 表情总览 · emote

把平台自带表情、商城表情、自定义表情包和正文 Unicode emoji 的出现次数汇总，可按时间或成员查看。

<a name="item-emote-overview"></a>

### 表情分类账本 · `emote.overview`

逐消息统计QQ face、market_face、sticker次数，加正文Unicode有效emoji簇个数，累加四类总量/各类使用人数/份额。一条消息可以贡献多类多次。 各类另保留使用人数与参与人数分母。使用次数、成员渗透率为不同读数。

输出为 `main`（群聊 · 汇总）。

<a name="item-emote-count"></a>

### 按表情总数 · `emote.count`

按人累计QQ表情、商城表情、贴纸次数，加有效Unicode emoji簇个数。v是出现次数，不是含表情消息条数。 个人资料另保留四类计数、合计、不同QQ自带表情种数及Unicode字形种数。

输出为 `main`（按成员 · 排行）。

<a name="item-emote-byhour"></a>

### 表情分时 · `emote.byHour`

将每条消息四类表情出现次数之和按小时累加。个人取最多表情的小时及该小时次数。

输出为 `main`（群聊 · 分布）、`personal`（按成员 · 个人读数）。

<a name="item-emote-bymonth"></a>

### 表情分月 · `emote.byMonth`

将四类表情出现次数按YYYY-MM累加。个人取自己最多的月份及次数。

输出为 `main`（群聊 · 分布）、`personal`（按成员 · 个人读数）。

<a name="item-emote-byweek"></a>

### 表情分星期 · `emote.byWeek`

将四类表情出现次数按星期累加。个人取自己最多的星期及次数。

输出为 `main`（群聊 · 分布）、`personal`（按成员 · 个人读数）。

<a name="item-emote-heat"></a>

### 表情热力 · `emote.heat`

将四类表情出现次数按星期×小时组合累计，输出非空热力格。个人取自己的最大格及次数。

输出为 `main`（群聊 · 日历）、`personal`（按成员 · 个人读数）。

<a name="item-emote-ribbon"></a>

### 表情逐日丝带 · `emote.ribbon`

在报告日范围逐日累计四类表情次数，空日补0。个人取自己最高日次数，不是自动输出个人全趋势。

输出为 `main`（群聊 · 时间序列）、`personal`（按成员 · 个人读数）。

<a name="domain-face"></a>

## 自带表情 · face

统计当前数据源平台自带表情的使用次数及常见表情，尽量保留原来的标识和名称。

<a name="item-face-count"></a>

### 按自带表情次数 · `face.count`

按发送者累计平台自带表情元素个数，不混入商城表情和Unicode符号。

输出为 `main`（按成员 · 排行）。

<a name="item-face-top"></a>

### 最常用自带表情 · `face.top`

平台自带表情按可用标识/名称归一后计出现次数，附使用者与对应图集集合。个人取自己最常用的一个表情。

输出为 `main`（群聊 · 排行）、`personal`（按成员 · 个人读数）。

<a name="domain-market"></a>

## 商城表情 · market

单独查看商城表情的发送情况，以消息中识别出的商城表情元素为样本。

<a name="item-market-count"></a>

### 按商城表情次数 · `market.count`

按人累计market_face元素次数，与QQ自带face分开。

输出为 `main`（按成员 · 排行）。

<a name="domain-pack"></a>

## 表情包 · pack

观察自定义表情包的使用、库存和复用。图片身份优先使用 MD5，缺少 MD5 时采用可用的完整地址。

<a name="item-pack-count"></a>

### 按表情包发送次数 · `pack.count`

按成员累计自定义贴纸发送次数。资源须为贴纸图片并有可识别的 MD5 或完整 HTTP(S) 地址，一条消息可以贡献多次发送。

每次资源出现计一次，不等同于含表情包消息数。

输出为 `main`（按成员 · 排行）。

<a name="item-pack-inventory"></a>

### 全群表情包库存 · `pack.inventory`

按图片身份去重统计群内出现过的不同贴纸，同时显示发送次数、使用人数和发过至少两次的图片种数。

按 MD5 去重，缺少标识的图片不计入库存。

输出为 `main`（群聊 · 汇总）。

<a name="item-pack-people"></a>

### 每人库存 · `pack.people`

按成员统计用过的不同贴纸种数。同一图片反复发送仍为一种，结果反映本次群聊中观察到的使用库存。

仅观察到的使用库存，不代表设备收藏。

输出为 `main`（按成员 · 排行）。

<a name="item-pack-top"></a>

### 最热表情包 · `pack.top`

按图片身份累计贴纸发送次数，群聊结果附使用成员数、最早与最晚观测时间和最早观测到的发送者。个人输出给出最常发送的图片，并保留最多 10 个候选。首次观测以本报告范围为准。

图片链接来自导出，可能失效。没有链接时不能凭 MD5 还原图片。

输出为 `main`（群聊 · 排行）、`personal`（按成员 · 个人读数）。

<a name="item-pack-solo"></a>

### 独占表情包 · `pack.solo`

按图片身份统计仅由一名成员使用的贴纸，再给该成员累计这类图片的种数。归属依据本次报告的可观测使用记录。

所选报告范围内独占，不推断图片来源或版权。

输出为 `main`（按成员 · 排行）。

<a name="item-pack-spread"></a>

### 表情包先后使用 · `pack.spread`

对每张可识别的贴纸，从最早发送者追踪第一位不同成员的首次跟用。符合设定时间窗时给这对成员记一张图，并计算跟用延迟中位数。

观察到的先后使用不能证明真实传播或因果关系。

输出为 `main`（群聊 · 配对）、`personal`（按成员 · 个人读数）。

<a name="item-pack-density"></a>

### 表情包密度 · `pack.density`

个人贴纸发送次数除以个人总消息条数，达到消息样本门槛才比较。一条消息可含多张贴纸，因此每条消息平均出现次数可超过 1。

一条消息可以出现多张表情包，比例可能超过 100%。

输出为 `main`（按成员 · 排行）。

<a name="item-pack-favorite"></a>

### 个人最爱一张 · `pack.favorite`

按图片身份统计某位成员使用每张贴纸的次数，取其发得最多的一张，同时给出次数和贴纸种类数。默认展示门槛为 3 次。

门槛只决定默认展示，不改变已计算的次数。

输出为 `main`（按成员 · 个人读数）。

<a name="item-pack-timeline"></a>

### 表情包月趋势 · `pack.timeline`

按自然年月统计贴纸发送次数与首次观测的新图片种数。个人输出给出本人发送次数最高的月份及相应次数。

个人新增指本人用过且全群首次出现于该月的图片。

输出为 `main`（群聊 · 时间序列）、`personal`（按成员 · 个人读数）。

<a name="item-pack-space"></a>

### 表情包体积 · `pack.space`

发送总体积按每次贴纸出现的声明大小累计。去重体积按图片身份分别取已知最大大小后相加，同时给出去重图片的大小分布。体积统计采用来源提供的已知大小。

缺少体积的图片不计入体积分布，不代表零字节。

输出为 `main`（群聊 · 汇总）。

<a name="domain-emoji"></a>

## Unicode 表情 · emoji

按正文 emoji 字形识别与归类，组合字形以簇为单位。分类标签描述可识别的符号。

<a name="item-emoji-count"></a>

### 按 emoji 个数 · `emoji.count`

对正文Unicode emoji分簇并按规则归一，剔除不支持的黑白符号/旗帜等，按人累计有效簇个数，非码点数。

输出为 `main`（按成员 · 排行）。

<a name="item-emoji-top"></a>

### 最常用 emoji · `emoji.top`

对有效Unicode emoji簇归一后计频，附不同使用者。个人取自己最多的字形与次数。

输出为 `main`（群聊 · 排行）、`personal`（按成员 · 个人读数）。

<a name="item-emoji-mood"></a>

### Emoji 字形分类 · `emoji.mood`

查Unicode Emoji16.0官方示意字形分组，未收录字形单列。不再由自建哭笑词表推测人的情绪。

输出为 `main`（群聊 · 分布）、`personal`（按成员 · 个人读数）。

<a name="domain-meme"></a>

## 梗文化 · meme

从连续原文、复读段和数字表达中寻找可回顾的候选。候选命中和复读事件各有计数规则，审核可查看命中的证据。

<a name="item-meme-hot"></a>

### 热门表达 · `meme.hot`

将通过独立支持检查的长、短表达合并，相同文字去重，重叠候选按使用证据保留或抑制。按原文位置核对已采纳的字面变体。对每项至多 4096 条、每条仅一处的长短语窗口，若命中消息与发言人一致、相对位置固定、交错区间逐条还原同一表达且符合长度和中文比例限制，则按连续区间合并。所有命中都能核实为同一种完整消息时，采用该写法作为短句名称。长表达内的短句按片段记录，多种长表达覆盖同一条消息只计一次。短句按剩余独立位置复核支持条件、人数和命中消息数，同条有两种用法时分别记录。位置证据不足时保持原结果。群聊按命中的消息数展示候选，并附使用人数、出现天数、复用轮数和字面变体。个人沿用同一候选的命中证据，给出本人最常用的表达和最多八个高频候选。

输出为 `main`（群聊 · 排行）、`personal`（按成员 · 个人读数）。

<a name="item-meme-repeat"></a>

### 复读榜 · `meme.repeat`

正文去所有空白并casefold，按相同键追踪。相邻同文间隔≤window_seconds、夹杂消息≤max_skipped且长度合格便延续事件，条数达到min_event_count保留，不要求必须多人。群级v为段长度，x含去重参与者/起头者/时间。个人v为自己起头的合格段数。

输出为 `main`（群聊 · 排行）、`personal`（按成员 · 个人读数）。

<a name="item-meme-numeric"></a>

### 纯数字串 · `meme.numeric`

从去除网址的正文提取至少两位的完整连续数字串，同一数字在同一消息中计一次。群级按命中消息数统计，裸发率为正文仅含该数字的消息数除以命中消息数。个人取命中消息最多的候选，例句也按完整数字串匹配。

输出为 `main`（群聊 · 排行）、`personal`（按成员 · 个人读数）。

<a name="item-meme-verdicts"></a>

### 表达使用概况 · `meme.verdicts`

分别统计有多人使用、跨日使用、多轮复用或字面变体的表达种数，每一维达到对应的两人、两天、两轮或两种写法才计入。同一表达可满足多个维度。个人输出是本人命中过的表达种数。

输出为 `main`（群聊 · 排行）、`personal`（按成员 · 个人读数）。

<a name="item-meme-stats"></a>

### 表达候选统计 · `meme.stats`

汇总表达挖掘的输入消息、候选、保留和抑制数量，同时保存候选及其原文使用证据供本机审核。公开展示以汇总诊断为主。

输出为 `main`（群聊 · 信息与诊断）。

<a name="item-meme-repeatfollowers"></a>

### 接着复读的次数 · `meme.repeatFollowers`

本人接着发送一次同文记1，含两条形成的跟随和同人重复。A→B→C→B得B2/C1/A0，不是A被跟随3次。

输出为 `main`（按成员 · 排行）。

<a name="item-meme-repeatinitiators"></a>

### 复读起头段数 · `meme.repeatInitiators`

本人作为达到门槛的复读事件最早发送者，每段计1。附最长起头复读原文，不证明原创身份。

输出为 `main`（按成员 · 排行）。

<a name="item-meme-shortstats"></a>

### 短梗统计 · `meme.shortStats`

直接输出短梗挖掘通道stats的输入、候选、筛选等统计，不是另一套短梗排名。

输出为 `main`（群聊 · 信息与诊断）。

<a name="item-meme-numericstats"></a>

### 数字串统计 · `meme.numericStats`

直接输出数字串通道stats，如输入正文数、命中/保留候选数等，不是新内容发现。

输出为 `main`（群聊 · 信息与诊断）。

<a name="domain-person"></a>

## 行为画像 · person

提供报告成员的名册、别名、头像映射和可比行为读数，让个人页面使用统一的成员身份。

<a name="item-person-roster"></a>

### 成员名册 · `person.roster`

按报告成员输出消息数v，x含文字量、活跃天数、首次日期、名字并集、头衔。用于选成员和核对。

输出为 `main`（按成员 · 个人读数）。

<a name="item-person-twin"></a>

### 聊天行为相似度 · `person.twin`

按参考队列标准化九维行为向量，以欧氏距离求精确最近邻。参考队列按发言量和稳定身份排序。个人邻居覆盖全部达标成员，KD树剪枝与穷举同值，平局按稳定身份取一位，个人结果不要求互为最近。

输出为 `main`（群聊 · 配对）、`personal`（按成员 · 个人读数）。

<a name="item-person-rename"></a>

### 改名史 · `person.rename`

从身份索引取群名片/昵称/备注别名集合，v=非空别名数，x含names。没有顺序和变更日期，不是修改次数。

输出为 `main`（按成员 · 个人读数）。

<a name="item-person-avatar"></a>

### 头像映射 · `person.avatar`

按成员输出头像资源映射/可用性等事实。v=0等可能只是占位，无行为统计意义。

输出为 `main`（按成员 · 个人读数）。

<a name="domain-life"></a>

## 生命周期 · life

从消息日历和入群事件观察活跃范围、参与集中度、沉默与回归。新成员读数取决于能否取得入群证据。

<a name="item-life-newcomers"></a>

### 新面孔 · `life.newcomers`

按结构化入群事件目标身份去重成员，最早可证实入群事件之后统计其消息数与活跃日。无目标身份事件只计入未解析事件数，不推断人数。

入群事件不证明首次入群，缺失事件不以首次发言补齐。

输出为 `main`（群聊 · 汇总）、`people`（按成员 · 排行）。

<a name="item-life-silence"></a>

### 沉默期 · `life.silence`

相邻消息的观测间隔≥阈值，保留最长20段及边界人物/时刻/正文。不累计导出结束后的未知时长。

群级沉默阈值独立。个人间隔不套用群级阈值。

输出为 `main`（群聊 · 纪录）、`personal`（按成员 · 个人读数）。

<a name="item-life-revival"></a>

### 复活事件 · `life.revival`

相邻消息间隔达到设定小时阈值时，将后条作者计为复活发起者并记时长。个人v为此类事件数。 个人长期无发言后回归另用personalReturnCount/returnDays记录，区别于全群沉默后再开口事件。

只表示相邻消息先后，不代表此人引发了后续讨论。

输出为 `main`（群聊 · 配对）、`personal`（按成员 · 个人读数）。

<a name="item-life-curve"></a>

### 活跃度曲线 · `life.curve`

报告范围逐日计消息，空日补0。个人v为自己最高发言日条数，x给日期和有发言天数，并非完整个人曲线。

零值只表示报告范围内无记录。

输出为 `main`（群聊 · 时间序列）、`personal`（按成员 · 个人读数）。

<a name="item-life-activepeople"></a>

### 每日活跃人数 · `life.activePeople`

报告范围逐日统计不同发言成员数，空日补0。个人v为自己有发言的自然日数量。 个人另附最长连续活跃天数与起止日期，仅指报告范围内发言。

开口人数不等于全群成员数。

输出为 `main`（群聊 · 时间序列）、`personal`（按成员 · 个人读数）。

<a name="item-life-concentration"></a>

### 参与集中度 · `life.concentration`

只对总消息≥10条的日子计算：按成员条数降序取max(1,round(当天人数×20%))人，群级v=其条数÷当天总条数×100。个人v为自己开口的各天中个人条数÷当天全群条数的算术平均（0–1）。个人不受每日10条限制。

群级只取当天至少 10 条。个人不使用这个群级筛选。

输出为 `main`（群聊 · 时间序列）、`personal`（按成员 · 个人读数）。

<a name="item-life-span"></a>

### 观测活跃跨度 · `life.span`

个人首末发言日差+1天，群级按1、2–7、8–30、31–90、91–180、181–365、366+分桶。个人v为其跨度天数。

首次观测不是入群时间，跨度不是连续活跃天数。

输出为 `main`（群聊 · 分布）、`personal`（按成员 · 个人读数）。

<a name="item-life-halflife"></a>

### 最近发言距数据末尾 · `life.halfLife`

报告末日−个人最后活跃日，群级按0、1–7、8–30、31–90、91–180、181+分桶。个人v为该天数，没有半衰期模型。

沉默不能证明退群。名称不代表真正的统计半衰期。

输出为 `main`（群聊 · 分布）、`personal`（按成员 · 个人读数）。

<a name="item-life-monthlypeople"></a>

### 月度活跃人数 · `life.monthlyPeople`

按YYYY-MM统计至少发言一次的成员数。个人v为自己发言跨越的不同月份数。

只计观察到的活跃月份，不判断导出完整。

输出为 `main`（群聊 · 时间序列）、`personal`（按成员 · 个人读数）。

<a name="domain-rec"></a>

## 极端纪录 · rec

寻找所选期间内的消息、图片与时间纪录。每项说明时间分桶或滑动窗口，以及个人结果的归属。

<a name="item-rec-longest"></a>

### 最长一条 · `rec.longest`

遍历正文长度取全群最大，写时间和摘录。个人v为自己的最大消息长度，不是总字数。附个人原文（最多12000字符）与明确的truncated标记。

输出为 `main`（群聊 · 纪录）、`personal`（按成员 · 个人读数）。

<a name="item-rec-busiestminute"></a>

### 最热闹一分钟 · `rec.busiestMinute`

消息按固定分钟桶计数，取最大桶并记录时间。个人v为自己最忙分钟桶条数，不是滑动60秒窗。

输出为 `main`（群聊 · 纪录）、`personal`（按成员 · 个人读数）。

<a name="item-rec-samesecond"></a>

### 一秒多人 · `rec.sameSecond`

消息按时间戳整秒分桶，统计每桶不同作者人数，取最大。个人取自己参与过的最高并发人数。

输出为 `main`（群聊 · 纪录）、`personal`（按成员 · 个人读数）。

<a name="item-rec-copypaste"></a>

### 复制粘贴怪 · `rec.copyPaste`

先在全群按strip后相同正文分组，正文长度与全群重复次数达阈值则保留，再给每条的作者+1。个人v为参与这些重复正文的消息条数。无需本人重复同一正文，也不限接续或时间窗。

输出为 `main`（按成员 · 排行）。

<a name="item-rec-repetitive"></a>

### 最重复的人 · `rec.repetitive`

仅非空去首尾空白正文：1−不同正文种数/非空正文条数。图片等空正文不进入分母。

输出为 `main`（按成员 · 排行）。

<a name="item-rec-toptext"></a>

### 最高频文本 · `rec.topText`

正文去掉首尾空白后按完全相同的文字计频，群聊只保留出现超过一次的正文。个人在这些全群重复过的正文中取自己发得最多的一种，同时列出本人次数和含本人在内的全群次数。正文只展示前 40 个字符，按完整正文计数。

输出为 `main`（群聊 · 排行）、`personal`（按成员 · 个人读数）。

<a name="item-rec-imageburst"></a>

### 一分钟发图纪录 · `rec.imageBurst`

每人滑动窗口内图片张数的最大值排行。达标窗口次数只作补充，重叠窗口不是独立爆发事件。

输出为 `main`（按成员 · 排行）。

<a name="item-rec-samemillisecond"></a>

### 同一毫秒连发 · `rec.sameMillisecond`

全群相邻两条timestamp_ms完全相同则后条作者+1。不要求两条同一作者，且导出整秒精度会制造大量相同时间。

输出为 `main`（按成员 · 排行）。

<a name="domain-cmp"></a>

## 对比排名 · cmp

比较不同日期、月份或成员的表现。前后半段按报告区间计算，月度项目按自然年月统计。

<a name="item-cmp-stability"></a>

### 月榜常驻 · `cmp.stability`

每个自然月按发言量取topN成员，按人计入榜月份数。不是只统计冠军更换。

只统计有发言的月份。

输出为 `main`（按成员 · 排行）。

<a name="item-cmp-onedayking"></a>

### 一日之王 · `cmp.oneDayKing`

单成员×自然日消息数，保留前20个组合，并给每个人自己的峰值日。

输出为 `main`（群聊 · 纪录）、`personal`（按成员 · 个人读数）。

<a name="item-cmp-imagetextratio"></a>

### 图文比 · `cmp.imageTextRatio`

个人图片资源出现次数除以本人消息数，比较发送资源次数和消息量。一条消息可含多图，数值可超过100%，不能称图片消息占比。

一条可以包含多个资源，比例可能超过 100%，不是含图消息率。

输出为 `main`（按成员 · 排行）。

<a name="item-cmp-monthlychampion"></a>

### 月度冠军 · `cmp.monthlyChampion`

按年月统计冠军并附每月前三位。同条数为并列，稳定成员顺序决定截断名额。个人仍统计夺冠次数。

同条数沿用稳定身份排序规则。

输出为 `main`（群聊 · 日历）、`personal`（按成员 · 个人读数）。

<a name="item-cmp-halfyear"></a>

### 前半段 vs 后半段 · `cmp.halfYear`

按报告自然日数取中点，分前半段/后半段。分别求条数/字数/参与人数/人均等并比较百分比。不是自然年半年。个人比自身前后条数。

前后天数可能相差一天，不是自然半年度。

输出为 `main`（群聊 · 配对）、`personal`（按成员 · 个人读数）。

<a name="domain-play"></a>

## 可玩性 · play

用统计规则把群聊行为做成可阅读的趣味比较，适用于当前群和所选期间。

<a name="item-play-undercover"></a>

### 谁是卧底 · `play.undercover`

个人取长度≥2的分词计频得p，全群质量筛选词频归一得q。v=Σp(w)·ln(p(w)/q(w))，q缺词用1e−9兜底，保留4位小数。个人发言达本项阈值且词出现≥20才求值。两边词表不完全一致，分值受缺词兜底影响，不等同标准同词表KL或真实卧底身份。

娱乐性规则分类，不是心理测量。须展示样本不足和边界状态，不作人格诊断。

输出为 `main`（按成员 · 排行）。

<a name="item-play-mbti"></a>

### 群聊行为字母卡 · `play.mbti`

群聊 MBTI 指 Member Behavior Type Indicator。前三轴以个人消息数作分母，第四轴用个人发言日除以群聊活跃日。各轴以达标成员的中位数为界，各对的第一个字母表示大于零且达到或超过中位数，其余取第二个字母：E Engages（主动社交）／I Individual（独来独往）取主动 @（排除 @ 全体）与引用回复数之和。N Narrative（长篇抽象）／S Short（短句具体）取达到默认 30 字的消息数。F Faces（视觉表达）／T Textual（文字理性）取图片、贴纸、平台自带表情、商城表情与正文 emoji 的出现次数。J Joins（规律常驻）／P Pop-in（随缘闪现）取发言日覆盖。默认个人门槛是人均消息数的 10% 取整后限制在 5 至 200 条，至少四位达标才分型。与任一非零中位数的差小于该中位数的 10% 时默认标为边界型。旧报告的图例保留当时的高侧 S、T。

娱乐性的群内相对分组，不是心理学人格测验。

输出为 `main`（按成员 · 个人读数）。

<a name="item-play-solitaire"></a>

### 群接龙积极分子 · `play.solitaire`

从结构化群接龙消息按成员累计参与次数，同时汇总接龙主题条数。仅计可识别的结构化接龙记录。

按接龙结构化消息计数，不拆分接龙正文行。

输出为 `main`（按成员 · 排行）。

<a name="item-play-wallet"></a>

### 群红包与转账 · `play.wallet`

从结构化红包与转账消息按成员累计发送次数，并区分红包与转账类型。仅统计消息次数，不读取金额。

仅记录消息条数与类型，不采集具体金额。

输出为 `main`（按成员 · 排行）。

<a name="domain-struct"></a>

## 结构统计 · struct

用成员参与份额概括群体结构，并保留参与人数等解释该比例所需的分母。

<a name="item-struct-pareto"></a>

### 二八分布 · `struct.pareto`

至少5位有发言成员，按消息降序取max(1,round(人数×20%))人。群级v=头部条数÷总量×100（1位小数），detail列总人数、头部人数、头部条数。round采用Python舍入规则，不是ceil。

描述本报告的分布形状，不作群体健康、平等程度或现实社交关系的价值判断。

输出为 `main`（群聊 · 汇总）。

<a name="domain-hist"></a>

## 群史考古 · hist

从旧消息被引用、消息类型与系统事件回顾群内历史。结果依赖消息和事件在采集范围内可定位。

<a name="item-hist-necro"></a>

### 隔了很久的引用 · `hist.necro`

可定位且早于引用的原消息距引用的天数，保留最长20次与双方正文摘录。个人归到原消息作者。

输出为 `main`（群聊 · 纪录）、`personal`（按成员 · 个人读数）。

<a name="item-hist-types"></a>

### 消息类型演化 · `hist.types`

按YYYY-MM和标准消息类型计数，v为当月总数，x中各类百分比/次数。个人投影是自己最多消息类型及数量。

输出为 `main`（群聊 · 时间序列）、`personal`（按成员 · 个人读数）。

<a name="item-hist-system"></a>

### 系统消息史 · `hist.system`

从原始可见事件按系统子类型/事件类型计次数及历史信息。个人取与自己相关的系统事件数，不证明完整进退群历史。

输出为 `main`（群聊 · 分布）、`personal`（按成员 · 个人读数）。

<a name="domain-cross"></a>

## 跨维度 · cross

把消息类别、发言量或复读参与与成员读数对照。先看分组方式，再解释结果。

<a name="item-cross-cardcrowd"></a>

### 卡片×人群 · `cross.cardCrowd`

按成员计有卡片标题或URL的消息数，share=卡片条数÷自己的总发言数×100。不是先推断某类人口特征。

输出为 `main`（群聊 · 配对）、`personal`（按成员 · 个人读数）。

<a name="item-cross-lengthcrowd"></a>

### 长度×人群 · `cross.lengthCrowd`

达标活跃成员按消息数中位数分多/少两组（并列不拆），每组v=总字数÷总条数。个人为自身均长。

输出为 `main`（群聊 · 对照）、`personal`（按成员 · 个人读数）。

<a name="item-cross-bothuman"></a>

### 机器人×人类 · `cross.botHuman`

在同一报告消息/成员范围内临时保留机器人，再按检测名单划机器人/人类计数。个人为自己占人类消息份额，机器人标不适用。

输出为 `main`（群聊 · 对照）、`personal`（按成员 · 个人读数）。

<a name="item-cross-repeatnet"></a>

### 复读×人群 · `cross.repeatNet`

每段复读内，每位成员的参与只计一次。节点表示该成员参与过的段数，成员之间的边表示两人共同参与的段数。它与复读派系配对来自同一份事件统计。

节点数和边权的含义不同。展示应限制可见节点。

输出为 `main`（群聊 · 网络）。

<a name="domain-qa"></a>

## 数据质量 · qa

以采集到的原始消息检查序号、引用、解析字段和可用性。质量提示用于定位问题，观测范围仍由来源决定。

<a name="item-qa-seqgap"></a>

### seq 缺口 · `qa.seqGap`

所有原始可用整数seq取[min,max]，缺号=区间长度−不同seq数。缺口占比=缺号÷区间长度，不等于真实丢消息数量。

输出为 `main`（群聊 · 信息与诊断）。

<a name="item-qa-emptyref"></a>

### 空引用 · `qa.emptyRef`

在完整采集数据的消息 ID 中定位引用目标，汇总回复条数、空引用条数和可解析比例。无目标 ID 或目标未出现在来源中，都进入空引用统计。

输出为 `main`（群聊 · 信息与诊断）。

<a name="item-qa-cardparse"></a>

### 卡片解析失败 · `qa.cardParse`

原始标准类型为card的消息中，存在标题或URL视为可解析。解析率=有字段条数÷卡片条数，不校验全部卡片内容。

输出为 `main`（群聊 · 信息与诊断）。

<a name="item-qa-missingfield"></a>

### 字段缺失 · `qa.missingField`

检查原始消息中的 QQ 号、群名片、昵称、消息 ID 和正文，按原始总消息数给出每种缺失的条数及比例。图片和系统消息可以自然缺少正文。

输出为 `main`（群聊 · 信息与诊断）。

<a name="item-qa-videoduration"></a>

### 视频时长全 0 · `qa.videoDuration`

统计视频资源及其中缺少有效时长的数量和比例，缺失与零时长合并计入。结果描述来源对视频时长字段的覆盖。

输出为 `main`（群聊 · 信息与诊断）。

<a name="item-qa-systemshare"></a>

### 系统消息占比 · `qa.systemShare`

原始消息is_system计数÷原始总消息数，列系统数/总数/比例。不受娱乐榜单过滤后分母替代。

输出为 `main`（群聊 · 信息与诊断）。

## 查看字段和公式

在仓库根目录执行 `python tools/theme.py catalog --item time.hour,play.mbti` 可查询输出字段、参数和合成样例。`python tools/build_analysis_methods.py` 生成含源码位置和样例的完整公式参考。

本文由 `python tools/build_analysis_methods.py --catalog` 从注册表、配方和方法表生成。[方法表](../tools/analysis_methods.tsv)
