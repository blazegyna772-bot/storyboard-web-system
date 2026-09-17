# 技术架构

> 状态：`v0.2.0` 现行架构。旧的 `series_summary`、`chapter_flow`、`episode_outline` 不再参与运行。

## 架构目标

- React 前端负责操作和审阅。
- FastAPI 后端负责文件、LLM、生图、管线和日志。
- Rulepack 保存 Prompt 和输出约束。
- Providerpack 保存可替换的模型供应商配置。
- 项目目录中的 JSON、文本和图片保存业务真源。
- 每次 LLM 调用保留输入、输出、规则版本和错误日志。

## 当前技术形态

- 前端：React + TypeScript + Vite。
- 后端：FastAPI。
- 持久化：本地项目目录 + JSON + 文本 + 图片。
- 模型协议：OpenAI Chat Completions / Responses 兼容接口。
- 当前生产终点：资产生图提示词、视频分块和视频提示词。

系统暂未接入视频模型，也没有通用数据库或异步任务队列。

## 模块边界

```text
server/
  api/              HTTP 接口
  projects/         项目根目录、扫描、创建、删除和保存
  script_import/    TXT、Markdown、DOCX 文本提取
  script_check/     分集校检、程序检查和校检真源
  story_workflow/   剧本统筹、分镜统筹和视频提示词
  assets/           资产记录、真源、提示词和图片
  llm/              文本模型统一调用
  llm_providers/    文本供应商实例
  image_providers/  图片供应商适配
  rulepacks/        Prompt 扫描
  logs/             LLM、生图和任务日志
  storage/          JSON 读写
  core/             路径和基础配置
```

前端不直接读写项目文件，不在组件中硬编码 Prompt 或 API Key。普通文本调用与 Codex CLI Agent 使用独立 Provider 配置；Agent Key 只保存在本机后端设置，启动隔离 Codex 进程时通过环境变量注入。

## 剧本真源链

```text
导入全集
  -> input/episodes/*.txt
  -> 跳过校检：复制原始分集稿
     或执行校检：LLM 逐集生成，人工选择采用或忽略
  -> artifacts/script_check/episodes/*.txt
  -> 所有后续管线
```

规则：

- `input/episodes/*.txt` 是原始分集稿，不覆盖。
- `artifacts/script_check/episodes/*.txt` 是后续唯一剧本真源。
- 首次确认真源前锁定后续页面。
- 真源缺失或失效时，下游阻断，不回退读取项目索引或原始稿。
- 后续手动保存校检稿不会自动触发下游重跑。

## 当前八节点工作流

```text
全剧生产定位 story_map
  ├─> 全集角色生产约束 character_summary ─┐
  └─> 全集视觉连续性约束 continuity ──────┤
                                           v
                                  章节生产上下文 chapter_summary
                                           v
                                      单集概要 episode_summary
                                           v
                                      场次概要 scene_summary
                                           v
                                        分块规划 storyboard_design
                                           v
                                      视频提示词 video_prompt
```

页面归属：

- 剧本统筹：`story_map`、`character_summary`、`continuity`、`chapter_summary`。
- 分镜统筹：`episode_summary`、`scene_summary`、`storyboard_design`。
- 视频生成：`video_prompt`。

节点定义以 `server/story_workflow/service.py` 的 `NODES` 为准。

## 节点职责

### 全剧生产定位

输入全集剧本和可选目标章节数。输出：

- 供人阅读的题材、世界、美术、导演和风格包研判；
- `chapter_map` 生产章节划分。

只有 `chapter_map` 进入后续统筹节点。风格研判不会自动写入项目风格配置，也不直接投喂下游生产。

### 全集角色生产约束

输入全集剧本和 `chapter_map`。输出 `character_constraints`，只记录跨章角色事实、身份逻辑和明确版本约束。

### 全集视觉连续性约束

输入全集剧本和 `chapter_map`。输出 `visual_continuity`，只记录高风险关键道具和场景的跨章、跨集状态链。

角色约束和视觉连续性互不依赖，可以并行执行。

### 章节生产上下文

输入当前章节全文以及完整的角色、视觉连续性约束。各章节可以并行执行。

输出 `production_context`：当前章内按集生产或按章资产提取容易遗漏的跨集人物、关键道具和场景信息。当前章节原文和本章判断优先于上游补充信息。

