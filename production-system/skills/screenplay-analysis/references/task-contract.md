# 任务输入契约

编排器按 `screenplay-analysis-task.schema.json` 生成一个紧凑任务对象，只向本 Skill 提供完成专业分析所需的信息。执行授权、项目归属、真源哈希、输入门禁和工具权限由编排器处理，不进入该对象。

## 初次分析

- `mode` 为 `initial`。
- `current_episode_ids` 是当前必须完整覆盖的全部已导入分集。
- `prior_episode_ids` 必须为空，`prior_analysis_ref` 必须是空字符串。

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
