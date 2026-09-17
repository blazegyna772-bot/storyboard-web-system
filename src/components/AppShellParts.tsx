import {
  Film,
  FileText,
  FolderKanban,
  Layers3,
  Menu,
  Moon,
  PanelRightOpen,
  Settings2,
  Sun,
  Terminal,
  X,
} from "lucide-react";
import { assetKindLabel } from "../lib/assetLabels";
import type { AssetKind } from "../lib/assetApi";
import type { BackendImageTask, BackendLlmLog } from "../lib/backendStatusApi";
import { getBackendPromptTitle } from "../lib/promptStageCopy";
import type { StoryWorkflowNodeId } from "../lib/storyWorkflowApi";
import type { StoryboardProject } from "../lib/projectStore";

export type RunningTopTask = {
  id: string;
  name: string;
  category: "llm" | "image" | "video";
};

export function TopBar({
  project,
  activePage,
  selectedEpisodeId,
  runningTasks,
  themeMode,
  onNavigate,
  onToggleTheme,
  onOpenTools,
}: {
  project: StoryboardProject;
  activePage: string;
  selectedEpisodeId: string;
  runningTasks: RunningTopTask[];
  themeMode: "light" | "dark";
  onNavigate: (page: string) => void;
  onToggleTheme: () => void;
  onOpenTools: () => void;
}) {
  const hasProjectWorkspace = !["projects", "tasks", "pipeline"].includes(activePage);
  const isEpisode = activePage === "episode";
  return (
    <header className="workspace-tabs-bar">
      <div className="workspace-tabs" aria-label="已打开的工作区">
        {!hasProjectWorkspace && <span className="workspace-location">{activePage === "projects" ? "项目中心" : activePage === "tasks" ? "任务记录" : "设置"}</span>}
        {hasProjectWorkspace && (
          <button className={isEpisode ? "workspace-tab" : "workspace-tab active"} onClick={() => onNavigate("series")}>
            <Layers3 size={15} />
            <span>{project.name}</span>
            <small>全集</small>
          </button>
        )}
        {isEpisode && (
          <div className="workspace-tab-group active">
            <button className="workspace-tab-main" onClick={() => onNavigate("episode")}>
              <Film size={15} />
              <span>{selectedEpisodeId}</span>
            </button>
            <button className="workspace-tab-close" onClick={() => onNavigate("series")} title={`关闭 ${selectedEpisodeId}`} aria-label={`关闭 ${selectedEpisodeId}`}>
              <X size={13} />
            </button>
          </div>
        )}
      </div>
      <RunningTaskStrip tasks={runningTasks} />
      <div className="workspace-bar-actions">
        <button onClick={onToggleTheme} title={themeMode === "dark" ? "切换浅色模式" : "切换深色模式"}>
          {themeMode === "dark" ? <Sun size={16} /> : <Moon size={16} />}
        </button>
        <button onClick={onOpenTools} title="打开工具抽屉">
          <PanelRightOpen size={16} />
        </button>
      </div>
    </header>
  );
}

function RunningTaskStrip({ tasks }: { tasks: RunningTopTask[] }) {
  if (!tasks.length) return <div className="running-task-strip" aria-label="当前没有运行任务" />;
  return (
    <div className="running-task-strip" aria-label="正在进行的任务">
      {tasks.slice(0, 3).map((task) => (
        <span key={task.id} className={`running-task-text ${task.category}`}>
          {task.name}
        </span>
      ))}
      {tasks.length > 3 && <span className="running-task-text more">+{tasks.length - 3}</span>}
    </div>
  );
}

export function buildRunningTopTasks({
  runningAssetExtractKinds,
  runningStoryNodeId,
  runningStoryBatchLabel,
  imageTasks,
  llmLogs,
}: {
  runningAssetExtractKinds: AssetKind[];
  runningStoryNodeId: StoryWorkflowNodeId | "";
  runningStoryBatchLabel: string;
  imageTasks: BackendImageTask[];
  llmLogs: BackendLlmLog[];
}): RunningTopTask[] {
  const tasks: RunningTopTask[] = [];
  for (const kind of runningAssetExtractKinds) {
    tasks.push({
      id: `asset-extract-${kind}`,
      name: `LLM 按章节提取${assetKindLabel(kind)}资产中`,
      category: "llm",
    });
  }
  if (runningStoryNodeId) {
    tasks.push({ id: `story-node-${runningStoryNodeId}`, name: `LLM ${runningStoryNodeId} 执行中`, category: "llm" });
  }
  if (runningStoryBatchLabel) {
    tasks.push({ id: `story-batch-${runningStoryBatchLabel}`, name: `LLM ${runningStoryBatchLabel} 执行中`, category: "llm" });
  }
  for (const log of llmLogs) {
    if (log.level === "info" && /开始|执行中|调用中|提取中|生成中/.test(`${log.message}${log.label ?? ""}`)) {
      tasks.push({
        id: `llm-${log.id}`,
        name: log.label || getBackendPromptTitle(log.stageId || "") || "LLM 任务进行中",
        category: "llm",
      });
    }
  }
  for (const task of imageTasks) {
    if (task.status !== "running") continue;
    tasks.push({
      id: task.taskId,
      name: [task.type || "生图任务", task.assetId || task.model || ""].filter(Boolean).join("："),
      category: "image",
    });
  }
  return dedupeRunningTopTasks(tasks);
}

