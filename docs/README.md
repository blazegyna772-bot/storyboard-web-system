# 剧本资产与分镜系统文档索引

本目录记录 `v0.2.0` 的当前实现、后续方案和历史决策。运行事实以当前代码、Prompt 和项目产物为准。

## 现行文档

| 文档 | 用途 |
|---|---|
| [全集剧本分析现行契约](./screenplay-analysis-contract.md) | **剧本分析唯一现行依据**，完整定义业务目的、字段、初次与补充运行、职责、校验、人工编辑和会话修正 |
| [当前系统文件结构](./current-system-file-structure.md) | **临时现行目录基准**，区分 App 代码、Agent/Skill、动画项目数据、正式真源、运行记录和旧过渡结构；全集阶段梳理完成后统一复核清理 |
| [技术架构](./architecture.md) | 当前模块、数据流、文件边界和运行终点 |
| [工作流设计](./vertical-short-drama-workflow.md) | 当前八节点职责、依赖和上下文继承 |
| [需求方案](./requirements.md) | 当前产品目标、已实现边界和后续需求 |
| [产品与交互](./product-design.md) | 当前页面职责和人类操作边界 |
| [全集 Agent 运行逻辑规范](./series-agent-runtime-workflow.md) | **现行权威流程**，定义 Workflow、编排器、CLI/MCP 适配、Agent、Skill、机器门禁、自动正式化和用户决定边界 |
| [UI 布局](./ui-layout.md) | 当前布局规则、已落地状态和后处理事项 |
| [剧本统筹字段运行路线](./story-workflow-field-lineage.md) | 既有字段继承研究；涉及全集剧本分析时以上述现行契约为准 |
| [剧本统筹字段图谱](./story-workflow-field-map.md) | 既有下游映射研究；涉及全集剧本分析时以上述现行契约为准 |
| [剧本统筹字段边界](./story-workflow-field-slimming.md) | 既有字段减重研究；涉及全集剧本分析时以上述现行契约为准 |
| [追踪矩阵](./traceability.md) | 需求与当前代码对应关系 |
| [路线图](./roadmap.md) | `v0.2.0` 已完成、未完成和暂不开发范围 |
| [开发流程约定](./development-process.md) | 开发和验证约定 |
| [Agent 后续优化记录](./agent-optimization-backlog.md) | 记录试跑诊断、已完成优化、备份位置和后续真实试跑验收项 |

## 方案与历史文档

| 文档 | 状态 |
|---|---|
| [旧 Agent 运行时说明](./agent-runtime.md) | **历史实现记录**，其中普通候选人工确认流程已由现行全集 Agent 运行逻辑规范取代 |
| [资产使用索引改造方案](./asset-usage-index-plan.md) | **未实施**，不代表当前运行逻辑 |
| [Agent 上下文包研究](./agent-context-pack-plan.md) | **历史研究草案**，不代表 `v0.2.0` 架构 |
| [全集阶段框架逻辑 v0.2](./series-stage-framework-v0.2.md) | **待复审**，已收敛第一阶段全部人工反馈；不包含 Agent/Skill 正文和字段规范 |
| [剧本分析师全集部分 v0.3](./screenplay-analyst-series-review-v0.3.md) | **历史审核稿**，已由不带版本号的全集剧本分析现行契约取代 |
| [剧本分析中文审核示例 v0.3](./screenplay-analysis-human-review-example-v0.3.md) | **历史示例**，字段和流程不再作为实现依据 |
| [剧本分析字段写作规范](../production-system/skills/screenplay-analysis/references/field-writing-guide.md) | **现行运行细则**，必须服从全集剧本分析现行契约 |
| [导演 Agent 全集部分 v0.2](./director-series-review-v0.2.md) | **待复核**，合并导演与摄影风格包，取消独立表演包，并明确真实下游消费路线 |
| [项目导演定调中文审核示例 v0.2](./project-direction-human-review-example-v0.2.md) | **本轮主要审核入口**，按全剧默认、阶段切换和执行边界展示可执行导演指导 |
| [项目导演定调字段写作规范](../production-system/skills/project-direction/references/field-writing-guide.md) | **待复核**，逐项说明总指导、唯一生效风格包、项目专用包和增量更新怎样写 |
| [美术指导 Agent 全集定调部分 v0.1](./art-director-series-review-v0.1.md) | **待复核**，定义项目美术总指导、四类独立风格选择、项目专用包与真实下游消费路线 |
| [项目美术定调中文审核示例 v0.1](./project-art-direction-human-review-example-v0.1.md) | **本轮主要审核入口**，用《我的女友是只猫》展示总指导、四类风格包和增量更新 |
| [项目美术定调字段写作规范](../production-system/skills/project-art-direction/references/field-writing-guide.md) | **待复核**，说明总指导、四类装配范围、项目关键词、参考图和增量更新怎样写 |
| [导演 Agent 全集部分 v0.1](./director-series-review-v0.1.md) | **历史审核稿**，已被 v0.2 取代 |
| [项目导演定调中文审核示例 v0.1](./project-direction-human-review-example-v0.1.md) | **历史示例**，已被 v0.2 取代 |
| [剧本分析师全集部分 v0.2](./screenplay-analyst-series-review-v0.2.md) | **历史审核稿**，已被 v0.3 取代 |
| [剧本分析中文审核示例 v0.2](./screenplay-analysis-human-review-example-v0.2.md) | **历史示例**，已被 v0.3 取代 |
| [剧本分析师全集部分 v0.1](./screenplay-analyst-series-review-v0.1.md) | **历史审核稿**，已被 v0.2 取代 |
| [全集阶段框架逻辑 v0.1](./series-stage-framework-v0.1.md) | **历史审核稿**，已被 v0.2 取代 |
| [第二套 Agent 编排研究与调整方案](./qiying-agent-orchestration-review.md) | **历史草案**，已被后续最高级总述取代，不作为实现依据 |
| [决策记录](./decisions.md) | 按时间保留；被替代的决策已明确标记 |

## `v0.2.0` 当前定位

系统已经具备真实 FastAPI/React 工作台、LLM 调用、剧本真源确认、剧本统筹、按章资产提取、角色生图提示词、资产图片、分镜统筹、视频提示词和项目文件落盘能力。

当前生产终点是：

- 资产真源、角色视觉设计和生图提示词；
- 场级视频分块；
- 逐块视频提示词及其资产引用。

视频模型调用、视频候选管理、完整版本系统、异步任务队列和正式交付导出不属于 `v0.2.0` 已实现范围。
