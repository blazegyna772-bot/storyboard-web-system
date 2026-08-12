# 剧本分析师全集部分 v0.1（历史审核稿）

> 本稿已被 `screenplay-analyst-series-review-v0.2.md` 取代，仅保留第一次审核时的方案和问题。

> 本审核单元同时定义 Agent 全集模式、`screenplay-analysis` Skill、初次/增量输出结构与模板。未接入运行器，未修改现有业务代码，未设计单集 Skill。

## 1. 本次交付

- Agent：`production-system/agents/screenplay-analyst.yaml`
- Skill：`production-system/skills/screenplay-analysis/SKILL.md`
- 输入契约：`references/screenplay-analysis-task.schema.json`
- 初次输出：`references/screenplay-analysis-baseline.schema.json`
- 增量输出：`references/screenplay-analysis-addendum.schema.json`
- 两个可校验样例：`assets/baseline-template.json`、`assets/addendum-template.json`

## 2. Agent 职业边界

`screenplay-analyst` 仍是长期专业岗位，不等于一次全集任务：

- 当前完成 `series-analysis` 模式；
- 保留 `episode-production-support` 模式，但不设计其 Skill 和字段；
- 以后进入单集阶段时，再根据已确认全集产物完善单集支持。

全集模式只负责故事、人物、关系、分集梗概、章节和后续资产阅读范围，不负责资产身份、版本、状态、导演、美术、分镜或提示词。

## 3. 初次输出结构

| 部分 | 主要内容 | 下游用途 |
| --- | --- | --- |
| `source` | 本次剧本范围、用户要求、官方设定引用和分析参数快照 | 审计本次分析依据 |
| `series_analysis` | 故事概要、核心矛盾、叙事推进、主题、人物和关系 | 导演、美术和后续单集故事上下文 |
| `episode_summaries` | 逐集剧情梗概、主要人物、主要场景名称 | 单集信息包和人工浏览 |
| `chapters` | 章节范围、简介、人物身份阶段、主地图和边界理由 | 全集组织和单集所属章节 |
| `asset_reading_plan` | 一个或多个完整章节组成的阅读批次 | art-director 的内部阅读建议，不进入单集 |
| `issues` | 事实冲突、不确定解释、来源缺口 | 专项复核和人工处理 |

## 4. 增量输出结构

增量不返回“更新后的全量分析”，而是保存独立补充：

- 明确引用已有基线、补充和旧集范围；
- 只输出全剧分析补充、人物或关系补充；
- 分集梗概只包含新增剧集；
- 章节只包含新增范围；延续旧章节时通过引用表达，不修改旧章节；
- 新内容与旧结论冲突时形成待人工处理项；
- Schema 中没有更新、替换或删除旧记录的操作。
- 证据明确区分剧本原文与用户确认的官方设定；章节和批次参数随结果留档。

这样符合“老的一批已进入制作，新导入分析不得自动改变已有结论”的最高级规则。

## 5. 与第二套的对比

| 项目 | 第二套 | 当前草案 | 原因 |
| --- | --- | --- | --- |
| 全剧故事、人物、关系、动机、弧光 | 有 | 保留并结构化 | 继续作为导演等岗位的编剧视角输入 |
| 分集输出 | 梗概、功能、前后承接、所属阶段、钩子意义 | 只保留剧情梗概、主要人物和主要场景 | 按已确认框架收敛，不承担生产策略判断 |
| 视觉语义锚点 | 单独输出 `visual-anchors` | 删除 | 不让剧本分析师预判资产身份或版本 |
| 幕、篇章或阶段 | 自然划分，供下游参考 | 明确为连续章节，主要依据身份阶段和主地图变化 | 服务当前全集到资产的主链 |
| 资产分批 | art-director 按体量处理 | screenplay-analyst 给章节组合式阅读建议，art-director 仍可自主回读和调整 | 阅读计划不是调用、落盘或资产判断边界 |
| 增量 | 读取已有产物更新 | 基线与补充物理分开，只追加不覆盖 | 保护已经进入制作的旧范围 |
| 原文回查 | 要求回查校正稿 | 允许随时回读项目内全集或局部原文 | 使用 Codex CLI 默认自主能力 |
| 单集职责 | 提供单集全剧坐标并答疑 | 只保留未来单集支持模式，不在本轮定字段 | 单集阶段以后再设计 |

## 6. 与当前第一套实现的关系

当前 `story_map` Prompt 同时输出剧本、导演和美术内容。本草案把职责拆回专业边界：

- 剧本分析师不再输出 `art_direction_analysis`、`director_direction_analysis` 或风格包建议；
- 当前 `story_map`、`character_summary`、`continuity` 仍保持现状；
- 本轮不替换现有节点，也不做迁移；
- 等四个全集 Agent 审核完成后，再统一设计现有节点如何迁移或退场。

## 7. Runner 现状

现有正式产品已经通过隔离 `CODEX_HOME`、禁用个人 Skills/插件/其他 MCP，并只开放 `series_context`，形成较强的项目外信息隔离。

当前仍有两个未接入点：

1. Runner 没有 `series-screenplay-analysis` 阶段；
2. Runner 禁用了全部 Skills，尚未支持只加载项目白名单 Skill。

这些不在本轮审核前修改。当前内容确认后，再设计最小接入和隔离验证。

## 8. 请审核的判断

1. 是否保留 `themes`（全剧主题）。它记录作品想表达的核心命题，例如权力、复仇、成长或亲情；另一种做法是只保留故事概要、核心冲突和叙事推进，不单列主题。
2. 人物是否同时保留 `biography`（人物小传/剧情相关背景）、`motivation`（人物动机）和 `arc`（人物弧光/人物在全剧中的变化）。需要判断这三项是否都对后续导演分析有用，还是存在重复，可以合并或删减。
3. 是否保留独立的 `relationships`（重要人物关系）结构。也就是把人物之间的关系及其变化单独记录，还是只分散写在各自的人物小传中。
4. 每条 `episode_summaries`（分集梗概）是否必须至少填写一个 `main_characters`（主要人物）和一个 `main_locations`（主要场景）。如果某一集确实没有明确主要人物或主要场景，是否允许为空。
5. `division_basis`（章节划分依据）是否只需要三个字段：`character_identity_phase`（主要人物身份阶段）、`main_map`（主要活动地图/核心场景范围）、`boundary_reason`（为什么从这里划分新章节）。需要判断这三项能否解释所有章节边界。
6. `asset_reading_plan`（后续资产提取的剧本阅读分批建议）由谁决定：剧本分析师根据章节和推荐字数先给出分批方案，还是剧本分析师只划章节，由 `art-director`（美术指导/资产提取 Agent）读取后自行分批。
7. 增量导入是否采用 `baseline + addenda`（一份初始分析基线＋多份不可覆盖的后续补充）保存。这样旧分析不被重写，新导入剧本只产生新的补充记录；代价是读取完整结论时需要按顺序合并基线和补充。
8. 新增剧本在剧情上仍属于旧章节时，是否使用 `continuation_of_chapter_id`（延续自哪个旧章节）建立关联，同时为新增范围保存一条新的章节片段，而不扩大或修改已经确认的旧章节记录。

以上判断确认前，本单元保持 `review-draft`，不接运行器，也不成为正式业务真源。
