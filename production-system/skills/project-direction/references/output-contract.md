# 输出契约

输出一份当前完整的项目导演结果：

- `direction_brief`：全剧稳定适用的项目导演总指导。
- `arc_guidance`：按正式剧情篇章顺序组织的篇章导演指导。

每条篇章导演指导包含：

- `arc_id`：Agent 从正式剧本分析的 `story_arcs` 原样复制的剧情篇章编号；App 校验一致性，不替 Agent 生成。
- `guidance`：本篇章需要补充给单集导演的全剧导演语境。

`arc_guidance` 必须与正式剧本分析中的 `story_arcs` 顺序一致、不重不漏，每个正式篇章恰好一条。篇章中实际重要的人物和关系直接写入 `guidance`，不另建人物阶段或适用人物列表。

结构以 `project-direction-current.schema.json` 为准。
