# 主题 AI 文案契约

主题决定每段文案的位置、用途、字符范围和可用输入。引擎收集已经放置的模块，将精简事实和主题要求打包给模型；用户采用后才写入版面。预览、打开报告和导出均不会调用 AI。

在模块中声明 `aiSlots`，或在清单根级按 renderer 声明共享默认槽位；模块的 `aiSlots` 整体覆盖 renderer 默认，`{}` 表示该模块不启用。每个模块最多六个命名槽位。例如模块声明：

```json
{
  "aiSlots": {
    "commentary": {
      "label": "榜单旁白",
      "position": "after-heading",
      "purpose": "轻松地讲一个本榜单中的观察，不推断性格或因果。",
      "minChars": 10,
      "maxChars": 60,
      "inputs": ["source"],
      "reportFields": ["analyzedMessages", "selectedDays", "participantCount"],
      "maxRows": 12
    }
  }
}
```

根级共享声明的形状是 `aiSlots: {renderer名称: {槽位名: 槽位定义}}`。

- `inputs` 仅可选 `source`（本实例绑定输出）和模块 `inputs` 的别名。个人模块取目标成员的已有个人投影。`reportFields` 仅支持 `scopeMessages / analyzedMessages / selectedDays / participantCount`；不声明的输入不外发。
- 引擎提供指标名、单位、数值、排名与样本状态；列表最多 24 行，截断时带完整长度说明。不会发送昵称、账号、头像、聊天原文、词表或任意附加字符串。本版 AI 用于统计文案，不用于解释具体词语或聊天语义。
- `minChars` 默认 1，`maxChars` 必填，范围为 1–600，按 Unicode 字符计数，包含标点。`maxRows` 默认 12，范围 1–24。
- `position` 是主题实现的定位标识，引擎不注入 DOM。主题必须实际实现所声明的位置，并为长度上限预留空间；半屏、三分屏应声明更短的长度。
- 实例 `copy` 含 `slots / texts / fingerprints`。群聊读取 `instance.copy.texts[""][slotId]`，个人读取 `instance.copy.texts[当前pid][slotId]`。只用文本节点展示，禁止执行模型输出。没有有效结果时保留主题默认文案。
- 生成或手改结果保存在 `options._aiCopy[成员键][slotId] = {text,fingerprint}`。该键由引擎管理，不声明为普通外观选项，不自行编辑指纹。现有保存、撤销、结构物化与导出会携带它；个人版式共用，文案按成员隔离。
- 数据、输入、模块选项或槽位要求变化后，指纹不匹配的旧文案保留在工作台草稿中、停止展示，可重新生成。用户清空文案即可恢复默认。导出只固化有效文案，去掉编辑计划中的 `_aiCopy` 草稿，不含密钥，不依赖模型服务。

编辑器的“AI 文案”读取当前群聊版式或当前预览成员的个人版式。默认只选缺失、过期项，可一键分批生成、重写单模块、查看实际发送的事实、手动修改再采用。请求失败保留原有文案；已完成批次仍可采用，不自动重试产生额外请求。

`starter` 演示两个不同位置的命名槽位，`standard` 展示默认群聊版式和个人故事的接入。验证应覆盖：未生成、上限长度、多槽位、紧凑版式、个人成员切换、数据变化失效和离线静态导出。
