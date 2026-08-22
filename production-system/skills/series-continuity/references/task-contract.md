# 任务与执行契约

任务由 App 锁定，不由 Agent 自行改写：项目标识、模式、剧本与规范场次清单、正式资产目录、正式场记前情、revision 场次范围和用户要求。

`initial` 覆盖全部锁定场次；`incremental` 只追加新范围末尾场次；`revision` 只替换 App 锁定的 `revision_scene_ids`，后续受影响场次只列提醒。

一次 Run 使用同一个场记 Agent 和 Skill，执行策略是 `single_run_scene_ordered`：先调用 `get_series_manifest`，再按 1 至 8 场调用 `read_scene_units` 覆盖允许处理的场次，最后做一次跨场核验；不通过 `read_episode_batch` 重复传输全集正文。必要时可用 `search_series_text` 定向核对。

事实优先级：锁定剧本原文 > 正式资产目录 > 正式剧本分析 > 用户要求。资产目录只提供身份和版本，场次出现及场末状态必须回到剧本确认。

Agent 只输出 changes 和 conflicts；程序元数据、覆盖范围、修订范围、来源引用和模式由 App 注入并校验。
