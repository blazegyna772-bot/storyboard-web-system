# 全集剧本分析现行契约

状态：现行唯一依据
正式结构版本：`series-screenplay-analysis/v2`

本文完整定义全集剧本分析的业务目的、输入输出、运行方式、正式写入、修改和校验边界。实现、测试、Agent、Skill、Schema 和前端若与本文冲突，应在同一次修改中统一收敛；带 `v0.1`、`v0.2`、`v0.3` 的旧审核稿和示例仅供追溯，不再作为设计依据。

## 一、业务目的

剧本分析把用户可能没有读过的当前全集剧本，整理成一份可直接阅读、也可被后续阶段消费的故事事实层。它负责回答：故事讲了什么、主题是什么、属于什么故事类型、必要的故事世界是什么、主要人物是谁、每集发生了什么、全剧可以怎样按剧情事实划分篇章。

它不是剧本诊断、剧本改写、导演方案、美术方案、资产提取或资产读取批次规划。分析质量由模型能力、Agent/Skill 设计和提示词工程共同决定，不由程序兜底生成语义内容。

## 二、输入与正式真源

- 剧本事实来源：`artifacts/script_check/episodes/EPxx.txt` 中已锁定的当前正式剧本。
- 补充后续剧本时的前提：当前正式 `artifacts/series/screenplay-analysis.json`。
- 专业任务输入只包含运行模式、本次分集编号、既有分集编号、既有正式分析引用、正式产物语言和用户本次要求。
- 项目设置中只有 `contentLanguage` 进入剧本分析，用于确定正式分析使用中文或英文，不参与剧情语义判断。项目名称、视觉制式、画幅、内容形态、生成参数、项目状态和其他正式产物均不进入本阶段。
- Agent Run 输出先是运行候选；结构和确定性边界通过后，由 App 自动写入同一个正式文件。
- 正式结果始终只有一份：`artifacts/series/screenplay-analysis.json`。不存在并行的新旧分析真源。

当前 `project.json.options` 只保存四项项目标准：`contentLanguage`（正式产物语言）、`contentType`（内容形态）、`aspectRatio`（成片画幅）和 `visualStandard`（视觉制式）。剧本分析只读取 `contentLanguage`；其余字段由对应生产阶段按需读取。

## 三、唯一正式结构

```json
{
  "schema_version": "series-screenplay-analysis/v2",
  "series_analysis": {
    "full_story_synopsis": "全剧梗概",
    "themes": ["主题"],
    "genre_tags": ["故事类型标签"],
    "story_world": "必要故事世界，可为空",
    "characters": [
      {"name": "人物姓名", "profile": "人物小传"}
    ]
  },
  "episode_summaries": [
    {"episode_id": "EP01", "title": "分集标题，可为空", "synopsis": "分集梗概"}
  ],
  "story_arcs": [
    {
      "arc_id": "ARC01",
      "title": "剧情篇章标题",
      "episode_ids": ["EP01"],
      "synopsis": "事实型篇章梗概"
    }
  ]
}
```

| 英文字段 | 中文含义 | 写作边界 |
|---|---|---|
| `full_story_synopsis` | 全剧梗概 | 直接复述当前剧本的主要剧情事实、因果、转折和当前结局，不写抽象分析报告 |
| `themes` | 主题 | 简短主题词或主题短语 |
| `genre_tags` | 故事类型标签 | 当前由 Agent 自由推荐 1 至 4 个短标签；标签库留待后续开发 |
| `story_world` | 必要故事世界 | 只保留理解故事不可缺少的时代、环境或特殊规则；不必要时为空 |
| `characters` | 主要人物 | 只列影响主线、关键关系或重大变化的主要人物 |
| `name` | 人物姓名 | 使用剧本主要称呼，不维护别名字段 |
| `profile` | 人物小传 | 从全集视角说明身份处境、稳定行为逻辑、关键关系、选择和变化，不拆成资产或美术字段 |
| `episode_summaries` | 分集梗概 | 每集一条，写事实、行动、转折和结束状态；可供后续单集制作读取 |
| `story_arcs` | 剧情篇章 | 按剧情自然阶段划分，服务用户阅读和后续剧情上下文，不服务资产读取分批 |
| `arc_id` | 篇章编号 | 由 App 按当前分集顺序确定性写成 `ARC01`、`ARC02`，Agent 和用户不直接编辑 |

