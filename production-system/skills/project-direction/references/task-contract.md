# 任务输入契约

执行任务使用 `project-direction-task/v1`。字段结构见 `project-direction-task.schema.json`。

## 初次定调

- `mode` 为 `initial`。
- `current_episode_ids` 是当前必须完整覆盖的全部已导入分集。
- `prior_episode_ids` 必须为空，`prior_direction_ref` 必须为空字符串。
- `screenplay_analysis_ref` 必须指向已确认的当前剧本分析。

## 继承式更新

- `mode` 为 `incremental`。
- `prior_episode_ids` 是当前正式导演方案已经覆盖的前情范围。
- `current_episode_ids` 只包含本次新导入范围。
- `prior_direction_ref` 必须指向当前正式导演方案。
- 当前正式方案是必须保留的前情，不是允许任意重写的草稿。

## 用户要求与风格库

- `user_requirements` 可以为空；不为空时作为本轮导演分析要求。
- `style_library_manifest_ref` 指向本次锁定的公共导演视听风格包清单。
- Agent 只能选择清单中存在的一个公共包；需要融合时先在本次候选中完整定义一个项目专用包，再选择该包。
- 不接收独立摄影风格包或表演风格包。
- 本任务不接收台词语速、生成时长、美术关键词或视频模型参数。

## 执行授权

结构化生产任务必须包含 `execution_authorized: true`。没有执行授权的普通对话只讨论，不产生或修改业务候选。

## 程序预检查

程序在调用 Agent 前确认：

1. 分集集合不重复，初次与增量模式字段组合正确；
2. 剧本清单、已确认剧本分析和公共风格库清单可读取；
3. 增量模式的当前正式导演方案可读取，且覆盖 `prior_episode_ids`；
4. 所有输入均位于当前项目授权目录内。
