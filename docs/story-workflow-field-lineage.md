# 剧本统筹字段运行路线

本文记录当前剧本统筹的唯一运行路线。旧的 `series_summary`、`chapter_flow`、`episode_outline` 等结构不再参与运行。

## 管线

```text
校检真源
  -> 全剧生产定位
       -> 人类阅读风格研判
       -> 生产章节划分
  -> 全集角色生产约束 / 全集视觉连续性约束（并行）
  -> 全集约束完整输入各章节
  -> 各章节生产上下文（并行）
  -> 按章资产提取 / 按集分镜生产
```

## 优先级

```text
当前范围原文和当前节点判断
  > 上游补充信息
```

- 当前文本信息充分时，当前节点可以局部覆盖上游。
- 当前文本信息不足时，继承上游相关信息。
- `scope` 是范围提示，不由程序据此删除全集信息；章节节点结合本章全文判断适用性。
- 不设置默认人工审核关卡。

## 全剧生产定位

文件：`artifacts/story_workflow/story_map.json`

| 字段 | 用途 |
|---|---|
| `series_narrative` | 全剧阶段推进的简短阅读说明 |
| `genre_analysis` | 供人阅读的题材、类型气质和受众体验判断 |
| `world_setting_analysis` | 供人阅读的时代、地域、社会环境和世界规则判断 |
| `art_direction_analysis` | 供人阅读的美术方向建议 |
| `director_direction_analysis` | 供人阅读的导演方向建议 |
| `style_pack_guidance` | 供人选择预设风格包的参考，不是最终 AI 关键词 |
| `chapter_map[].chapter_id` | 程序按顺序生成的章节编号 |
| `chapter_map[].episode_range` | 本章连续集数范围 |
| `chapter_map[].chapter_note` | 本章主要剧情阶段、人物群体或主场域 |
| `chapter_map[].visual_note` | 本章主要地图、角色群体或成批视觉资产状态说明 |

程序校验全集完整覆盖、无遗漏、无重复、无倒序。

风格研判只供人类理解项目并选择预设风格包。角色约束、视觉连续性、章节上下文、资产提取和分镜节点都不读取这些字段，只读取 `chapter_map`。如果以后需要混合风格包或生成模型敏感的全局关键词，应在人工选定风格包后使用独立的小型转换节点完成。

## 全集角色生产约束

文件：`artifacts/story_workflow/character_summary.json`

```json
{
  "character_constraints": [
    {
      "target": "阿青",
      "scope": "EP21-EP24",
      "note": "阿青处于入狱服刑阶段，使用囚服版本。"
    }
  ]
}
```

只保存跨章角色事实、身份逻辑和角色版本生产约束，不保存资产 ID。

## 全集视觉连续性约束

文件：`artifacts/story_workflow/continuity.json`

```json
{
  "visual_continuity": [
    {
      "target": "主角养的花",
      "scope": "EP03-EP07",
      "note": "EP03开始养花；EP05随主角搬入学校；EP05至EP06保持红布遮盖；EP07揭开红布。"
    }
  ]
}
```

只保存高风险的关键道具和场景跨章、跨集状态，不保存普通资产清单和泛化影调。

## 章节生产上下文

文件：`artifacts/story_workflow/chapter_summary/chapter_summary_XX.json`

```json
{
  "chapter_id": "chapter_02",
  "episode_range": "EP08-EP13",
  "production_context": [
    {
      "target": "阿青",
      "scope": "EP08-EP10",
      "note": "阿青已经知道真相，但继续伪装不知情。"
    }
  ]
}
```

章节层重新核对本章内的人物身份、认知、关系、表演状态，以及关键道具和场景的跨集连续性。它只保存单集或单次资产提取容易遗漏的高风险结论，不输出完整资产清单，也不决定资产 ID 或版本 ID。

## 下游读取

按章资产提取读取：

```text
本章剧本 + 本章生产上下文 + 前面章节已确认的资产索引
```

按集生产读取：

```text
本集剧本 + 章节生产上下文 + 已确认资产真源
```