正式结构不再包含：核心冲突、目标受众、叙事调性、独立世界规则数组、人物别名、身份字段组、性格标签、阵营、来源位置、待核问题、来源历史、新旧比较、修改理由、冲突比较、资产分批或推荐字数。

## 四、运行规则

### 初次分析

Agent 读取当前全部锁定分集，生成完整的 `series_analysis`、覆盖全部分集的 `episode_summaries` 和覆盖全部分集的 `story_arcs`。App 补写结构版本和篇章编号，然后校验并写入正式文件。

### 补充后续剧本

这里的“补充”是实际工作中先分析了前半部，后来项目又加入后续分集，不是比较两个剧本版本。

- 输入为新增分集和当前正式分析；不要求重新读取旧分集全文。
- Agent 全量重写 `series_analysis`，使其反映当前全部已锁定剧本。
- Agent 只为新增分集生成 `episode_summaries`。
- App 按集号将新增分集梗概并入原数组，未涉及的旧分集梗概原样保留。
- Agent 全量重写 `story_arcs`，覆盖当前全部分集。
- App 按锁定分集顺序规范篇章顺序并重新写入连续 `ARC` 编号。
- 正式文件被直接替换为合并后的当前结果，不保存新旧比较结构。

### 专项修订

- 输入为当前正式分析或待修订候选，以及用户明确提出的修订意见。
- Agent 以既有分析为基线，仅在需要核对事实时定向读取相关剧本，返回修订后的完整当前结果。
- App 继续使用现有正式结构校验并替换基线，不建立差异审核结构。

## 五、职责分工

Agent 和 Skill 负责故事语义质量：读懂剧本、提炼事实、选择主要人物、撰写梗概和划分剧情篇章。App 不用模板、枚举或兜底文字替代这些判断。

App 负责所有二元正确性：锁定输入、选择初次或补充模式、提供当前正式分析、限制输出结构、合并新分集梗概、按顺序写入 `ARC` 编号、校验、落盘、修订记录和前端读取。

## 六、校验边界

程序只检查可以穷尽判断的确定性条件：

- JSON 符合 v2 Schema，字段类型和必填项正确；
- 当前任务要求的分集梗概按集号顺序、不重不漏；
- 剧情篇章按顺序、不重不漏地覆盖当前全部分集；
- 篇章内集号来自当前锁定剧本；
- 主要人物姓名不重复；
- `ARC` 编号由 App 统一生成。

程序不评价梗概是否精彩、人物理解是否深刻、主题是否准确，也不通过关键词枚举推测语义错误。语义质量由 Agent/Skill 与模型承担；只有剧本本身出现已经定义的重大问题时，才进入用户决定流程，普通不确定不阻断正式化。

## 七、人工编辑与会话修正

前端可以直接编辑全剧梗概、主题、故事类型标签、故事世界、人物小传、分集标题与梗概、篇章标题与梗概。保存后仍是同一份正式分析，只增加修订记录，不因人工改字被判无效。

剧本分析会话复用当前会话上下文。普通提问只回答；用户明确要求修改分析时，Agent 只提交被点名字段的最小更新并写回同一正式文件，不重新分析整部剧本。会话不能修改剧本原文、人物姓名、集号、篇章覆盖范围或篇章编号。

正式分析发生修改时，已存在的后续阶段结果仍是正式结果，不被程序判为无效。后续阶段是否需要按新分析更新，应作为提示和显式修订处理；其具体交互在对应阶段梳理时确定。

## 八、实现对应

- 岗位：`production-system/agents/screenplay-analyst.yaml`
- 方法：`production-system/skills/screenplay-analysis/SKILL.md`
- 正式 Schema：`production-system/skills/screenplay-analysis/references/screenplay-analysis-current.schema.json`
- 补充 Schema：`production-system/skills/screenplay-analysis/references/screenplay-analysis-update.schema.json`
- 编排、校验和合并：`server/agent_runtime/series_pipeline.py`
- Run、正式保存和会话修改：`server/agent_runtime/service.py`
- API：`server/api/agent_runtime.py`
- 前端正式结果：`src/components/SeriesFormalOverview.tsx`
