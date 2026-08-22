# 后端消费契约

后端只消费确认后的 `asset-catalog.json` 和 `continuity-sheet.json`。资产目录提供身份和版本，场记表提供每场出现及场末事实。

按 `scene_order` 遍历正式场次：对本场出现的每个资产继承上一次出现的场末状态；当前行的 `version_id` 作为本场结束版本；当前行的 `state_at_end` 只覆盖出现的字段；为界面和下游生成 `start_version_id/start_state/end_version_id/state_at_end` 派生视图。不把派生起始状态重复写回正式表。

人物不保存持有物副本，由道具行的 `state_at_end.holder_asset_id` 反向汇总。

单集编译消费指定集的场次行、场末事实和派生起始状态。镜头内动作和状态变化由单集导演处理；若跨越场记记录的版本变化，程序提醒拆分生产批次。
