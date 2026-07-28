# 剧本统筹字段边界

## 原则

- 上一层只补充下一层局部视角容易缺失的信息。
- 越接近当前生产单位，当前原文和当前节点判断优先级越高。
- 上游输出是确定的默认生产信息，但允许下游依据更具体文本局部覆盖。
- 字段只服务范围提示和自然语言投喂，不建立复杂状态机。
- 不把资产 ID 和版本 ID 提前放入剧本统筹。
- 不为低概率、低影响、当前范围能够自行判断的情况增加字段。
- 给人类阅读的风格研判与给 LLM 生产使用的上下文分开；未经人工选择的风格方向不进入下游。

## 保留字段

### 全剧生产定位

```json
{
  "series_narrative": "",
  "genre_analysis": "",
  "world_setting_analysis": "",
  "art_direction_analysis": "",
  "director_direction_analysis": "",
  "style_pack_guidance": "",
  "chapter_map": [
    {
      "chapter_id": "chapter_01",
      "episode_range": "EP01-EP04",
      "chapter_note": "",
      "visual_note": ""
    }
  ]
}
```

前六个文本字段只用于人类审阅。后续统筹节点只接收 `chapter_map`。项目管理中的风格字段仍是占位，不由这次分析直接写入；以后只保存人类确认的风格包选择或正式配置。

### 全集角色约束

```json
{
  "character_constraints": [
    {"target": "", "scope": "", "note": ""}
  ]
}
```

### 全集视觉连续性

```json
{
  "visual_continuity": [
    {"target": "", "scope": "", "note": ""}
  ]
}
```

### 章节生产上下文

```json
{
  "chapter_id": "chapter_01",
  "episode_range": "EP01-EP04",
  "production_context": [
    {"target": "", "scope": "", "note": ""}
  ]
}
```

`production_context` 可以包含人物、关键道具和场景的章内连续性结论，但不增加类型字段，不输出资产清单、资产 ID 或版本 ID。按章资产提取以它替代全集约束作为直接补充输入。

## 已退出剧本统筹的字段

- `series_summary`
- `series_flow`
- `chapter_flow`
- `episode_outline`
- `character_flows`
- `visual_continuities`
- `space_flows`
- `visual_tone_flows`
- `asset_refs`
- `review_notes`
- `chapter_position` 等仅属于旧剧本统筹结构、且无下游价值的阶段标签

这里仅说明剧本统筹阶段的字段边界；分镜等后续管线仍可按自身需要保留 `scene_position` 等局部生产字段。

旧字段不再运行时兼容。已有旧产物需要按当前管线重新生成。
