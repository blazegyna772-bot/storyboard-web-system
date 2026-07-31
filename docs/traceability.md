# 追踪矩阵

> 状态：`v0.2.0` 当前实现映射。

| 需求 | 现行文档 | 主要代码 | 状态 |
|---|---|---|---|
| R-001 剧本真源 | `requirements.md`、`architecture.md` | `server/script_import/*`、`server/script_check/*`、`ScriptWorkspace.tsx` | 已实现 |
| R-002 剧本统筹 | `story-workflow-field-*.md` | `server/story_workflow/service.py`、`models.py`、四个 planning Prompt | 已实现 |
| R-003 资产提取与真源 | `requirements.md`、`architecture.md` | `server/assets/*`、三个 `asset_extract_chapter_*` Prompt、`AssetReviewView.tsx` | 已实现，Prompt 持续调优 |
| R-004 资产视觉设计与图片 | `product-design.md` | `server/assets/service.py`、`asset_prompt_characters`、图片 providers | 角色已实现；场景/道具待实现 |
| R-005 分镜统筹 | `vertical-short-drama-workflow.md` | `server/story_workflow/*`、episode/scene/storyboard Prompt | 已实现 |
| R-006 视频提示词 | `vertical-short-drama-workflow.md` | `story_workflow_video_prompt`、`VideoGenerationView.tsx` | 提示词已实现；视频模型暂不开发 |
| R-007 资产引用 | `architecture.md` | `asset_reference_index_text()`、`normalize_asset_refs()` | 分散式引用已实现；统一索引待实现 |
| R-008 追踪与持久化 | `architecture.md` | `server/logs/*`、项目 artifacts/meta 文件 | 基础能力已实现；异步队列待实现 |
| R-009 可替换配置 | `architecture.md` | `server/rulepacks/*`、`server/llm_providers/*`、`server/image_providers/*` | 基础能力已实现 |
| R-010 项目和文件边界 | `architecture.md` | `server/projects/*`、`server/storage/*` | 基础能力已实现；完整版本系统待实现 |

## 未实施方案

- `asset-usage-index-plan.md`：统一资产使用索引。
- `agent-context-pack-plan.md`：历史 Agent/Context Pack 研究，不属于当前路线图。