function dedupeRunningTopTasks(tasks: RunningTopTask[]) {
  const seen = new Set<string>();
  return tasks.filter((task) => {
    const key = task.id || task.name;
    if (seen.has(key)) return false;
    seen.add(key);
    return true;
  });
}

export function AppNav({
  activePage,
  isCollapsed,
  setActivePage,
  onToggleCollapse,
  onToggleLogs,
  logIssueCount,
  isScriptTruthReady,
  hasPendingScriptCheck,
  hasActiveProject,
}: {
  activePage: string;
  isCollapsed: boolean;
  setActivePage: (page: string) => void;
  onToggleCollapse: () => void;
  onToggleLogs: () => void;
  logIssueCount: number;
  isScriptTruthReady: boolean;
  hasPendingScriptCheck: boolean;
  hasActiveProject: boolean;
}) {
  const items = [
    { id: "projects", group: "工作区", label: "项目中心", icon: <FolderKanban size={18} /> },
    { id: "script", group: "当前项目", label: "剧本输入", icon: <FileText size={18} />, projectOnly: true },
    { id: "series-analysis", group: "当前项目", label: "全集分析", icon: <Film size={18} />, projectOnly: true },
    { id: "series-assets", group: "当前项目", label: "资产提取", icon: <FolderKanban size={18} />, projectOnly: true },
    { id: "series-continuity", group: "当前项目", label: "场记", icon: <Terminal size={18} />, projectOnly: true },
    { id: "series-episodes", group: "当前项目", label: "单集制作", icon: <Film size={18} />, projectOnly: true },
  ];

  return (
    <nav className="app-nav" aria-label="主导航">
      <div className="app-brand"><span>影</span>{!isCollapsed && <strong>动画生产</strong>}</div>
      <button className="nav-toggle" onClick={onToggleCollapse} title={isCollapsed ? "展开导航" : "收起导航"}>
        <Menu size={18} />
        {!isCollapsed && <span>收起</span>}
      </button>
      <div className="nav-list">
        {items.map((item, index) => {
          const requiresScriptTruth = ["planning", "assets", "storyboard", "video", "deployment"].includes(item.id);
          const isLocked = (requiresScriptTruth && !isScriptTruthReady) || (hasPendingScriptCheck && item.id !== "script");
          const projectLocked = Boolean(item.projectOnly && !hasActiveProject);
          return (
            <div className="nav-group-item" key={item.id}>
              {(index === 0 || items[index - 1].group !== item.group) && <span className="nav-group-label">{!isCollapsed ? item.group : ""}</span>}
              <button
                className={activePage === item.id ? "active" : ""}
                onClick={() => setActivePage(item.id)}
                title={isLocked ? hasPendingScriptCheck ? "请先采用或忽略当前校检结果" : "请先在剧本校检中确认后续真源" : item.label}
                disabled={isLocked || projectLocked}
              >
                {item.icon}
                {!isCollapsed && <span>{item.label}</span>}
              </button>
            </div>
          );
        })}
      </div>
      <div className="nav-footer-actions">
        <button onClick={() => setActivePage("tasks")} className={activePage === "tasks" ? "active" : ""} title="任务记录">
          <Terminal size={18} />{!isCollapsed && <span>任务记录</span>}
        </button>
        <button onClick={() => setActivePage("pipeline")} className={activePage === "pipeline" ? "active" : ""} title="设置">
          <Settings2 size={18} />{!isCollapsed && <span>设置</span>}
        </button>
        <button className="nav-log-toggle" onClick={onToggleLogs} title="展开执行反馈">
          <Terminal size={18} />
          {!isCollapsed && <span>详情</span>}
          {!isCollapsed && logIssueCount > 0 && <em>{logIssueCount}</em>}
        </button>
      </div>
    </nav>
  );
}
