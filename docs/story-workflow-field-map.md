# 剧本统筹字段图谱

```mermaid
flowchart LR
  script["校检真源"] --> positioning["全剧生产定位"]
  positioning --> human["人类阅读风格研判"]
  positioning --> map["chapter_map"]
  map --> char["全集角色生产约束"]
  map --> visual["全集视觉连续性约束"]
  script --> char
  script --> visual
  char --> context["全集生产约束"]
  visual --> context
  context --> chapter["章节生产上下文"]
  script --> chapter
  chapter --> assets["按章资产提取"]
  script --> assets
  chapter --> episode["按集分镜生产"]
  assets --> episode
```

## 字段映射

| 节点 | 主字段 | 说明 |
|---|---|---|
| 全剧生产定位 | `series_narrative` 等风格研判字段 | 只供人类阅读和选择预设风格包 |
| 全剧生产定位 | `chapter_map` | 唯一进入后续统筹节点的部分；程序验证全集完整、连续覆盖 |
| 全集角色生产约束 | `character_constraints` | 跨章角色事实和身份逻辑生产结论 |
| 全集视觉连续性约束 | `visual_continuity` | 关键道具和场景跨章、跨集状态链 |
| 章节生产上下文 | `production_context` | 本章人物、关键道具和场景的高风险跨集生产信息 |

三类上下文条目统一使用最小结构：

```json
{
  "target": "对象",
  "scope": "EP01-EP04",
  "note": "已经完成语义判断的自然语言生产信息"
}
```

`target` 用于阅读和定位，`scope` 是范围提示，`note` 是已经完成判断的生产信息。章节节点接收全部全集约束并结合当前章节全文判断适用性，程序不按 `scope` 删除条目，也不把自然语言继续拆成复杂状态机。按章资产提取只读取当前章的 `production_context`，不再直接读取全集约束。
