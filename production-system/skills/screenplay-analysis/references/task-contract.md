# 任务输入契约

执行任务使用 `screenplay-analysis-task/v1`。字段结构见 `screenplay-analysis-task.schema.json`。

## 初次分析

- `mode` 为 `initial`。
- `current_episode_ids` 是当前必须完整覆盖的全部已导入分集。
- `prior_episode_ids` 必须为空，`prior_analysis_ref` 必须是空字符串。
- `screenplay_validation_status` 可以是 `skipped`；跳过校验不阻止分析。

## 继承式更新

- `mode` 为 `incremental`。
- `prior_episode_ids` 是当前正式分析已经覆盖的前情范围。
- `current_episode_ids` 只包含本次新导入范围。
- `prior_analysis_ref` 必须指向当前正式分析，不使用多份补充文件作为平行真源。
- 当前正式分析是必须保留的前情，不是允许任意重写的工作草稿。

## 用户输入

- `project_requirements` 可以为空；不为空时作为本轮分析要求。
- `official_setting_refs` 只引用用户确认的官方设定或原作解释。
- `settings.chapter_min_chars` 是防止章节过碎的软约束。

## 执行授权

结构化生产任务必须包含 `execution_authorized: true`。没有执行授权的普通对话只讨论，不产生或修改业务候选。

## 程序预检

Schema 通过后，运行程序仍需确认：

- `current_episode_ids` 与 `prior_episode_ids` 不重叠，并都存在于锁定清单；
- 初次任务覆盖当前全部已导入集；增量任务只包含尚未进入当前正式分析的新集；
- 当前分析、剧本清单和官方设定引用均属于当前项目且可读取；
- 输出校验时使用的任务参数与启动执行时一致。
