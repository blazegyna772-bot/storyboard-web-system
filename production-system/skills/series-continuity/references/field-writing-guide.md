# 字段写作规范

`scene_id`、`episode_id`、`scene_order`、`source_ref`、`script_unit_count` 原样使用 App 场次清单；`scene_title` 保留原场标题；`time_relation` 只写 `continuous`、`discontinuous`、`unknown`。

`asset_id` 必须来自正式资产目录，`version_id` 必须属于该资产，表示本场结束时使用的版本。本场出现资产必须列出，即使只是继承上一场版本。

`state_at_end` 只写仍成立的可见事实；字段值不能为空、“正常”或“默认”。清除道具持有人使用 `holder_asset_id: null`，不确定时省略并写提醒。

`spatial_relations` 只记录原文明确或确定推导的关系，例如“道具在人物领口内”“人物位于门旁”。写清主体、关系、对象或位置和原文证据；不知道就不写，不代替导演决定调度。

证据尽量保留短原句，来源指向锁定剧本。连续性不自洽写非阻断 `continuity_break`，说明发现、影响和建议；无法确定正式资产或版本才设置 `blocking: true`。
