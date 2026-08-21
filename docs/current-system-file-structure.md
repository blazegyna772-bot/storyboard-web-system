# 当前系统文件结构

> 状态：2026-08-15 **临时现行基准**。全集阶段尚在逐项梳理，本文先统一当前理解，不代表最终目录已经冻结。

## 维护声明

- 当前开发、排查和讨论暂时以本文为目录基准。
- 全集阶段全部梳理完成后，统一复核代码目录、动画项目目录和文档目录。
- 届时删除已经确认退出的旧结构，合并重复职责，并同步修改本文。
- 在完成该轮复核前，只标记过渡结构，不因本文的分类擅自删除现有文件。

## 先区分两个“项目”

系统里有两种完全不同的目录：

1. **App 开发工程**：程序代码、Agent、Skill、Prompt 和文档。
2. **动画生产项目**：用户创建项目后保存的剧本、正式产物、运行记录和媒体文件。

开发工程决定“系统怎样工作”；动画生产项目保存“某一部作品生产出了什么”。二者不能混为一套真源。

## 零、整个研究工作区

工作区最外层也保留了研究资料和旧原型，当前应这样理解：

```text
字字动画研究/
├─ implementation/storyboard-web-system/   当前正式产品开发工程
├─ build/source-review/
│  ├─ storyboard-web-system/                旧源码审阅副本，不参与运行
│  └─ qiying-aigc/                          Agent + Skills 探索基线，只按切片吸收
├─ series_app/                              研究原型，不继续作为正式产品扩建
├─ typetale_plugin/                         旧字字插件/适配研究，不是内部架构真源
├─ docs/                                    字字研究、对标和产品边界资料
└─ tests/                                   外层研究验证
```

日常产品开发只进入 `implementation/storyboard-web-system/`。其他目录可以提供证据或参考，但不能直接反向定义正式产品的数据模型。

## 一、App 开发工程

正式产品代码基础是 `implementation/storyboard-web-system`：

```text
storyboard-web-system/
├─ src/                         React 前端
│  ├─ components/              页面和界面组件
│  ├─ lib/                     前端数据类型、API 客户端和确定性处理
│  └─ main.tsx                 页面装配、全局状态和用户操作入口
│
├─ server/                      FastAPI 后端
│  ├─ main.py                  后端应用入口
│  ├─ api/                     HTTP 接口层，只负责接收和返回请求
│  ├─ projects/                项目创建、扫描、保存和项目目录管理
│  ├─ script_import/           TXT、Markdown、DOCX 转纯文本
│  ├─ script_check/            格式化校检、锁定正式剧本、真源有效性
│  ├─ agent_runtime/           全集 Workflow 编排、Run、CLI 和 MCP 适配
│  ├─ assets/                  正式资产目录、使用关系、状态和本集快照
│  ├─ episode_context/         编译本集故事与生产上下文
│  ├─ episode_panels/          本集 panel 正式文件
│  ├─ panel_media/             panel 图片、视频和音频文件
│  ├─ video_generation/        视频任务与结果绑定
│  ├─ story_workflow/          旧单次 LLM 工作流基线，仍可运行但不是最新全集真源
│  ├─ llm/、image_providers/   模型调用公共能力
│  ├─ llm_providers/           文本模型供应商配置与实例
│  ├─ settings/、logs/         本机设置和调用日志
│  ├─ storage/、core/          JSON 读写、路径和基础配置
│  ├─ adapters/                外部格式适配边界
│  ├─ jianying_export/         剪映显式导出能力
│  └─ typetale_snapshot/       旧字字相关快照/差异能力，仅作可选适配参考
│
├─ production-system/          Agent 专业执行定义
│  ├─ agents/                  岗位：负责什么、允许做什么
│  ├─ skills/                  方法、输入输出合同、Schema 和辅助脚本
│  └─ style-library/           导演和美术可选择的风格资料
│
├─ rulepacks/                  单次 LLM 和旧工作流使用的 Prompt/规则包
├─ providerpacks/              LLM、图片供应商的内置适配配置
├─ docs/                       现行规范、方案和历史记录
├─ WORK/                       默认动画项目根目录，不是程序源码
├─ backups/                    人工备份和恢复包，不参与运行
├─ dist/                       前端构建结果，可重新生成
├─ node_modules/               前端依赖，可重新安装
└─ .venv/                      Python 环境，可重新安装
```

