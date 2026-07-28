export const backendPromptStageCopy: Record<string, { title: string; description: string }> = {
  script_check: { title: "剧本格式化校检", description: "只修正明显错别字和场次、动作、台词格式。" },
  asset_extract_characters: { title: "角色资产识别", description: "从剧本文本提取角色资产候选。" },
  asset_extract_scenes: { title: "场景资产识别", description: "从剧本文本提取空间、场景资产候选。" },
  asset_extract_props: { title: "道具资产识别", description: "从剧本文本提取关键道具资产候选。" },
  asset_extract_chapter_characters: { title: "按章角色资产识别", description: "按章节增量提取角色资产和角色版本。" },
  asset_extract_chapter_scenes: { title: "按章场景资产识别", description: "按章节增量提取空间、场景和场景状态。" },
  asset_extract_chapter_props: { title: "按章道具资产识别", description: "按章节增量提取关键道具和道具状态。" },
  story_workflow_story_map: { title: "全剧生产定位", description: "生成供人审阅的项目风格研判，并按实际集数划分生产章节。" },
  story_workflow_character_summary: { title: "全集角色生产约束", description: "确定跨章角色事实和身份逻辑带来的生产约束。" },
  story_workflow_continuity: { title: "全集视觉连续性约束", description: "确定关键道具和场景的跨章、跨集承接状态。" },
  story_workflow_chapter_summary: { title: "章节生产上下文", description: "提取单集视角容易缺失的章内跨集生产信息。" },
  story_workflow_episode_summary: { title: "单集概要", description: "集场分开模式下生成单集级信息流。" },
  story_workflow_episode_summary_integrated: { title: "集场一体", description: "竖屏短剧一次调用输出本集所有场次信息流。" },
  story_workflow_scene_summary: { title: "场次概要", description: "生成场级默认信息流快照。" },
  story_workflow_storyboard_design: { title: "分块规划", description: "按场拆成视频生成块，并输出块级补充信息。" },
  story_workflow_video_prompt: { title: "视频提示词", description: "把视频生成块转换为中文动态视频提示词。" },
};

export function getBackendPromptTitle(stage: string) {
  return backendPromptStageCopy[stage]?.title ?? stage;
}

export function getBackendPromptDescription(stage: string) {
  return backendPromptStageCopy[stage]?.description ?? "本地规则文件。";
}
