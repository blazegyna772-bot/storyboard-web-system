# 任务输入契约

执行任务使用 `project-art-direction-task/v1`，字段结构见 `project-art-direction-task.schema.json`。

## 初次定调

- `mode` 为 `initial`。
- `current_episode_ids` 完整覆盖当前已导入、需要定调的剧本范围。
- `prior_episode_ids` 必须为空，`prior_art_direction_ref` 必须为空字符串。
- `screenplay_analysis_ref` 指向已确认的当前剧本分析。

## 继承式更新

- `mode` 为 `incremental`。
- `prior_episode_ids` 是当前正式美术方案已经覆盖的前情范围。
- `current_episode_ids` 只包含本次新增剧本范围。
- `prior_art_direction_ref` 指向当前正式美术方案。
- 当前正式方案是必须保留的前情，不是允许任意重写的草稿。

## 项目参数与用户要求

- `project_parameters_ref` 指向已锁定的项目参数，例如语言、横竖屏和画面比例；Agent 不修改这些参数。
- `user_requirements` 可以为空；不为空时作为本轮美术分析要求。
- 需要美术与导演协同时，由用户把已经确认的跨部门要求明确写入 `user_requirements`。本任务不把导演视听包作为美术真源。

## 风格库

- `style_library_manifest_ref` 指向本次锁定的美术风格包清单。
- 清单必须为每个包标记 `scope`：`character_asset`、`scene_asset`、`prop_asset` 或 `storyboard_visual`。
- 每个范围只能选择一个与范围匹配的公共包或项目专用包。
- 需要融合时先完整定义一个该范围的项目专用包，再选择它。

## 执行授权

结构化生产任务必须包含 `execution_authorized: true`。没有执行授权的普通对话只讨论，不产生或修改业务候选。

## 程序预检查

程序在调用 Agent 前确认：

1. 初次与增量模式的分集集合和前情字段组合正确；
2. 剧本清单、已确认剧本分析、锁定项目参数和美术风格库清单可读取；
3. 增量模式的当前正式美术方案可读取，且覆盖 `prior_episode_ids`；
4. 风格库中的包 ID 唯一，每个包的 `scope` 有效；
5. 所有输入均位于当前项目授权目录内。
