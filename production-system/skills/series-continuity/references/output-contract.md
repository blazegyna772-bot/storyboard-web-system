# 输出与正式真源契约

候选包含 `append_scenes`、`replace_scenes`、`affected_following_scene_ids` 和 `conflicts`。后续影响范围不表示授权改写。

每场保存 App 锁定的基础信息、实际出现的主场景/人物/道具及正式 `asset_id + version_id`、可选 `state_at_end`、可选的剧本明确空间关系，以及 `time_relation`（`continuous`、`discontinuous`、`unknown`）。

`version_id` 表示本场生命周期结束时使用的版本；Agent 不输出场内版本切换流水、起始锚点或 `after_script_order`。正式结构仍同时保留 `asset_id`，由 App 校验版本归属。

每条冲突只允许绑定一个待裁决对象；多个独立资产或版本必须拆成多条冲突，避免一次裁决误伤不同身份。

非自洽、时间关系未知、空间事实不完整默认是非阻断提醒。只有无法引用正式资产或版本，或多个选择会改变生产结果，才阻断。

通过校验且没有阻断冲突后，App 自动物化唯一 `continuity-sheet.json`。证据、冲突、裁决和修订历史保存在候选、Run 和元数据中，不重复写入正式表。
