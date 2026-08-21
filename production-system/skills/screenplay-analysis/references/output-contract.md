# 输出字段契约

正式剧本分析只有一份，结构版本为 `series-screenplay-analysis/v2`。

Agent 生成态只包含下列三个专业字段；App 负责写入 `schema_version`，补充剧本候选另由 App 写入 `artifact_type`，并为 `story_arcs` 写入 `arc_id`。生成态不是第二份真源。

## 全剧分析 `series_analysis`

- `full_story_synopsis`：全剧梗概。
- `themes`：简短主题数组。
- `genre_tags`：一至四个故事类型标签。
- `story_world`：理解剧情因果所需的故事世界，可为空。
- `characters`：主要人物数组；每项只有 `name`（姓名）和 `profile`（人物小传）。

## 分集梗概 `episode_summaries`

- `episode_id`：集号。
- `title`：剧本明确提供的正式标题，没有时为空。
- `synopsis`：事实型分集梗概。

初次分析覆盖全部分集；补充剧本时只输出新增分集。App 保留未变化的旧分集梗概并按集号确定性合并。

## 剧情篇章 `story_arcs`

- `arc_id`：App 按当前分集顺序写入的篇章编号，Agent 不生成。
- `title`：篇章标题。
- `episode_ids`：本篇章连续包含的分集。
- `synopsis`：事实型篇章剧情梗概。

初次和补充剧本时都输出当前完整剧情篇章。App 依据锁定分集清单排序、检查连续覆盖并写入 `ARC01`、`ARC02`。

修订既有正式分析或候选时，仍按正式结构返回一份完整当前结果，由 App 替换修订基线；不返回字段补丁或新旧差异结构。

## 正式化

Agent 结果是待 App 校验、合并和正式写入的运行候选，不代表等待人工转正。结果通过 JSON 结构、字段类型、集号存在性、分集覆盖和篇章连续覆盖检查后，由 App 自动写入同一份正式文件。程序不判断梗概、人物、主题或篇章划分的语义质量。

补充剧本时，App 用新的 `series_analysis` 和 `story_arcs` 替换旧内容，并将新的 `episode_summaries` 合并到旧数组。没有旧值、新值、修改原因、问题数组或差异审核结构。