根目录中的 `backend*.log`、`frontend*.log` 和历史截图是开发残留，不属于产品结构，也不是真源。

## 二、Workflow、Agent、Skill 和程序的对应关系

全集阶段顺序由 `server/agent_runtime/series_pipeline.py` 定义；启动 CLI、锁定输入、记录 Run 和正式化由 `server/agent_runtime/service.py` 执行。

```text
Workflow 阶段
  -> 编排程序选择 Agent 岗位模式
  -> 装入对应 Skill 方法和输出合同
  -> CLI 执行
  -> 结果写入 Run 目录
  -> 结构与关键业务边界通过
  -> 无重大多解冲突时自动写入正式产物
```

| 阶段 | Agent 岗位 | Skill | 正式产物 |
|---|---|---|---|
| 全集剧本分析 | `screenplay-analyst.yaml` | `screenplay-analysis/` | `screenplay-analysis.json` |
| 导演定调 | `director.yaml` | `project-direction/` | `project-direction.json` |
| 美术与资产第 1 步：项目美术对齐 | `art-director.yaml` | `project-art-direction/` | `project-art-direction.json` |
| 美术与资产第 2 步：全集资产设计 | `art-director.yaml` 的资产模式 | `asset-extraction/` | `asset-catalog.json` |
| 场记与连续性 | `script-supervisor.yaml` | `series-continuity/` | `continuity-sheet.json` |

全集剧本分析的业务、字段、初次与补充运行、校验和修改方式只以 [全集剧本分析现行契约](./screenplay-analysis-contract.md) 为准。旧版本号审核稿和示例不再参与实现判断。

全集导演定调的业务、字段、运行、校验、人工修改和本集消费只以 [全集导演定调现行契约](./project-direction-contract.md) 为准。旧风格包方案和带版本号审核稿不再参与实现判断。

项目视觉制式、项目美术对齐、全集资产设计、人工节点和下游消费只以 [美术与资产现行契约](./project-art-and-assets-contract.md) 为准。旧四类美术风格包和带版本号审核稿不再参与实现判断。

边界如下：

- `Agent YAML` 是岗位定义，不保存项目结果。
- `Skill` 是专业方法和输出合同，不保存项目结果。
- `Workflow/编排器` 是程序，决定阶段、输入和写入位置。
- `MCP` 是当前 Codex CLI 的只读资料接口，不是真源，也不是 Workflow 本身。
- 将来换成 Claude Code CLI 或其他 CLI，只替换运行适配层，不改变正式产物目录。

## 三、动画生产项目目录

每个用户项目独立一个文件夹。当前目标结构如下：

