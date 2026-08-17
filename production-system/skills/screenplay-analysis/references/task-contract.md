# 任务输入契约

编排器提供 `screenplay-analysis-task.schema.json` 定义的紧凑任务对象。项目编号、剧名、运行编号、来源哈希和正式化状态属于程序职责，不进入专业任务。

## 初次分析

- `mode` 为 `initial`。
- `current_episode_ids` 是当前必须覆盖的全部分集。
- `prior_episode_ids` 为空。
- `prior_analysis_ref` 为空。

## 补充后续剧本

- `mode` 为 `incremental`。
- `prior_episode_ids` 是当前正式分析已覆盖的分集。
- `current_episode_ids` 只包含本次新增分集。
- `prior_analysis_ref` 指向当前唯一正式剧本分析。
- 不要求重新读取旧剧本；当前正式分析承担前情。

`project_requirements` 是用户本轮补充要求，可以为空。任务对象不包含章节字数、资产分批、来源历史或语义门禁参数。
