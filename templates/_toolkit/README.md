# 主题工具箱

做一份新主题要用到的东西，全在这里。**不用翻别的目录。**

```
templates/_toolkit/
├─ GUIDE.md              设计规范（12 节，先读这个）
├─ PROMPT.md             给 AI 的提示词（复制粘贴用）
├─ DESIGN-NOTES.example.md   设计意图文档的填写样例
├─ README.md             本文件
└─ dataset/
   ├─ make_corpus.py     合成语料生成器（造数据用）
   ├─ corpus.json        造好的合成语料（3,823 条 / 19 人 / 180 天 / 1.6 MB）
   └─ report.json        跑完整流水线的报告（207 项全有数据 / 400 KB）
```

---

## 三十秒上手

```bash
cd repo

# 1. 看看现有主题长什么样
python -X utf8 tools/preview.py --theme ring --report templates/_toolkit/dataset/report.json --open

# 2. 复制一份当起点
cp -r templates/min templates/mytheme

# 3. 改 templates/mytheme/ 下四个文件（先读 GUIDE.md）

# 4. 校验（0 FAIL 才能交）
python -X utf8 tools/check_theme.py templates/mytheme

# 5. 用真实数据看效果
python -X utf8 tools/preview.py --theme mytheme --report templates/_toolkit/dataset/report.json
```

Windows 上 `cp -r` 换成 `Copy-Item -Recurse templates\min templates\mytheme`。

---

## 四件东西分别解决什么

### 1. 设计规范 — `GUIDE.md`

**写给做主题的人。** 契约（`docs/THEME-CONTRACT.md`）讲系统怎么实现，
这份讲你要做出什么、怎么算做对了。十二节：

气质怎么定 · 屏/背景/模块三层关系 · 模块怎么写 · 默认版式 vs 用户改动 ·
三个 DOM 属性 · 三条不能破的约定 · 移动端先按 390px · 12 原语 payload 键表 ·
校验命令 · 八条验收 · 常见退回原因 · 工具箱其余文件

### 2. 提示词 — `PROMPT.md`

**写给 AI 的。** 复制粘贴即用，附三种使用方式（一次性给全 / 分两轮 / 分四轮）。
里面把硬要求列成了八条可勾选的清单，还有一张「常见退回原因」表 ——
让 AI 在动手前就知道哪些做法会被退。

### 3. 校验器 — `tools/check_theme.py`

十四项静态检查 + 一次真实的默认版式解析。**它不照规范重抄规则** ——
把你的 manifest 当「用户什么都没改」交给 `app.render.layout.build()` 跑一遍，
把 issues 原样报出来。所以它和真实流水线不会漂。

它抓得住的问题（都实测过）：

| 造出来的坏主题 | 校验器说什么 |
|---|---|
| half 模块写成了 full 档 | `FAIL A12「half-dist」是 full 档模块，只能放进 half 背景的槽` |
| 删掉 layout.js 锚点 | `FAIL A2 找不到屏树锚点` |
| option 类型写成 textarea | `FAIL A8 的 type 不在七种之内` |
| uses 里写不存在的项 id | `FAIL A12 不在这个模块能承接的清单里` |

### 4. 数据包 — `dataset/`

**为什么需要它**：真实群聊数据不能进仓库（隐私），但主题开发必须有数据 ——
207 项分析项里只要有一项没数据，那一屏就是空的，你根本看不出画法对不对。

`dataset/report.json` 是**全合成**的：19 个虚构成员、180 天、
书名与梗都编的、头像路径全部抹空。`207/207` 项分析项全部有数据。

三份主题在这份数据上的解析读数：

| 主题 | 屏数 | issues |
|---|---:|---:|
| `ring`（年轮，暖金） | 37 | 0 |
| `grid`（方格，冷青） | 25 | 0 |
| `min`（极简，17 行 CSS） | 9 | 0 |

对照片：这份数据在真实 7 人小群上是 ring 24 屏 / **13 条 issues**（全是「数据里没有某某项」）。
**数据越全，你越能看出自己主题的问题。**

---

## 数据从哪来 / 想改数据怎么办

```bash
# 重跑一遍生成器（约 40 秒）
python -X utf8 templates/_toolkit/dataset/make_corpus.py --report

# 只出语料不跑流水线（快，用来检查语料本身）
python -X utf8 templates/_toolkit/dataset/make_corpus.py

# 换个随机种子（默认 20260501）
python -X utf8 templates/_toolkit/dataset/make_corpus.py --seed 7 --report
```

生成器里每个人物、每段剧情都写在 `MEMBERS` 与 `build()` 里，改文本即可。
**注意**：改语料后必须重跑 `--report`，否则 `report.json` 和 `corpus.json` 会对不上。

**别改的东西**：`MEMBERS` 前 16 位是「日常参与者」，后 3 位（读书小管家 / 江雪 / 孤舟）
是极端形态的载体（机器人 / 空气人 / 冷落者），动了会让对应的分析项失去数据。
详见生成器文件头的注释。

---

## 想用真实数据（不推荐进仓库）

```bash
# 拿一份真群导出，走一遍流水线，再把报告喂给预览
python -X utf8 tools/preview.py --report /path/to/real-report.json --theme ring
```

真实报告可能有很多项没数据（小群尤其）。预览时会看到空白屏 ——
**那是数据不够，不是你的主题写错了。** 判断依据：`check_theme.py` 报的 A12 issues 里
会写明「数据里没有『xxx』这一项」。

---

## 与其它文档的关系

| 文档 | 讲什么 | 什么时候读 |
|---|---|---|
| `GUIDE.md`（本工具箱） | 做主题要做什么 | **动手前** |
| `PROMPT.md`（本工具箱） | 让 AI 做主题 | 想外包给 AI 时 |
| `templates/README.md` | 主题目录结构、render 六步锚点 | 改后端渲染时 |
| `docs/THEME-CONTRACT.md` | 契约 v3 全量（含每条规则的理由） | 想改**契约本身**时 |
| `docs/DATA-CATALOG.md` | 207 项分析项的完整字段表 | 想知道某块能画什么 |
| `docs/TEMPLATE-STANDARD.md` | v2 旧规范（**已作废**） | 不要读 |

---

## 三条最容易踩的坑

1. **`_toolkit` 与 `_shared` 不会被当成主题**。
   后端 `list_templates` 跳过 `_` 与 `.` 开头的目录 —— 所以你在这个目录里放什么都不会污染主题列表。
   你的新主题**必须**放在 `templates/<id>/`，id 匹配 `^[a-z][a-z0-9-]{1,31}$` 且等于目录名。

2. **`report.json` 里 `avatars` 是空对象**。
   生成时用了 `with_avatars=False`（不联网抓头像）。所以本地预览看到的是首字方片，不是碎图 ——
   这是正常的，线上有真实头像包时会显示头像。

3. **`corpus.json` 不是「一个群的真实导出」**，它是 `make_corpus.py` 生成的合成数据。
   想拿它当回归基准可以，但**不要**把它当成「真实场景的代表」——
   真实群聊的分布更不均匀（有人一万条，有人三条）。