```text
<项目文件夹>/
├─ project.json                       项目身份、名称、参数和轻量统计
│
├─ input/
│  └─ episodes/
│     ├─ EP01.txt                     已确认分集边界的原始稿
│     └─ EP02.txt
│
├─ artifacts/
│  ├─ script_check/
│  │  ├─ result.json                  锁定方式、原稿指纹和校检状态
│  │  └─ episodes/EPxx.txt            后续唯一正式剧本真源
│  │
│  ├─ series/                         全集正式产物区
│  │  ├─ screenplay-analysis.json
│  │  ├─ project-direction.json
│  │  ├─ project-art-direction.json
│  │  ├─ asset-catalog.json
│  │  ├─ continuity-sheet.json
│  │  └─ *.meta.json                  来源指纹、确认时间和修订信息
│  │
│  ├─ agent_runs/                     Agent 运行记录，不是正式真源
│  │  └─ <阶段>/<run-id>/
│  │     ├─ run.json                  状态、阶段、范围和运行参数
│  │     ├─ task-input.md             本次锁定输入清单与哈希
│  │     ├─ workspace/                本次只读输入副本
│  │     ├─ prompt.md                 实际执行任务
│  │     ├─ output-schema.json        本次输出结构
│  │     ├─ raw-output.json           CLI 原始结果
│  │     ├─ coverage.json             实际读取覆盖记录
│  │     ├─ validation.json           结构和关键边界结果
│  │     └─ candidate-output.json      规范化候选结果
│  │
│  ├─ agent_chat/                     页面讨论会话和每轮只读副本
│  ├─ episode_assets/EPxx.json        编译落盘的本集资产快照
│  ├─ episode_context/EPxx.json       本集故事与生产上下文
│  ├─ episode_panels/EPxx.json        本集 panel 正式文件
│  ├─ video_tasks/EPxx.json           本集视频任务和结果绑定
│  ├─ story_workflow/                 旧单次 LLM 路线产物，属过渡结构
│  └─ delivery/                       交付装配结果
│
├─ asset_usage.json                   资产版本在集/场中的使用关系真源
├─ asset_states.json                  场内及跨场状态变化真源
│
├─ assets/
│  ├─ project/                        项目封面
│  ├─ candidates/                     资产候选图片
│  └─ selected/                       已选择的资产参考图片
│
├─ media/
│  └─ panels/<episode>/<panel>/...    panel 图片、视频、音频版本
│
├─ records/                           旧资产提取记录，过渡结构
├─ true_sources/                      旧单次 LLM 资产页真源，过渡结构
├─ config/                            项目级配置预留
└─ exports/                           用户显式执行后产生的外部导出
```

旧 Run 的 `workspace` 中可能仍显示 `input/episodes`，那是修改前已经冻结的历史副本。新 Run 使用 `artifacts/script_check/episodes`。

## 四、当前真源层级

| 内容 | 当前正式位置 | 说明 |
|---|---|---|
| 项目身份与参数 | `project.json` | 不保存大段剧本正文 |
| 已确认分集原稿 | `input/episodes/` | 上游来源，不供正式下游直接消费 |
| 正式剧本 | `artifacts/script_check/episodes/` | 跳过校检、采用校检稿或人工修改后形成 |
| 全集导演、美术、资产、连续性 | `artifacts/series/` | 全集阶段唯一正式产物区 |
| 资产使用关系 | `asset_usage.json` | 资产/版本在哪些集场使用 |
| 稀疏状态变化 | `asset_states.json` | 以集、场、场内顺序和文本证据定位 |
| 本集资产包 | `artifacts/episode_assets/` | 由上述真源确定性编译，可重建 |
| 本集上下文与 panel | `artifacts/episode_context/`、`episode_panels/` | 单集生产正式输入与容器 |
| Agent 运行过程 | `artifacts/agent_runs/` | 可追踪证据，不是业务真源 |

关键规则：

- 修改或追加 `input/episodes` 后，旧正式剧本立即失效，不能继续进入全集阶段。
- Agent 结果先落在 `agent_runs`；只有满足正式化条件才写入 `artifacts/series`。
- 单集生产只消费编译落盘的 `episode_assets`，不直接消费资产页面的实时投影。
- `records/`、`true_sources/` 和 `story_workflow/` 目前仍保留给旧基线，不得反向限制新的正式数据模型。新的全集 Agent、Schema、校验和正式化不得把 `story_workflow/` 作为剧本分析或其他全集结论的来源；旧单集页面在迁移完成前可以继续消费其过渡产物。
- 字字、剪映或其他软件只能通过显式适配器导出，不成为 App 内部真源。

## 五、日常判断方法

需要判断一个文件“算不算正式”时，按下面顺序：

1. 是否位于本项目正式真源位置。
2. 是否由当前 Workflow 明确写入，而不是某次 Run 的临时副本。
3. 上游变化后是否会失效或要求重新编译。
4. 下游代码是否只从这个位置读取。

不能因为文件叫 `result.json`、通过了程序检查或位于 `artifacts` 下，就自动认定它是正式业务真源。
