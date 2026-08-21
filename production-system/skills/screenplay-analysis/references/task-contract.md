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

## 修订现有分析

- `mode` 为 `revision`。
- `current_episode_ids` 是当前基线覆盖的分集。
- `prior_episode_ids` 为空；修订基线只通过 `prior_analysis_ref` 表达，不把同一范围重复解释为“既有分集”。
- `prior_analysis_ref` 指向当前正式分析或待修订候选。
- `project_requirements` 是用户明确提出的修订意见，不能为空。
- Agent 以既有分析为基线，只在事实核对需要时定向读取剧本，并返回修订后的完整当前结果。

`project_requirements` 是用户本轮要求；初次分析和补充剧本时可以为空，修订时是明确的矫正意见。任务对象不包含剧情篇章字数、资产分批、来源历史或语义门禁参数。

剧本读取索引只提供当前任务允许读取的集号顺序和正式正文路径。`contentLanguage` 只表示默认台词或配音语言，不进入剧本分析任务，也不决定专业产物的写作语言。视觉制式、画幅、内容形态和其他项目元数据同样不提供给本阶段 Agent。