### 单集概要

输入本集剧本、当前章节生产上下文、相邻集信息和资产真源索引。当前竖屏短剧默认采用集场一体模式；长集或横屏项目可使用集场分开模式。

### 场次概要

输入本场剧本、当前单集概要、相邻场信息和资产真源索引。输出场级信息流和本场资产引用。

### 分块规划

输入本场剧本、当前场次概要和资产真源索引。按原文连续范围切成不超过 15 秒的视频块，保存 `source_text`、估时、结束状态、块级变化和 `asset_refs`。

### 视频提示词

输入当前分块规划、当前场次概要和上一块提示词。LLM 只生成逐块动态提示词，不重新路由资产；后端把分块中的 `asset_refs` 继承到视频提示词产物。

支持整场、当前块和连续区间重跑。当前终点是提示词，不调用视频模型。

## 上下文优先级

```text
当前生产范围的剧本原文和当前节点判断
  > 上游补充上下文
```

- 上游负责补充局部范围看不到的信息。
- 越接近集、场和块，当前原文判断优先级越高。
- 剧本统筹的 `scope` 只作为 LLM 范围提示，程序不据此筛掉全集约束。
- 章节生产上下文完成后，资产提取和按集生产直接读取本章上下文，不再重复读取全集约束。

## 资产真源链

```text
章节剧本 + 章节生产上下文 + 同类已有资产索引
  -> 角色 / 场景 / 道具分别执行
  -> 每类内部按章节串行
  -> records/{kind}_extract.json
  -> true_sources/{kind}.json
  -> 候选图 / 真源图
```

- 三类由三个按钮分别启动，互不锁定。
- 同一类别必须按章串行，下一章使用上一章形成的同类索引。
- 每章完成写检查点；整类全部完成并校验后才发布正式文件。
- 默认保留已有 ID 和图片；覆盖模式重建当前类别。
- 手动新增、删除和编辑直接更新当前资产真源。
- 角色另有视觉设计与生图提示词生成；场景和道具的提示词扩展尚未实现。

当前集、场、块的资产引用分散在对应节点产物中。集中式资产使用索引仍是未实施方案，见 `asset-usage-index-plan.md`。

## 项目文件边界

```text
project.json                              项目元数据和轻量索引
input/episodes/*.txt                     原始分集稿
artifacts/script_check/episodes/*.txt    校检真源
records/*_extract.json                   资产提取记录
true_sources/characters.json             角色真源和版本
true_sources/scenes.json                 场景真源和版本
true_sources/props.json                  道具真源和版本
assets/candidates/...                    候选图
assets/true_sources/...                  真源图
artifacts/story_workflow/story_map.json  全剧生产定位
artifacts/story_workflow/chapter_summary/chapter_summary_XX.json
artifacts/story_workflow/episode_summary/EPxx.json
artifacts/story_workflow/scene_summary/EPxx_SCxx.json
artifacts/story_workflow/storyboard_design/EPxx_SCxx.json
artifacts/story_workflow/video_prompt/EPxx_SCxx.json
```

业务 JSON 与运行元信息分离：

- `{scope}.json` 只保存可被下游读取的业务输出。
- `{scope}.meta.json` 保存状态、更新时间、输入摘要、原始响应和错误。
- 完整调用 messages、模型、地址、字数、耗时和错误进入本机日志。

## Rulepack

当前工作流 Prompt：

```text
story_workflow_story_map/prompt.md
story_workflow_character_summary/prompt.md
story_workflow_continuity/prompt.md
story_workflow_chapter_summary/prompt.md
story_workflow_episode_summary/prompt.md
story_workflow_episode_summary_integrated/prompt.md
story_workflow_scene_summary/prompt.md
story_workflow_storyboard_design/prompt.md
story_workflow_video_prompt/prompt.md
```

不存在 `story_workflow_series_summary`。Prompt 变更必须保留版本和调用日志。

## `v0.2.0` 未实现或暂不开发

- 集中式资产使用索引及资产变更后的局部重算。
- 场景、道具的完整视觉设计与生图提示词节点。
- 通用异步任务队列和后台调度。
- 视频模型调用、视频候选和视频结果管理。
- 数据库、权限、完整版本 diff 与回滚。
- 完整交付导出和桌面打包。
