# 207 项当前计算方法

本文描述当前代码，包含已知缺陷，**不是重做后的目标公式**。逐项参数与 A/B/C 实际输出见离线清单；真实词句与输出节选仅生成到本地 `tools/out/analysis-audit/explained.html`。

消息时间与自然日默认采用东八区；消息范围、成员筛选由报告统一设置，算法及预处理参数按项独立。

自适应样本门槛：`floor = max(samples.minimum, min(samples.maximum, round(个人平均消息量 × samples.factor)))`，当前默认 factor=0.1、minimum=5、maximum=200。部分项另设门槛或使用不同样本分母，须结合实际格的 n/minN 查看；分类 0 不能当作无数据。

群级输出与个人投影可能具有不同公式、数值单位与标度；源码链接定位当前注册函数，辅助函数及底层挖掘器定义可继续沿调用查阅。

## group.profile · 群身份

读取导出 chatInfo 的群名/群号、导出工具/版本/时间；发言人数取统计成员数。成员总数优先 memberCount，否则读取器回退到 statistics.senders 数量，因此覆盖率并不总可靠。

实现：[app/measure/domains/group.py:44](../app/measure/domains/group.py#L44) · `_profile()`。

## group.span · 时间跨度

对过滤后有发言的自然日去重：跨度=末日−首日+1；沉默日=跨度−活跃日；最长沉默=相邻活跃日差−1的最大值。

实现：[app/measure/domains/group.py:83](../app/measure/domains/group.py#L83) · `_span()`。

## group.volume · 体量

对过滤后消息计条数、正文字符总数、参与人数；日均=总条数÷有发言日数，人均=总条数÷参与人数，平均每条=字符数÷所有消息数。

实现：[app/measure/domains/group.py:132](../app/measure/domains/group.py#L132) · `_volume()`。

## group.filter · 剔除明细

读取输入筛选统计：保留率=kept÷totalInput；逐原因列 dropped，并列出检测出的机器人。不是重新从报告展示数据推算。

实现：[app/measure/domains/group.py:158](../app/measure/domains/group.py#L158) · `_filter()`。

## group.identity · 身份合并

读取身份归并索引中的成员数、多名片身份数、合并数、改昵称数、名字回填条数、缺账号/完全无身份条数。

实现：[app/measure/domains/group.py:205](../app/measure/domains/group.py#L205) · `_identity()`。

## group.resources · 资源体积

按资源类型累计发送次数和资源声明体积，列原始/归并后 JSON 文件大小；资源重复发送会重复累计，不等于去重磁盘占用。

实现：[app/measure/domains/group.py:248](../app/measure/domains/group.py#L248) · `_resources()`。

## group.notices · 分析提示

扫描原始消息中的序号、资源大小、视频时长、身份等字段，命中缺失/全零等规则后输出诊断详情；不是完整性证明。

实现：[app/measure/domains/group.py:277](../app/measure/domains/group.py#L277) · `_notices()`。

## time.rhythm · 昼夜节律指纹

个人24小时发言向量归一化，与人工给定的晨型/夜型/双峰/全天/脉冲五条原型求余弦相似度；取最高相似度及标签，不是聚类或睡眠检测。

实现：[app/measure/domains/time.py:59](../app/measure/domains/time.py#L59) · `_rhythm()`。

## time.night · 深夜份额

个人夜间条数÷个人总消息数；夜间采用本项 start_hour/end_hour，终点不含，可跨午夜；不足自适应发言门槛时记 insufficient。

实现：[app/measure/domains/time.py:113](../app/measure/domains/time.py#L113) · `_night()`。

## time.weekend · 周末偏移

个人周六日消息占比−全群周六日消息占比；标签按个人份额>40%为周末型、<20%为工作日型，其余均衡；没有比较两套小时作息。

实现：[app/measure/domains/time.py:128](../app/measure/domains/time.py#L128) · `_weekend()`。

## time.golden · 黄金 15 分钟

先按分钟计消息量；当前左端只在跨度>30分钟时移动，只在跨度≤15分钟时更新最大和，存在漏峰。个人对自己的分钟序列重复此过程；显示的是真实现有错误结果。

实现：[app/measure/domains/time.py:166](../app/measure/domains/time.py#L166) · `_golden()`。

## time.lunch · 午休塌陷

午间均量=(12点量+13点量)÷2；邻近均量=(10/11/14/15点量)÷4；v=午间÷邻近。<0.95标低谷，>1.05标高峰，其余持平。

实现：[app/measure/domains/time.py:204](../app/measure/domains/time.py#L204) · `_lunch()`。

## time.hour · 24 小时分布

全群按东八区0–23小时累计条数。个人v为最多的那个小时的条数，x含峰值小时、总量及24桶 bins；不等于整条曲线只有一个数。

实现：[app/measure/domains/time.py:327](../app/measure/domains/time.py#L327) · `_hour_dist()`。

## time.weekday · 7 星期分布

全群按自然日对应星期累计7桶。个人v是最多的星期桶的条数，x含星期、总量及7桶 bins；未除以观察期各星期出现次数。

实现：[app/measure/domains/time.py:348](../app/measure/domains/time.py#L348) · `_weekday_dist()`。

## time.month · 12 月分布

按月份编号1–12累计消息，群级至少两个非空月才写；个人取最高月条数。当前桶不带年份，多年同月会相加。

实现：[app/measure/domains/time.py:369](../app/measure/domains/time.py#L369) · `_month_dist()`。

## time.allNight · 熬夜代价

找有夜间消息的日子d，分别求d+1与d−1的消息量均值；个人v=(次日均−前日均)÷前日均。边界范围外日当前按0，不能解释为因果代价。

实现：[app/measure/domains/time.py:226](../app/measure/domains/time.py#L226) · `_all_night()`。

## time.drift · 月度作息漂移

每月24小时分布分别归一化，相邻有记录月份计算 JS 散度=½KL(P||M)+½KL(Q||M)，M=(P+Q)/2，底2；个人v取这些散度均值。当前按月编号归桶。

实现：[app/measure/domains/time.py:287](../app/measure/domains/time.py#L287) · `_drift()`。

## time.early · 清晨份额

个人指定清晨小时区间内条数÷个人总条数；按本项最小发言量筛选，和夜间占比同类但时段不同。

实现：[app/measure/domains/time.py:428](../app/measure/domains/time.py#L428) · `_early()`。

## msg.latency · 个人回复时延

仅引用且能在已分析消息中定位到更早目标的消息；保留0–24小时延迟，按被回复消息的作者收集秒数，个人v=中位数；样本至少max(5,自适应门槛)。

实现：[app/measure/domains/msg.py:25](../app/measure/domains/msg.py#L25) · `_latency()`。

## msg.deadAir · 冷场制造者

对每条消息寻找之后第一条不同成员的消息，间隔超过设置秒数或没有后继则计一次静默；个人v=静默次数÷机会次数。不是原文语义导致冷场。

实现：[app/measure/domains/msg.py:71](../app/measure/domains/msg.py#L71) · `_dead_air()`。

## msg.flood · 刷屏段

按全群时间序切同一人连续发言段，且相邻间隔不超过阈值；达到最少条数记段；按人输出段数并附最大段，不等同无时限连发。

实现：[app/measure/domains/msg.py:131](../app/measure/domains/msg.py#L131) · `_flood()`。

## msg.longPost · 长文轰炸

按人累计正文长度达到长文最少字数的消息数，输出次数；文字长度来自 text 元素正文，不含媒体占位符。

实现：[app/measure/domains/msg.py:172](../app/measure/domains/msg.py#L172) · `_long_post()`。

## msg.short · 极短回复率

个人正文字符数≤threshold.msg.short_max_chars的消息数÷个人所有消息数；包含0字的图片等消息；最小样本按发言条数，分母不是仅文本消息。

实现：[app/measure/domains/msg.py:206](../app/measure/domains/msg.py#L206) · `_short()`。

## msg.punct · 标点密度

个人正文预设标点计数÷正文总字符数×1000，保留1位小数；只对正文累计≥500字者求值，另有统一个人输出样本判定。不是三种特定标点。

实现：[app/measure/domains/msg.py:237](../app/measure/domains/msg.py#L237) · `_punct()`。

## msg.typing · 打字节奏

将同一人的相邻两条消息相减，仅保留0–3600秒间隔，再取中位数；按间隔样本门槛输出。中间可以夹着别人的消息，不是真实输入耗时。

实现：[app/measure/domains/msg.py:265](../app/measure/domains/msg.py#L265) · `_typing()`。

## msg.particle · 句尾语气词

正文去尾部标点后，检查是否以给定语气词结尾；个人v=命中条数÷个人消息数，并给出最常用尾词。

实现：[app/measure/domains/msg.py:305](../app/measure/domains/msg.py#L305) · `_particle()`。

## msg.count · 按消息条数

按稳定成员标识累计过滤后消息条数；完整成员格包括零值，不把只有事件端点的成员当未导入。

实现：[app/measure/domains/msg.py:412](../app/measure/domains/msg.py#L412) · `_count()`。

## msg.chars · 按文本字数

按人累加 text 元素拼接后的正文字符长度；不计图片/@占位符，不展开转发包内原文。

实现：[app/measure/domains/msg.py:427](../app/measure/domains/msg.py#L427) · `_chars()`。

## msg.avgChars · 按平均每条字数

个人正文字符总数÷个人所有消息条数，因此图片等无正文消息也在分母中；最少消息门槛后比较。

实现：[app/measure/domains/msg.py:442](../app/measure/domains/msg.py#L442) · `_avg_chars()`。

## msg.recall · 按撤回次数

扫描报告时间/成员范围内的scoped消息：is_system且system_subtype=1，或is_recalled=True便计撤回，按可解析发送者累计。只反映导出可见的撤回，不是从正常消息缺号推断。

实现：[app/measure/domains/msg.py:462](../app/measure/domains/msg.py#L462) · `_recall()`。

## msg.lengthDist · 长度分布

构造个人与全群消息长度经验累计分布，取最大累计概率差（KS距离）；高值代表长度分布偏离群体，并非更优秀。

实现：[app/measure/domains/msg.py:326](../app/measure/domains/msg.py#L326) · `_length_dist()`。

## msg.lengthHour · 长度×时段

按0–5、6–9、10–12、13–17、18–22、23点分6段，群级取各段消息字数中位数，至少2段有数据才输出；个人取自身中位字数最高的一段，并非小时均长。

实现：[app/measure/domains/msg.py:379](../app/measure/domains/msg.py#L379) · `_length_hour()`。

## social.pagerank · 影响力 PageRank

在有向@网络按边次数加权做固定轮数PageRank，初始1/节点数，阻尼由参数给定；当前没有完整重分配悬挂节点质量，不是标准库精确版。

实现：[app/measure/domains/social.py:65](../app/measure/domains/social.py#L65) · `_pagerank_item()`。

## social.focus · 专注度

个人@+引用合并出边中最大对象的次数÷全部出边次数；附该对象。大值表示互动动作集中，不表示恋爱/现实关系。

实现：[app/measure/domains/social.py:82](../app/measure/domains/social.py#L82) · `_focus()`。

## social.cited · 被引用率

个人被引用次数÷个人发言数；引用同一条多次可重复累计，不能保证是不同发言的覆盖比例。

实现：[app/measure/domains/social.py:120](../app/measure/domains/social.py#L120) · `_cited()`。

## social.triad · 三元环

将@+引用图无向化，对每个节点枚举邻居对，邻居间也有边则计1；当前每个闭合三角在三个节点各计一次，群级v因此是实际三角形个数的3倍。没有个人三角榜，也不能证明三人同时聊天。

实现：[app/measure/domains/social.py:139](../app/measure/domains/social.py#L139) · `_triad()`。

## social.forward · 按合并转发条数

按人累计合并转发消息/元素数量；转发包内包含多少条另有字段，不能当成原创消息量。

实现：[app/measure/domains/social.py:341](../app/measure/domains/social.py#L341) · `_forward()`。

## social.replySent · 按回复条数

按发送者累计带引用回复的消息数，非语义“回复”检测；没点引用的自然接话不会计入。

实现：[app/measure/domains/social.py:354](../app/measure/domains/social.py#L354) · `_reply_sent()`。

## social.replyRecv · 按被回复次数

将可解析引用的目标归到其作者，累计被引用次数；同一原消息被多人引用分别计数。

实现：[app/measure/domains/social.py:367](../app/measure/domains/social.py#L367) · `_reply_recv()`。

## social.atSent · 按发出 @ 次数

按发送者累计@动作，排除@全体并按身份索引解析目标；一条消息@多人可贡献多次。

实现：[app/measure/domains/social.py:380](../app/measure/domains/social.py#L380) · `_at_sent()`。

## social.atRecv · 按被 @ 次数

按接收者累计能解析到自己的@动作；与消息条数不同，需有可解析目标身份。

实现：[app/measure/domains/social.py:393](../app/measure/domains/social.py#L393) · `_at_recv()`。

## social.linkCount · 按带链接消息数

按人累计正文带链接标记的消息数；同条多个URL只计一条，不等于资源/卡片URL域名计数。

实现：[app/measure/domains/social.py:406](../app/measure/domains/social.py#L406) · `_link_count()`。

## social.interactSent · 按发出互动次数

从可见系统互动事件解析发起者和受者，按发起者累计拍戳等次数；事件统计不受普通系统消息剔除方式简单等同。

实现：[app/measure/domains/social.py:441](../app/measure/domains/social.py#L441) · `_interact_sent()`。

## social.interactRecv · 按被互动次数

同一互动事件按受者累计次数；无法解析动作端点的事件不建立可靠个人计数。

实现：[app/measure/domains/social.py:457](../app/measure/domains/social.py#L457) · `_interact_recv()`。

## social.balance · 双向对等度

@+引用有向成员对双向均>0，balance=min(正向,反向)÷max(正向,反向)。群级只写balance≥0.8的配对，但v为双向次数之和，比例在x.balance。个人取balance最大搭档，并列取总量最大，不限制≥0.8；个人v是0–1比例。

实现：[app/measure/domains/social.py:168](../app/measure/domains/social.py#L168) · `_balance()`。

## social.arrow · 纯单箭头

筛选合并互动有向边：本方向至少10次且反方向为0，输出配对；个人投影取最重单向联系，不是 rel.oneArrow 的全部定义。

实现：[app/measure/domains/social.py:194](../app/measure/domains/social.py#L194) · `_arrow()`。

## social.repeatFaction · 复读派系

同一复读事件内参与成员两两组合，各组合权重+1；群级输出配对列表，个人取共同参与最多的搭档/事件量。

实现：[app/measure/domains/social.py:210](../app/measure/domains/social.py#L210) · `_repeat_faction()`。

## social.at · @ 有向图

按发送者→被@者累计有向边权，输出成员节点与边；多次同方向合并，不做语义关系判断。

实现：[app/measure/domains/social.py:244](../app/measure/domains/social.py#L244) · `_at_graph()`。

## social.reply · 回复网络

按引用发送者→目标作者累计有向边权，输出引用网络；找不到目标的引用会影响覆盖。

实现：[app/measure/domains/social.py:250](../app/measure/domains/social.py#L250) · `_reply_graph()`。

## social.interactVerbs · 互动动词分布

可见互动事件按动作动词分组计数，例如拍/戳/踢；个人取最多的动作及次数。

实现：[app/measure/domains/social.py:473](../app/measure/domains/social.py#L473) · `_interact_verbs()`。

## social.isolated · 孤立者

遍历@+引用每条不同方向的非自环成员边，给两端度数各+1；双向边会让同一邻居贡献2次，并非去重邻居数。主输出保存全员度数，facts给≤全群10%分位的人数，显示层再选择低分位成员。

实现：[app/measure/domains/social.py:256](../app/measure/domains/social.py#L256) · `_isolated()`。

## social.bridge · 桥接者

在无向互动图中，分数=一跳邻居数×二跳可达但非一跳的新成员数；不是介数中心性，也未检验是否跨真实社区。

实现：[app/measure/domains/social.py:275](../app/measure/domains/social.py#L275) · `_bridge()`。

## social.community · 小团体

@+引用边无向化加权，初始每人独立标签，最多10轮按邻居标签总边权取最大标签（并列依标签排序）；输出最终标签组成员数。

实现：[app/measure/domains/social.py:302](../app/measure/domains/social.py#L302) · `_community()`。

## rel.ignored · 谁总被无视

逐个非全体@定位目标，二分找其之后首次发言；缺后继或超过阈值算未响应，个人v=未响应次数÷收到@次数；最少收到次数后才写值。

实现：[app/measure/domains/rel.py:82](../app/measure/domains/rel.py#L82) · `_ignored()`。

## rel.chain · 追着回复

只遍历可解析的引用对，连续两个有效引用对的发起者和目标相同则发起者+1；普通非引用消息不会清空last，没有真正话题分段。

实现：[app/measure/domains/rel.py:126](../app/measure/domains/rel.py#L126) · `_chain()`。

## rel.selfReply · 自回复

引用中的sender_uin解析为本人时计数；当前不对缺sender_uin但可用message_id的自引用补判。

实现：[app/measure/domains/rel.py:148](../app/measure/domains/rel.py#L148) · `_self_reply()`。

## rel.pet · 群宠/群欺

个人v=(收到@次数+收到拍戳等动作次数)÷个人发言量；不是单纯次数榜，不足发言门槛不比较，不能推断群宠/群欺。

实现：[app/measure/domains/rel.py:169](../app/measure/domains/rel.py#L169) · `_pet()`。

## rel.replyTendency · 回复倾向

个人引用回复发送数÷个人总消息数，达到最少发言量才参与；没有比较熟人/陌生人。

实现：[app/measure/domains/rel.py:196](../app/measure/domains/rel.py#L196) · `_reply_tendency()`。

## rel.closest · 最黏的一对

将@+引用有向边对同一成员对双向相加，按次数排列；个人取与自己合计次数最高的搭档。

实现：[app/measure/domains/rel.py:224](../app/measure/domains/rel.py#L224) · `_closest()`。

## rel.oneArrow · 单箭头榜

筛本方向达到最少次数，且反方向为0或本方向至少为反方向的设定倍数；输出双方和回向次数，个人取最大本方向值。

实现：[app/measure/domains/rel.py:231](../app/measure/domains/rel.py#L231) · `_one_arrow()`。

## rel.intimate · 亲密配对

仅比较全群相邻两条：作者不同且间隔≤设置秒数则该无向成员对+1；个人取最多的快速交替对象，不检查是否实际互相说话。

实现：[app/measure/domains/rel.py:249](../app/measure/domains/rel.py#L249) · `_intimate()`。

## rel.interact · 拍一拍冤家

系统互动事件的发起→受者按无向配对双向合计；个人取与自己互动次数最多的搭档。

实现：[app/measure/domains/rel.py:261](../app/measure/domains/rel.py#L261) · `_interact()`。

## rel.hobby · 同好配对

取活跃前N人，收集每人至少互动2次的对象集；至少指定对象数后两两算Jaccard=交集÷并集；个人取最大重合搭档。

实现：[app/measure/domains/rel.py:268](../app/measure/domains/rel.py#L268) · `_hobby()`。

## rel.cold · 冷落者

个人发言达阈值，且被引用、被@、被系统互动三种计数均为0则v=1，否则0；不是连续冷场率。

实现：[app/measure/domains/rel.py:298](../app/measure/domains/rel.py#L298) · `_cold()`。

## word.density · 信息密度

个人非标点分词个数÷个人汉字字符数，汉字数达到阈值才比较；没有词性识别，所以并非严格实词比例或信息量。

实现：[app/measure/domains/word.py:65](../app/measure/domains/word.py#L65) · `_density()`。

## word.repeatInMsg · 单条内词重复

每条分词后计各词次数，若某非标点词次数≥阈值，该消息给发送者+1；输出符合条件的消息条数，不是重复词的总次数。

实现：[app/measure/domains/word.py:97](../app/measure/domains/word.py#L97) · `_repeat_in_msg()`。

## word.punctOnly · 纯标点消息

去首尾空白后只剩预设标点和空白的消息给作者+1；按最少发言量门槛输出次数。

实现：[app/measure/domains/word.py:124](../app/measure/domains/word.py#L124) · `_punct_only()`。

## word.cloud · 关键词云

分词→词频挖掘→统一质量筛选（垃圾词、单字独立性、长度等）→最多保留topWords.keep；可选dedup输出先走复读折叠，词频v是次数。

实现：[app/measure/domains/word.py:42](../app/measure/domains/word.py#L42) · `_cloud()`。

## word.abbrev · 缩写与字母词

正则抽取字母串，跳过skip词；全大写或长度≤5的串保留，按原字形计频。当前未严格区分英文/URL片段与网络缩写。

实现：[app/measure/domains/word.py:161](../app/measure/domains/word.py#L161) · `_abbrev()`。

## word.habit · 口头禅

个人每词次数≥3且词在全群词频中：score=个人次数²÷(全群该词次数÷全群总词频)；个人v取最大score，x带候选词及次数，原始偏好表不保证按score排序。

实现：[app/measure/domains/word.py:188](../app/measure/domains/word.py#L188) · `_habit()`。

## word.punctPersona · 标点人格

构造个人17种标点每千字频率向量，固定初始化k-means分组，再按组特征给标签；v为类别编号，0是有效分类而非零行为。

实现：[app/measure/domains/word.py:261](../app/measure/domains/word.py#L261) · `_punct_persona()`。

## word.emojiPos · 表情位置三态

含emoji正文按“几乎独立一个表情/最后6字符内/其他”分为单独、句尾、句中；群级计各类消息，个人取最多位置及次数，不是声明里的句首三态。

实现：[app/measure/domains/word.py:178](../app/measure/domains/word.py#L178) · `_emoji_pos()`。

## word.pairs · 拼词建议

先按标点切子句，枚举子句内相邻token对a/b；PMI=log2(对频次×相邻对总数÷[a在左位次数×b在右位次数])，同时求左右邻接熵−Σp·log2p，依频次/PMI/熵/长度/词典及功能词条件产拼词候选。群级v为候选频次，x仅写a/b/ab/PMI/评分，邻接熵未写入最终格；个人v为自己正文命中过的候选种数，非总命中次数。

实现：[app/measure/domains/word.py:318](../app/measure/domains/word.py#L318) · `_pairs()`。

## word.kaomoji · 颜文字

每条正文正则查括号片段，限制内部长度、排除汉字及字母数字等；命中颜文字计频，不是完整Unicode颜文字标准识别。

实现：[app/measure/domains/word.py:167](../app/measure/domains/word.py#L167) · `_kaomoji()`。

## topic.surge · 话题突增

对长度≥2的词建逐日次数（含无记录日0），求z=(峰值−日均)÷标准差；达到总频次、峰值和z门槛输出；个人取自己最强突增词。

实现：[app/measure/domains/topic.py:100](../app/measure/domains/topic.py#L100) · `_surge()`。

## topic.question · 提问密度

按问号或预设句首/句尾疑问词规则识别疑似问句，按作者计数和样本门槛；没有语义模型。

实现：[app/measure/domains/topic.py:132](../app/measure/domains/topic.py#L132) · `_question()`。

## topic.answerRate · 问句回答率

问号/疑问词规则识别问句；其后10分钟内出现第一条其他成员消息即算被回答，不要求引用或语义相关。群级v=被回答问句数÷问句数×100，detail给两项计数及首次后继中位秒数；没有个人投影。

实现：[app/measure/domains/topic.py:140](../app/measure/domains/topic.py#L140) · `_answer_rate()`。

## topic.proper · 高频未登录词

读取高频未登录词候选，按词典不包含及频率等门槛筛选并计频；不知道是不是人名、专名或群梗。

实现：[app/measure/domains/topic.py:167](../app/measure/domains/topic.py#L167) · `_proper()`。

## topic.cooccur · 词共现绑定

限制高频前N词，每条消息按词集合两两计共现；达到共同出现次数后v=log2(共现次数×合格消息数÷左右词各自计数)，x保留次数；是PMI式指标。

实现：[app/measure/domains/topic.py:192](../app/measure/domains/topic.py#L192) · `_cooccur()`。

## topic.migration · 话题迁移

每个有词月份取topN词集合，相邻非空月份算Jaccard、共同/新入/退出词；群级主行只展示最近变化，facts保留transitions。个人取最近两个月自己的集合重合。

实现：[app/measure/domains/topic.py:209](../app/measure/domains/topic.py#L209) · `_migration()`。

## topic.sentiment · 情绪倾向

逐词匹配固定正负词表；群级每月v=正词命中÷正负合计×100，个人为0–1比例；没有否定、反讽或语境分析。

实现：[app/measure/domains/topic.py:231](../app/measure/domains/topic.py#L231) · `_sentiment()`。

## topic.linkType · 链接内容类型

提取卡片URL和资源URL，按域名子串匹配视频/代码/文章等类别，其他归其他；群级按类计次数，个人取最多类。

实现：[app/measure/domains/topic.py:249](../app/measure/domains/topic.py#L249) · `_link_type_item()`。

## topic.cluster · 上下文话题聚类

复用高频词共现统计；词不少于20且存在共同出现≥8次的词对时，写词频节点与共现次数边；没有真正语义聚类和话题边界。

实现：[app/measure/domains/topic.py:264](../app/measure/domains/topic.py#L264) · `_cluster()`。

## media.hotImage · 全群最热图片

遍历kind=image且有MD5的资源，按MD5计发送次数，群级只列重复发送的图并附最常发者；个人取自己发最多的MD5。

实现：[app/measure/domains/media.py:76](../app/measure/domains/media.py#L76) · `_hot_image()`。

## media.space · 空间账单

仅资源size>0，按人和类型累加每次发送的字节数；个人v仍是字节，d格式化成KB/MB。多次发送同一资源重复累计。

实现：[app/measure/domains/media.py:93](../app/measure/domains/media.py#L93) · `_space()`。

## media.cards · 卡片来源榜

只要有card_title或card_url便计卡片，按链接域名映射来源App，不能解析归其他；个人取最多的来源及次数。

实现：[app/measure/domains/media.py:120](../app/measure/domains/media.py#L120) · `_cards()`。

## media.links · 链接域名谱

从card_url及所有资源url解析域名并累加；未遍历普通正文的每个URL，所以不能泛称全部外链；个人取最多域名。

实现：[app/measure/domains/media.py:130](../app/measure/domains/media.py#L130) · `_links()`。

## media.biggest · 最大的图

遍历kind=image资源取最大正size，写字节数、发送人、时间与文件名；个人各取一张，0/缺size不参与。

实现：[app/measure/domains/media.py:148](../app/measure/domains/media.py#L148) · `_biggest()`。

## media.dedup · 图片去重账本

image总发送次数−非空MD5种数=重复量，重复率=重复量÷总发送数；缺MD5也会进入总量但不进种数，因此可能高估重复。

实现：[app/measure/domains/media.py:161](../app/measure/domains/media.py#L161) · `_dedup()`。

## media.shareTitles · 分享内容考古

把非空卡片标题strip后完全相同的文本计频，包含只分享1次的标题，不做语义归并。

实现：[app/measure/domains/media.py:178](../app/measure/domains/media.py#L178) · `_share_titles()`。

## media.imageCount · 按图片张数

按个人bucket.images累计普通图片数（贴纸另计）；附注的资源图片总数可能包含其他image子类型，需区分。

实现：[app/measure/domains/media.py:216](../app/measure/domains/media.py#L216) · `_image_count()`。

## media.fileSize · 按单文件体积

遍历kind=file且size>0，每人取最大的单文件字节数和名字；不是总文件占用。

实现：[app/measure/domains/media.py:233](../app/measure/domains/media.py#L233) · `_file_size()`。

## media.spaceTrend · 每月上传体积

按消息所属YYYY-MM累计正size资源字节，v=字节÷1024²并保留bytes；个人取自己的最大上传月份。

实现：[app/measure/domains/media.py:187](../app/measure/domains/media.py#L187) · `_space_trend()`。

## media.fileTypes · 文件类型谱

从每个资源filename取扩展名并映射图片/视频/音频/文档/压缩包/代码/其他/无扩展名，按发送次数计数；个人取最高类型。

实现：[app/measure/domains/media.py:200](../app/measure/domains/media.py#L200) · `_file_types()`。

## emote.overview · 表情四类账本

逐消息统计QQ face、market_face、sticker次数，加正文Unicode有效emoji簇个数，累加四类总量/各类使用人数/份额。一条消息可以贡献多类多次。

实现：[app/measure/domains/emote.py:61](../app/measure/domains/emote.py#L61) · `_overview()`。

## emote.mix · 四类构成比

与四类总览同源，主输出v是四类各自次数，不是已经乘100的百分比；个人投影取自己最多的一类及次数。

实现：[app/measure/domains/emote.py:74](../app/measure/domains/emote.py#L74) · `_mix()`。

## emote.count · 按表情总数

按人累计QQ表情、商城表情、贴纸次数，加有效Unicode emoji簇个数；v是出现次数，不是含表情消息条数。

实现：[app/measure/domains/emote.py:97](../app/measure/domains/emote.py#L97) · `_count()`。

## emote.people · 四类渗透率

每类统计至少用过一次的成员数；share=该类人数÷统计成员数，可多类重叠；个人v=自己用过几类。

实现：[app/measure/domains/emote.py:85](../app/measure/domains/emote.py#L85) · `_people()`。

## emote.bare · 裸表情率

只匹配正文strip后等于唯一有效Unicode emoji簇的消息；主v为消息数，x给人数与占全部消息比例；其他QQ表情/贴纸不计。

实现：[app/measure/domains/emote.py:116](../app/measure/domains/emote.py#L116) · `_bare()`。

## emote.multi · 多表情消息

只看Unicode有效emoji簇数≥2的消息，再分同一个字形重复或不同字形混搭；个人v为这类消息数，不统计四类间混搭。

实现：[app/measure/domains/emote.py:130](../app/measure/domains/emote.py#L130) · `_multi()`。

## emote.byHour · 表情分时

将每条消息四类表情出现次数之和按小时累加；个人取最多表情的小时及该小时次数。

实现：[app/measure/domains/emote.py:172](../app/measure/domains/emote.py#L172) · `_by_hour()`。

## emote.byMonth · 表情分月

将四类表情出现次数按YYYY-MM累加；个人取自己最多的月份及次数。

实现：[app/measure/domains/emote.py:177](../app/measure/domains/emote.py#L177) · `_by_month()`。

## emote.byWeek · 表情分星期

将四类表情出现次数按星期累加；个人取自己最多的星期及次数。

实现：[app/measure/domains/emote.py:182](../app/measure/domains/emote.py#L182) · `_by_week()`。

## emote.heat · 表情热力

将四类表情出现次数按星期×小时组合累计，输出非空热力格；个人取自己的最大格及次数。

实现：[app/measure/domains/emote.py:187](../app/measure/domains/emote.py#L187) · `_heat()`。

## emote.ribbon · 表情逐日丝带

在报告日范围逐日累计四类表情次数，空日补0；个人取自己最高日次数，不是自动输出个人全趋势。

实现：[app/measure/domains/emote.py:200](../app/measure/domains/emote.py#L200) · `_ribbon()`。

## face.count · 按自带表情次数

按发送者累计QQ自带face元素个数，不混入商城表情和Unicode符号。

实现：[app/measure/domains/face.py:157](../app/measure/domains/face.py#L157) · `_count()`。

## face.top · 最常用自带表情

QQ face按可用标识/名称归一后计出现次数，附使用者等；个人取自己最常用的一个表情。

实现：[app/measure/domains/face.py:173](../app/measure/domains/face.py#L173) · `_top()`。

## face.mood · 自带表情情绪

按预设face名称/ID映射到规则情绪类别，未命中另归类，按类别计数；个人取最多类别；并非发送者情感识别。

实现：[app/measure/domains/face.py:183](../app/measure/domains/face.py#L183) · `_mood()`。

## face.diversity · 自带表情多样性

QQ face按频次降序，将前3名、4–10名、其余的出现次数作为群级3格；facts给种数、总次数、人均次数与基尼系数。个人v=自己face分布的香农熵H=−Σp·log2p，x给种数/次数；群级v不是熵。

实现：[app/measure/domains/face.py:195](../app/measure/domains/face.py#L195) · `_diversity()`。

## market.count · 按商城表情次数

按人累计market_face元素次数，与QQ自带face分开。

实现：[app/measure/domains/market.py:134](../app/measure/domains/market.py#L134) · `_count()`。

## market.top · 最常用商城表情

商城表情以emojiId等可用标识归一计频；个人取最常用的商城表情，使用者与次数来自发送记录。

实现：[app/measure/domains/market.py:151](../app/measure/domains/market.py#L151) · `_top()`。

## market.package · 商城表情出处

按商城表情emojiPackageId/包信息归组计次数；个人取最多包，未知包号不会自动变成可读主题名。

实现：[app/measure/domains/market.py:161](../app/measure/domains/market.py#L161) · `_package()`。

## pack.count · 按表情包发送次数

仅消息含sticker且资源kind=image、subtype=sticker、有MD5时形成事件，按人计发送次数；缺MD5的贴纸不在本项中。

实现：[app/measure/domains/pack.py:102](../app/measure/domains/pack.py#L102) · `_count()`。

## pack.inventory · 全群表情包库存

从有效贴纸事件按MD5去重：v为不同图数，detail含总发送次数、使用者数、被发过两次以上种数。

实现：[app/measure/domains/pack.py:116](../app/measure/domains/pack.py#L116) · `_inventory()`。

## pack.people · 每人库存

每位成员使用过的不同贴纸MD5种数；不等于用户收藏夹里有多少图。

实现：[app/measure/domains/pack.py:133](../app/measure/domains/pack.py#L133) · `_people()`。

## pack.top · 最热表情包

按贴纸MD5累计次数、不同使用者、最大声明size、最早观测时间；个人取自己重复使用次数最多的一张。

实现：[app/measure/domains/pack.py:153](../app/measure/domains/pack.py#L153) · `_top()`。

## pack.reuse · 表情包复用率

按每张贴纸MD5发送次数分1、2–5、6–20、21+桶计图种数；facts给总次数÷种数和一次性图种份额。个人v=(个人发送次数−个人不同MD5种数)÷个人发送次数，x另列用过≥2次的图种数。

实现：[app/measure/domains/pack.py:164](../app/measure/domains/pack.py#L164) · `_reuse()`。

## pack.solo · 独占表情包

每张贴纸MD5只由一个成员用过时归给该成员，按人累计这类图的种数；不证明原创。

实现：[app/measure/domains/pack.py:180](../app/measure/domains/pack.py#L180) · `_solo()`。

## pack.spread · 表情包传播链

每张图按时间排序，从首次发送找第一位不同成员的首次跟用，≤30天才保留；按首发→跟用成员对统计图数及延迟中位数。

实现：[app/measure/domains/pack.py:207](../app/measure/domains/pack.py#L207) · `_spread()`。

## pack.density · 表情包密度

个人有效MD5贴纸发送次数÷个人总消息条数，达到最少消息门槛；分子是贴纸次数，未必严格等于含贴纸消息数。

实现：[app/measure/domains/pack.py:234](../app/measure/domains/pack.py#L234) · `_density()`。

## pack.favorite · 个人最爱一张

每人按贴纸MD5计数，取频率最大的一张及次数；附种类数等，不是跨群收藏偏好。

实现：[app/measure/domains/pack.py:261](../app/measure/domains/pack.py#L261) · `_favorite()`。

## pack.timeline · 表情包月趋势

逐YYYY-MM统计贴纸发送次数及首次观测新MD5等信息；个人取最多发送的月份。

实现：[app/measure/domains/pack.py:277](../app/measure/domains/pack.py#L277) · `_timeline()`。

## pack.space · 表情包体积

主v为每次贴纸发送的声明size之和；每个MD5取最大正size，detail列有size的去重图种数、发送总体积、去重总体积、单图size中位/最大/最小。无size不补估；没有个人投影。

实现：[app/measure/domains/pack.py:308](../app/measure/domains/pack.py#L308) · `_space()`。

## emoji.count · 按 emoji 个数

对正文Unicode emoji分簇并按规则归一，剔除不支持的黑白符号/旗帜等，按人累计有效簇个数，非码点数。

实现：[app/measure/domains/emoji.py:89](../app/measure/domains/emoji.py#L89) · `_count()`。

## emoji.top · 最常用 emoji

对有效Unicode emoji簇归一后计频，附不同使用者；个人取自己最多的字形与次数。

实现：[app/measure/domains/emoji.py:108](../app/measure/domains/emoji.py#L108) · `_top()`。

## emoji.mood · emoji 情绪分类

有效emoji按固定类别表映射哭/笑/怒/惊/爱/赞/食/兽/物/杂等，累计次数；个人取最多类，食物/动物不是心理情绪。

实现：[app/measure/domains/emoji.py:118](../app/measure/domains/emoji.py#L118) · `_mood()`。

## emoji.diversity · emoji 多样性

群级将emoji按频次降序，v分前10名、11–30名、其余的出现次数；facts给总次数、种数、前30覆盖份额、基尼和香农熵。个人v为自身emoji字形分布的熵，x给种数/次数，受使用量影响。

实现：[app/measure/domains/emoji.py:132](../app/measure/domains/emoji.py#L132) · `_diversity()`。

## meme.hot · 梗榜

长梗通道先清URL/长ASCII，再归一正文（NFKC、去emoji/标点、小写、去部分尾词），从整句和相邻多token串产候选。统计次数n、人数U、跨度h、出现天数D、整句/句尾份额与凝固度；评分=log2(1+n)×log2(1+U)×[1+log2(1+h)/4+log2(1+D)/4]×固定度²，再做子串抑制及模板/接龙/通用短语/梗/长尾规则分类。本项仅保留梗/通用短语，群级v是次数（不是评分）；个人原正文子串匹配取最常候选的消息命中数。

实现：[app/measure/domains/meme.py:67](../app/measure/domains/meme.py#L67) · `_hot()`。

## meme.long · 长梗榜

在meme.hot同类候选上再加长度≥本项阈值；群级v为出现次数，个人v为最常用长候选的消息命中数；默认可能完全相同。

实现：[app/measure/domains/meme.py:78](../app/measure/domains/meme.py#L78) · `_long()`。

## meme.repeat · 复读榜

正文去所有空白并casefold，按相同键追踪；相邻同文间隔≤window_seconds、夹杂消息≤max_skipped且长度合格便延续事件，条数达到min_event_count保留，不要求必须多人。群级v为段长度，x含去重参与者/起头者/时间；个人v为自己起头的合格段数。

实现：[app/measure/domains/meme.py:112](../app/measure/domains/meme.py#L112) · `_repeat()`。

## meme.chain · 接龙榜

正文去空白并casefold（标点保留），相邻同文时间间隔和夹杂消息数均不超参数即延续，整段同时达到条数与去重人数门槛才算接龙；不要求首末总时长小于window。群级v=段消息数；个人v=自己起头的段数，不是接龙总发言量。

实现：[app/measure/domains/meme.py:126](../app/measure/domains/meme.py#L126) · `_chain()`。

## meme.short · 短梗通道

复用分词/新词统计的短候选，组合邻接token后统计出现次数、人数、前后框架与带链接比例；依min_freq/min_occ/min_senders/min_frame_share/max_link_ratio筛选含中文候选，词典命中仅作特征。群级v=occ；个人对原文子串匹配取最常候选的消息命中数，不宣称自动识别真梗。

实现：[app/measure/domains/meme.py:88](../app/measure/domains/meme.py#L88) · `_short()`。

## meme.numeric · 纯数字串

正则[0-9]{2,}提取连续数字串，累计出现次数occ及整条正文只含该串的次数；裸发率=裸发次数÷occ，按min_occ/min_bare_ratio筛选。群级v=occ；个人原文子串匹配取最多候选的消息命中数，可能含更长数字串的子串，不自动证明是梗。

实现：[app/measure/domains/meme.py:100](../app/measure/domains/meme.py#L100) · `_numeric()`。

## meme.verdicts · 五类判定

将所有长梗候选按梗/接龙/模板/通用短语/长尾等判定计种数；个人v为命中候选最多类别的候选种数，不是该类词总出现次数。

实现：[app/measure/domains/meme.py:139](../app/measure/domains/meme.py#L139) · `_verdicts()`。

## meme.stats · 梗统计

直接输出挖掘器stats中的文档数、候选数、保留/抑制等计数；用于诊断，没有独立群行为公式。

实现：[app/measure/domains/meme.py:162](../app/measure/domains/meme.py#L162) · `_stats()`。

## meme.repeatFollowers · 按被复读次数

读取复读结果的followers映射按人输出被跟随复读的计数；具体事件定义由repeat源参数决定，不是本人跟随次数。

实现：[app/measure/domains/meme.py:189](../app/measure/domains/meme.py#L189) · `_repeat_followers()`。

## meme.repeatInitiators · 按首发次数

读取复读结果initiators映射，按人输出观测到的复读起头事件数；不证明原作者身份。

实现：[app/measure/domains/meme.py:208](../app/measure/domains/meme.py#L208) · `_repeat_initiators()`。

## meme.shortStats · 短梗统计

直接输出短梗挖掘通道stats的输入、候选、筛选等统计，不是另一套短梗排名。

实现：[app/measure/domains/meme.py:173](../app/measure/domains/meme.py#L173) · `_short_stats()`。

## meme.numericStats · 数字串统计

直接输出数字串通道stats，如输入正文数、命中/保留候选数等，不是新内容发现。

实现：[app/measure/domains/meme.py:181](../app/measure/domains/meme.py#L181) · `_numeric_stats()`。

## person.ghost · 装死者

把个人活跃日排序，相邻活跃日差≥设定天数则+1；v为长间隔回归次数，而非不发言人数。

实现：[app/measure/domains/person.py:39](../app/measure/domains/person.py#L39) · `_ghost()`。

## person.roster · 成员名册

按报告成员输出消息数v，x含文字量、活跃天数、首次日期、名字并集、头衔；用于选成员和核对。

实现：[app/measure/domains/person.py:206](../app/measure/domains/person.py#L206) · `_roster()`。

## person.twin · 相似度双子

行为向量含总量/均长/视觉比/表情比/夜间比/引用比/@比/链接比/活跃天数，按参考人群均值标准差归一后算欧氏距离；群级限前N，个人候选更宽，距离越小越像。

实现：[app/measure/domains/person.py:85](../app/measure/domains/person.py#L85) · `_twin()`。

## person.robotLike · 最像机器人

个人所有消息正文strip后摘要去重，v=1−不同正文数÷总消息数；与rec.repetitive相同，空正文也共用一个摘要。

实现：[app/measure/domains/person.py:155](../app/measure/domains/person.py#L155) · `_robot_like()`。

## person.rename · 改名史

从身份索引取群名片/昵称/备注别名集合，v=非空别名数，x含names；没有顺序和变更日期，不是修改次数。

实现：[app/measure/domains/person.py:179](../app/measure/domains/person.py#L179) · `_rename()`。

## person.avatar · 头像映射

按成员输出头像资源映射/可用性等事实；v=0等可能只是占位，无行为统计意义。

实现：[app/measure/domains/person.py:230](../app/measure/domains/person.py#L230) · `_avatar()`。

## person.air · 空气人

发言≤设定上限，且被@与被引用为0时v=1，否则0；不能获知现实存在感，也不能推断未出现在导出中的群成员。

实现：[app/measure/domains/person.py:193](../app/measure/domains/person.py#L193) · `_air()`。

## life.silence · 沉默期

群级扫描相邻消息最大时间差换算小时；个人是自己相邻活跃间隔投影；报告外是否说话不可知。

实现：[app/measure/domains/life.py:81](../app/measure/domains/life.py#L81) · `_silence()`。

## life.revival · 复活事件

相邻消息间隔达到设定小时阈值时，将后条作者计为复活发起者并记时长；个人v为此类事件数。

实现：[app/measure/domains/life.py:97](../app/measure/domains/life.py#L97) · `_revival()`。

## life.cohort · 老人 vs 新人

按首次观测发言日排序将成员分早/中/晚三组，输出各组消息与人数；个人v是自己消息量相对同组人均的变化百分比。

实现：[app/measure/domains/life.py:182](../app/measure/domains/life.py#L182) · `_cohort()`。

## life.curve · 活跃度曲线

报告范围逐日计消息，空日补0；个人v为自己最高发言日条数，x给日期和有发言天数，并非完整个人曲线。

实现：[app/measure/domains/life.py:35](../app/measure/domains/life.py#L35) · `_curve()`。

## life.activePeople · 每日活跃人数

报告范围逐日统计不同发言成员数，空日补0；个人v为自己有发言的自然日数量。

实现：[app/measure/domains/life.py:50](../app/measure/domains/life.py#L50) · `_active_people()`。

## life.concentration · 参与集中度

只对总消息≥10条的日子计算：按成员条数降序取max(1,round(当天人数×20%))人，群级v=其条数÷当天总条数×100。个人v为自己开口的各天中个人条数÷当天全群条数的算术平均（0–1）；个人不受每日10条限制。

实现：[app/measure/domains/life.py:63](../app/measure/domains/life.py#L63) · `_concentration()`。

## life.span · 存活率曲线

个人首末发言日差+1天，群级按1、2–7、8–30、31–90、91–180、181–365、366+分桶；个人v为其跨度天数。

实现：[app/measure/domains/life.py:142](../app/measure/domains/life.py#L142) · `_span()`。

## life.halfLife · 半衰期

报告末日−个人最后活跃日，群级按0、1–7、8–30、31–90、91–180、181+分桶；个人v为该天数，没有半衰期模型。

实现：[app/measure/domains/life.py:154](../app/measure/domains/life.py#L154) · `_half_life()`。

## life.monthlyPeople · 月度活跃人数

按YYYY-MM统计至少发言一次的成员数；个人v为自己发言跨越的不同月份数。

实现：[app/measure/domains/life.py:167](../app/measure/domains/life.py#L167) · `_monthly_people()`。

## life.phase · 生命阶段拐点

群级主v仍是逐自然月消息量，x.change=(本月−上月)÷(上月或1)×100，首月change=0；阈值=max(最小变化,2×包含首月0的变化率均方根)，达阈值标turning，并非注释所说标准差。个人取相邻有记录月份的最大绝对变化率；个人会跳过空月，没有cmp.monthOverMonth的首月过滤。

实现：[app/measure/domains/life.py:204](../app/measure/domains/life.py#L204) · `_phase()`。

## rec.longest · 最长一条

遍历正文长度取全群最大，写时间和摘录；个人v为自己的最大消息长度，不是总字数。

实现：[app/measure/domains/rec.py:35](../app/measure/domains/rec.py#L35) · `_longest()`。

## rec.busiestMinute · 最热闹一分钟

消息按固定分钟桶计数，取最大桶并记录时间；个人v为自己最忙分钟桶条数，不是滑动60秒窗。

实现：[app/measure/domains/rec.py:48](../app/measure/domains/rec.py#L48) · `_busiest_minute()`。

## rec.sameSecond · 一秒多人

消息按时间戳整秒分桶，统计每桶不同作者人数，取最大；个人取自己参与过的最高并发人数。

实现：[app/measure/domains/rec.py:59](../app/measure/domains/rec.py#L59) · `_same_second()`。

## rec.copyPaste · 复制粘贴怪

先在全群按strip后相同正文分组，正文长度与全群重复次数达阈值则保留，再给每条的作者+1；个人v为参与这些重复正文的消息条数。无需本人重复同一正文，也不限接续或时间窗。

实现：[app/measure/domains/rec.py:74](../app/measure/domains/rec.py#L74) · `_copy_paste()`。

## rec.repetitive · 最重复的人

对个人全部消息的strip正文取摘要集合，v=1−集合种数÷所有消息条数；无正文的不同图片/文件被视作同一空文本，是当前缺陷。

实现：[app/measure/domains/rec.py:109](../app/measure/domains/rec.py#L109) · `_repetitive()`。

## rec.topText · 最高频文本

群级strip正文完全相同计频，仅保留次数>1；个人每次重建全群候选，再数自己在候选中的最高频文本；v为自己的命中次数。

实现：[app/measure/domains/rec.py:135](../app/measure/domains/rec.py#L135) · `_top_text()`。

## rec.emojiBomb · 表情轰炸

每人取单条正文Unicode emoji簇数量的最大值；群级facts附全群最高纪录，仅算Unicode，不含QQ表情与贴纸。

实现：[app/measure/domains/rec.py:146](../app/measure/domains/rec.py#L146) · `_emoji_bomb()`。

## rec.imageBurst · 图片连发

对每条普通图片消息开固定秒数向前窗口，统计同一作者在窗口内的图片张数，达阈值则该作者事件数+1；重叠窗口会重复记次。

实现：[app/measure/domains/rec.py:166](../app/measure/domains/rec.py#L166) · `_image_burst()`。

## rec.floodKing · 连续刷屏王

按全群顺序将相同作者连续消息合段，不限时间间隔；达到最少条数的段给作者+1；v是段数，最长段仅在facts，不是按最长连发值排名。

实现：[app/measure/domains/rec.py:205](../app/measure/domains/rec.py#L205) · `_flood_king()`。

## rec.sameMillisecond · 同一毫秒连发

全群相邻两条timestamp_ms完全相同则后条作者+1；不要求两条同一作者，且导出整秒精度会制造大量相同时间。

实现：[app/measure/domains/rec.py:240](../app/measure/domains/rec.py#L240) · `_same_millisecond()`。

## cmp.stability · 榜单稳定度

每个自然月按发言量取topN成员，按人计入榜月份数；不是只统计冠军更换。

实现：[app/measure/domains/cmp.py:52](../app/measure/domains/cmp.py#L52) · `_stability()`。

## cmp.oneDayKing · 一日之王

每位成员每天计消息，全群取最大单人成员日；个人v为自己的单日最高条数。不是累计日冠天数。

实现：[app/measure/domains/cmp.py:87](../app/measure/domains/cmp.py#L87) · `_one_day_king()`。

## cmp.imageTextRatio · 图文比

个人(普通图片+贴纸+QQ表情+商城表情)元素次数÷个人所有消息数；不含Unicode emoji，一条多元素可使比例>1。达到max(5,自适应门槛)才比较；不是含图消息条数占比，也不是字节比例。

实现：[app/measure/domains/cmp.py:114](../app/measure/domains/cmp.py#L114) · `_image_text_ratio()`。

## cmp.dayNight · 昼夜比

个人夜间消息÷个人总条数，与time.night默认相同，但本项参数独立；展示可转换为白/夜占比。

实现：[app/measure/domains/cmp.py:141](../app/measure/domains/cmp.py#L141) · `_day_night()`。

## cmp.monthlyChampion · 月度冠军

每个有记录自然月取消息最多成员，输出冠军、次数等；个人v为成为月冠的月份数，并列规则以当前实现排序为准。

实现：[app/measure/domains/cmp.py:162](../app/measure/domains/cmp.py#L162) · `_monthly_champion()`。

## cmp.monthOverMonth · 环比变化

在观察范围内列相邻自然月，首月起始日超过阈值排除；空中间月按0；v=(本月−上月)÷上月×100，0基线不适用，另有最低样本。个人取有效变化绝对值最大一次。

实现：[app/measure/domains/cmp.py:208](../app/measure/domains/cmp.py#L208) · `_month_over_month()`。

## cmp.halfYear · 前半段 vs 后半段

按报告自然日数取中点，分前半段/后半段；分别求条数/字数/参与人数/人均等并比较百分比；不是自然年半年。个人比自身前后条数。

实现：[app/measure/domains/cmp.py:242](../app/measure/domains/cmp.py#L242) · `_half_year()`。

## cmp.qaRole · 提问/回答角色

仅引用且能定位别人疑似问句的消息形成提问者→回答者边，v为配对次数。所有边均写入，x.eligible按max(2,自适应门槛//4)标合格，全不达标则全放行。个人v为引用别人问句的次数，asked是自己的问句被引用次数，不是全部提问数。

实现：[app/measure/domains/cmp.py:297](../app/measure/domains/cmp.py#L297) · `_qa_role()`。

## cmp.weekly · 周榜

用东八区自然日序号day//7归桶（以Unix日序号锚定的7天，不是周一到周日），群级v为该桶消息数并附参与人数。个人取自己条数最高的桶，x.week从自己首个非空桶开始编号，不等于同一群周次。

实现：[app/measure/domains/cmp.py:368](../app/measure/domains/cmp.py#L368) · `_weekly()`。

## play.undercover · 谁是卧底

个人取长度≥2的分词计频得p，全群质量筛选词频归一得q；v=Σp(w)·ln(p(w)/q(w))，q缺词用1e−9兜底，保留4位小数。个人发言达本项阈值且词出现≥20才求值；两边词表不完全一致，分值受缺词兜底影响，不等同标准同词表KL或真实卧底身份。

实现：[app/measure/domains/play.py:36](../app/measure/domains/play.py#L36) · `_undercover()`。

## play.stickerCup · 表情包大赛

复用贴纸事件按MD5统计发送次数/使用者并给个人最爱，与pack.top同构；大赛只是呈现称呼。

实现：[app/measure/domains/play.py:71](../app/measure/domains/play.py#L71) · `_sticker_cup()`。

## play.mbti · 群内 MBTI

四轴EI=(@次数+引用数)/消息数，SN=≥长文阈值消息数/消息数，TF=(图片+贴纸+QQ表情+商城表情)数/消息数，JP=个人活跃日/全群活跃日。至少4位达标成员，各轴≥中位数取前字母E/S/T/J，否则I/N/F/P，近中位阈值标edge；高长文率实际取S，高视觉率实际取T，与文字端点说明相反。类型在x.type，没有连续分值v；非心理测量。

实现：[app/measure/domains/play.py:116](../app/measure/domains/play.py#L116) · `_mbti()`。

## struct.gini · 发言基尼

成员消息量排序后计算G=2Σ(i·x_i)/(人数·总量)−(人数+1)/人数；空/0值按实现保护，反映份额不均。

实现：[app/measure/domains/struct.py:36](../app/measure/domains/struct.py#L36) · `_gini()`。

## struct.pareto · 二八分布

至少5位有发言成员，按消息降序取max(1,round(人数×20%))人；群级v=头部条数÷总量×100（1位小数），detail列总人数、头部人数、头部条数。round采用Python舍入规则，不是ceil。

实现：[app/measure/domains/struct.py:49](../app/measure/domains/struct.py#L49) · `_pareto()`。

## struct.entropy · 时间熵

24小时消息量归一为p，H=−Σp·log2p；高值表示小时分布更均匀，不代表活跃量更大。

实现：[app/measure/domains/struct.py:72](../app/measure/domains/struct.py#L72) · `_entropy()`。

## struct.hhi · HHI

各成员消息份额p_i的平方和Σp_i²；越集中越大，不能与人数不同的群直接裸比。

实现：[app/measure/domains/struct.py:91](../app/measure/domains/struct.py#L91) · `_hhi()`。

## struct.density · 网络密度

@+引用合并为无向图去自环，同成员对双向只算1边；节点数为ctx.per中的成员数。v=实际无向边数÷[节点数×(节点数−1)/2]，保留5位小数，d转换百分比；detail列节点/实际边/完全图边数。

实现：[app/measure/domains/struct.py:105](../app/measure/domains/struct.py#L105) · `_density()`。

## struct.lengthEntropy · 长度熵

按设定字数宽度给消息长度分桶，对桶消息数算香农熵；并列桶数；受桶宽和样本影响。

实现：[app/measure/domains/struct.py:123](../app/measure/domains/struct.py#L123) · `_length_entropy()`。

## struct.textEntropy · 文本熵

对全群词频归一求香农熵，并列不同词数和出现次数；没有语义信息量定义。

实现：[app/measure/domains/struct.py:142](../app/measure/domains/struct.py#L142) · `_text_entropy()`。

## struct.zipf · 词频 Zipf

取高频前N词，回归log(频次)=斜率×log(名次)+截距；群级行v仍是频次，拟合系数在facts；个人独立对自己的词分布拟合。

实现：[app/measure/domains/struct.py:160](../app/measure/domains/struct.py#L160) · `_zipf()`。

## struct.repeatPower · 复读幂律

将复读事件按段长度分2、3–4、5–9、10–19、20–49、50+桶，v为事件数；未做幂律拟合。个人取参与事件数与最长段等。

实现：[app/measure/domains/struct.py:190](../app/measure/domains/struct.py#L190) · `_repeat_power()`。

## hist.necro · 化石级消息

定位所有引用的更早目标，按引用时间−目标时间取最长天数，并附双方和摘录；个人取自己的发言被延迟引用的最长间隔。

实现：[app/measure/domains/hist.py:52](../app/measure/domains/hist.py#L52) · `_necro()`。

## hist.types · 消息类型演化

按YYYY-MM和标准消息类型计数，v为当月总数，x中各类百分比/次数；个人投影是自己最多消息类型及数量。

实现：[app/measure/domains/hist.py:73](../app/measure/domains/hist.py#L73) · `_types()`。

## hist.system · 系统消息史

从原始可见事件按系统子类型/事件类型计次数及历史信息；个人取与自己相关的系统事件数，不证明完整进退群历史。

实现：[app/measure/domains/hist.py:92](../app/measure/domains/hist.py#L92) · `_system()`。

## cross.cardCrowd · 卡片×人群

按成员计有卡片标题或URL的消息数，share=卡片条数÷自己的总发言数×100；不是先推断某类人口特征。

实现：[app/measure/domains/cross.py:68](../app/measure/domains/cross.py#L68) · `_card_crowd()`。

## cross.replyBond · 回复×关系强度

定位0<延迟≤24小时的非自引用，按有向成员对收集秒数。每对至少3个样本，至少4对合格关系才比较；强度=双向@+引用总次数，≥20为强组。群级v取组内各配对时延中位数的中位数；个人v仅是带目标ID的引用次数（未校验目标/非自引用），不是个人时延。

实现：[app/measure/domains/cross.py:78](../app/measure/domains/cross.py#L78) · `_reply_bond()`。

## cross.lengthCrowd · 长度×人群

达标活跃成员按消息数中位数分多/少两组（并列不拆），每组v=总字数÷总条数；个人为自身均长。

实现：[app/measure/domains/cross.py:107](../app/measure/domains/cross.py#L107) · `_length_crowd()`。

## cross.titleBehavior · 头衔×行为

达标成员按消息身份title是否非空分有/无头衔，两组v为消息总数，x带人数、人均和均长；组规模不同不能只比v。

实现：[app/measure/domains/cross.py:120](../app/measure/domains/cross.py#L120) · `_title_behavior()`。

## cross.botHuman · 机器人×人类

在同一报告消息/成员范围内临时保留机器人，再按检测名单划机器人/人类计数；个人为自己占人类消息份额，机器人标不适用。

实现：[app/measure/domains/cross.py:128](../app/measure/domains/cross.py#L128) · `_bot_human()`。

## cross.deadAirBond · 高低冷场率对比

先按成员相邻消息静默率排序，取最高与最低四分位，再比较相同静默率；差异由分组定义产生，不代表独立关系证据。

实现：[app/measure/domains/cross.py:155](../app/measure/domains/cross.py#L155) · `_dead_air_bond()`。

## cross.timeCrowd · 时段×人群

按固定7个小时段累计消息并附各段贡献成员；个人取自己最多的时段及次数，不是自动学习人群类型。

实现：[app/measure/domains/cross.py:180](../app/measure/domains/cross.py#L180) · `_time_crowd()`。

## cross.emojiHour · 表情×时段

按7时段求(QQ自带表情+商城表情+贴纸)元素次数÷消息数，保留3位小数，不含Unicode emoji；个人取自身该比值最大的非空时段，附该时段样本数。一条多表情可大于1。

实现：[app/measure/domains/cross.py:212](../app/measure/domains/cross.py#L212) · `_emoji_hour()`。

## cross.imageHour · 图片×时段

按7时段求图片数÷消息数；分子可一条多图，非含图消息占比，个人按自己的时段统计。

实现：[app/measure/domains/cross.py:220](../app/measure/domains/cross.py#L220) · `_image_hour()`。

## cross.repeatNet · 复读×人群

同一复读事件成员两两连无向边，权重为共同事件数；节点v为参与复读事件数，排除不足两人的事件。

实现：[app/measure/domains/cross.py:228](../app/measure/domains/cross.py#L228) · `_repeat_net()`。

## cross.typeHour · 类型×时段

7时段各计标准消息类型，输出该段最常见类型的百分比，x带主类型和消息数；个人为自己的最高类型份额时段。

实现：[app/measure/domains/cross.py:248](../app/measure/domains/cross.py#L248) · `_type_hour()`。

## qa.seqGap · seq 缺口

所有原始可用整数seq取[min,max]，缺号=区间长度−不同seq数；缺口占比=缺号÷区间长度，不等于真实丢消息数量。

实现：[app/measure/domains/qa.py:26](../app/measure/domains/qa.py#L26) · `_seq_gap()`。

## qa.emptyRef · 空引用

遍历原始引用消息，目标ID缺失或不在当前已分析msg_by_id中计空引用；解析率=1−空引用÷引用数；筛选也会影响覆盖。

实现：[app/measure/domains/qa.py:51](../app/measure/domains/qa.py#L51) · `_empty_ref()`。

## qa.cardParse · 卡片解析失败

原始标准类型为card的消息中，存在标题或URL视为可解析；解析率=有字段条数÷卡片条数，不校验全部卡片内容。

实现：[app/measure/domains/qa.py:81](../app/measure/domains/qa.py#L81) · `_card_parse()`。

## qa.missingField · 字段缺失

扫描原始消息的seq/正文/发送者/资源等字段，输出缺失或空值次数；不同字段的适用分母需要看详情标签。

实现：[app/measure/domains/qa.py:108](../app/measure/domains/qa.py#L108) · `_missing_field()`。

## qa.videoDuration · 视频时长全 0

检查含视频消息的duration字段，输出视频数、无有效时长数及占比；全0说明字段不可用，不是观看时长为0。

实现：[app/measure/domains/qa.py:142](../app/measure/domains/qa.py#L142) · `_video_duration()`。

## qa.systemShare · 系统消息占比

原始消息is_system计数÷原始总消息数，列系统数/总数/比例；不受娱乐榜单过滤后分母替代。

实现：[app/measure/domains/qa.py:169](../app/measure/domains/qa.py#L169) · `_system_share()`。
