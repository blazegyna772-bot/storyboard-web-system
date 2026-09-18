import { StrictMode, useEffect, useMemo, useState } from "react";
import { createRoot, type Root } from "react-dom/client";
import {
  AlertTriangle,
  CheckCircle2,
  ClipboardList,
  Database,
  Trash2,
  Edit3,
  Eye,
  FileText,
  Filter,
  Film,
  FolderKanban,
  Image,
  Layers3,
  Package,
  Plus,
  Play,
  RefreshCcw,
  Save,
  SlidersHorizontal,
  Sparkles,
  X,
} from "lucide-react";
import { AppNav, TopBar, buildRunningTopTasks } from "./components/AppShellParts";
import { AssetReviewView, countAssetBundleRows } from "./components/AssetReviewView";
import { PipelineConfigView, ToolDrawer } from "./components/ConfigViews";
import { DevLogPanel, createDevLog, type DevLogEntry, type DevLogLevel } from "./components/DevLogPanel";
import { DeleteProjectDialog, ProjectNameDialog, ProjectRootDialog, RemoveRootDialog } from "./components/ProjectManagementView";
import { ProjectCenterView } from "./components/ProjectCenterView";
import { SeriesWorkspaceView } from "./components/SeriesWorkspaceView";
import { loadSeriesPipelineState, type SeriesPipelineState } from "./lib/agentRuntimeApi";
import { EpisodeWorkspaceView } from "./components/EpisodeWorkspaceView";
import { ScriptRuleConfigDialog, ScriptWorkspace } from "./components/ScriptWorkspace";
import { StoryPlanningView, StoryboardPlanningView, type StoryboardExecutionMode, type StoryWorkflowRunOptions } from "./components/StoryWorkflowViews";
import { TaskRecordView } from "./components/TaskRecordView";
import { VideoGenerationView } from "./components/VideoGenerationView";
import { DeploymentPreviewView } from "./components/DeploymentPreviewView";
import { assetKindLabel } from "./lib/assetLabels";
import {
  ensureEpisodeHeading,
  loadEpisodeSplitRules,
  saveEpisodeSplitRules,
  splitScriptIntoEpisodes,
  type EpisodeSplitRule,
} from "./lib/episodeSplit";
import {
  emptyAssetReviewBundle,
  extractProjectChapterAssets,
  loadProjectAssetReview,
  normalizeAssetReviewBundle,
  saveProjectAssetReview,
  type AssetExtractMode,
  type AssetKind,
  type AssetReviewBundle,
} from "./lib/assetApi";
import {
  addBackendRoot,
  activateBackendRoot,
  createBackendProject,
  deleteBackendProject,
  getBackendRoots,
  listBackendProjects,
  loadBackendProject,
  pickBackendDirectory,
  removeBackendRoot,
  saveBackendProject,
  uploadBackendProjectCover,
  type BackendRoot,
} from "./lib/projectApi";
import {
  backendApiBaseUrl,
} from "./lib/backendApi";
import {
  loadStoryWorkflowState,
  runStoryWorkflowAll,
  runStoryWorkflowNode,
  type StoryWorkflowArtifact,
  type StoryWorkflowNodeId,
  type StoryWorkflowState,
} from "./lib/storyWorkflowApi";
import {
  clearBackendLlmLogs,
  clearBackendImageLogs,
  createBackendLlmProvider,
  deleteBackendLlmProvider,
  createBackendAgentProvider,
  deleteBackendAgentProvider,
  getBackendImageLog,
  getBackendLlmLog,
  getBackendHealth,
  getBackendSettings,
  listBackendLlmProviders,
  listBackendImageProviders,
  listBackendVideoProviders,
  createBackendVideoProvider,
  deleteBackendVideoProvider,
  saveBackendVideoSettings,
  listBackendImageLogs,
  listBackendImageTasks,
  listBackendLlmLogs,
  listBackendRulepacks,
  loadBackendPromptLibrary,
  createBackendPromptVersion,
  updateBackendPromptVersion,
  deleteBackendPromptVersion,
  activateBackendPromptVersion,
  saveBackendAgentSettings,
  saveBackendImageSettings,
  saveBackendGeneralSettings,
  saveBackendLlmSettings,
  type BackendHealth,
  type BackendSettings,
  type BackendImageLog,
  type BackendImageTask,
  type ImageProviderCatalog,
  type VideoProviderCatalog,
  type VideoGenerationConfig,
  type LlmProviderCatalog,
  type BackendLlmLog,
  type BackendRulepack,
  type BackendPromptLibrary,
  type AgentProviderConfig,
} from "./lib/backendStatusApi";
import {
  createProject,
  createDefaultProjectName,
  normalizeProject,
  normalizeProjectAnalysis,
  toSafeFolderName,
  updateProjectSnapshot,
} from "./lib/projectStore";
import type { ProjectStoreState, StoryboardProject } from "./lib/projectStore";
import {
  adoptProjectScriptFormat,
  loadProjectScriptFormatCheck,
  retryProjectScriptFormatEpisode,
  runProjectScriptFormatCheck,
  saveProjectScriptFormatDraft,
  useProjectSourceAsScriptTruth,
  type ScriptFormatCheckResult,
  type ScriptFormatEpisodeResult,
} from "./lib/scriptCheckApi";
import { convertScriptFile, type ScriptImportResult } from "./lib/scriptImportApi";
import { buildScriptIndex, visualStandardLabel } from "./lib/storyboard";
import type { AnalysisOptions, EpisodeResult, ScriptAnalysis, VisualStandard } from "./lib/storyboard";
import { loadLlmExecutorConfig, normalizeLlmConfig, saveLlmExecutorConfig } from "./lib/llmConfig";
import { loadImageGenerationConfig, normalizeImageConfig, saveImageGenerationConfig } from "./lib/imageConfig";
import type { ImageGenerationConfig, LlmExecutorConfig } from "./lib/providerConfig";
import "./styles.css";

const sampleScript = `第1集
场景一：医院走廊 夜
林夏攥着诊断单冲出电梯，电话那头的母亲不断追问。她强忍眼泪，只说自己在加班。
顾沉站在走廊尽头，听见她压低声音借钱，表情从冷漠变得复杂。
林夏：我不是来求你的，我只是想拿回属于我爸的东西。
顾沉：你以为真相只有一层？

第2集
场景一：顾家书房 日
顾沉把旧档案推到林夏面前，里面夹着一张十年前的合照。林夏认出父亲身边的人正是顾沉的叔叔。
门外传来脚步声，顾沉立刻合上档案，示意林夏躲进暗门。`;

function App() {
  const [activePage, setActivePage] = useLocalState("active-page", "projects");
  const [isNavCollapsed, setIsNavCollapsed] = useLocalState("nav-collapsed", "false");
  const [themeMode, setThemeMode] = useLocalState("theme-mode", "light");
  const [isToolDrawerOpen, setIsToolDrawerOpen] = useState(false);
  const fallbackOptions: AnalysisOptions = {
    aspectRatio: "9:16",
    contentType: "短剧",
    contentLanguage: "zh-CN",
    visualStandard: "",
  };
  const [projectStore, setProjectStore] = useState<ProjectStoreState>({ activeProjectId: "", projects: [] });
  const [projectRoot, setProjectRoot] = useState<BackendRoot | null>(null);
  const [projectRoots, setProjectRoots] = useState<BackendRoot[]>([]);
  const [isRootDialogOpen, setIsRootDialogOpen] = useState(false);
  const [rootPathDraft, setRootPathDraft] = useState("");
  const [newProjectName, setNewProjectName] = useState("");
  const [isCreateProjectDialogOpen, setIsCreateProjectDialogOpen] = useState(false);
  const [projectPendingDelete, setProjectPendingDelete] = useState<StoryboardProject | null>(null);
  const [rootPendingRemove, setRootPendingRemove] = useState<BackendRoot | null>(null);
  const [episodeSplitRules, setEpisodeSplitRules] = useState<EpisodeSplitRule[]>(() => loadEpisodeSplitRules());
  const [isScriptRuleDialogOpen, setIsScriptRuleDialogOpen] = useState(false);
  const emptyProject = useMemo(
    () =>
      createProject({
        name: "未选择项目",
        script: "",
        options: fallbackOptions,
        analysis: buildScriptIndex("", fallbackOptions),
      }),
    [],
  );
  const activeProject = projectStore.projects.find((project) => project.projectId === projectStore.activeProjectId) ?? projectStore.projects[0] ?? emptyProject;
  const [script, setScript] = useState(() => activeProject.script);
  const [aspectRatio, setAspectRatio] = useState(() => activeProject.options.aspectRatio);
  const [contentType, setContentType] = useState(() => activeProject.options.contentType);
  const [contentLanguage, setContentLanguage] = useState(() => activeProject.options.contentLanguage);
  const [visualStandard, setVisualStandard] = useState<VisualStandard>(() => activeProject.options.visualStandard);
  const [selectedEpisodeId, setSelectedEpisodeId] = useLocalState("selected-episode", "EP01");
  const [storyboardExecutionModeRaw, setStoryboardExecutionMode] = useLocalState("storyboard-execution-mode", "integrated");
  const [analysis, setAnalysis] = useState<ScriptAnalysis>(() => activeProject.analysis);
  const [isScriptTruthReady, setIsScriptTruthReady] = useState<boolean | null>(null);
  const [hasPendingScriptCheck, setHasPendingScriptCheck] = useState(false);
  const [hasDraftChanges, setHasDraftChanges] = useState(false);
  const [lastGeneratedAt, setLastGeneratedAt] = useState(() => new Date().toLocaleTimeString("zh-CN", { hour12: false }));
  const [toast, setToast] = useState("");
  const [isLogCollapsed, setIsLogCollapsed] = useLocalState("feedback-collapsed", "true");
  const [assetReviewBundle, setAssetReviewBundle] = useState<AssetReviewBundle>(emptyAssetReviewBundle);
  const [isAssetReviewDirty, setIsAssetReviewDirty] = useState(false);
  const [runningAssetExtractKinds, setRunningAssetExtractKinds] = useState<AssetKind[]>([]);
  const [storyWorkflow, setStoryWorkflow] = useState<StoryWorkflowState | null>(null);
  const [seriesPipeline, setSeriesPipeline] = useState<SeriesPipelineState | null>(null);
  const [runningStoryNodeId, setRunningStoryNodeId] = useState<StoryWorkflowNodeId | "">("");
  const [runningStoryBatchLabel, setRunningStoryBatchLabel] = useState("");
  const [selectedWorkflowSceneId, setSelectedWorkflowSceneId] = useLocalState("selected-workflow-scene", "SC01");
  const [imageConfig, setImageConfig] = useState<ImageGenerationConfig>(() => loadImageGenerationConfig());
  const [devLogs, setDevLogs] = useState<DevLogEntry[]>(() => [
    createDevLog("pipeline", "info", "开发日志台已启动", "当前记录后端 LLM、资产生成和工作流节点运行状态。"),
    createDevLog("stage:01", "success", "剧本校检流程可用", "进入正式校检后按集生成完整格式稿。"),
    createDevLog("stage:02", "info", "生产流程可用", "当前流程：剧本统筹、资产审阅、分镜统筹、视频生成。"),
  ]);
  const devLogIssueCount = devLogs.filter((log) => log.level === "warning" || log.level === "error").length;

  const options: AnalysisOptions = useMemo(
    () => ({
      aspectRatio,
      contentType,
      contentLanguage,
      visualStandard,
    }),
    [aspectRatio, contentType, contentLanguage, visualStandard],
  );
  const storyboardExecutionMode: StoryboardExecutionMode = storyboardExecutionModeRaw === "separate" ? "separate" : "integrated";
  const isCollapsed = isNavCollapsed === "true";
  const [llmConfig, setLlmConfig] = useState<LlmExecutorConfig>(() => loadLlmExecutorConfig());
  const [backendHealth, setBackendHealth] = useState<BackendHealth | null>(null);
  const [generalConfig, setGeneralConfig] = useState<BackendSettings["general"]>({ imageConcurrency: 2 });
  const [backendRulepacks, setBackendRulepacks] = useState<BackendRulepack[]>([]);
  const [backendPromptLibrary, setBackendPromptLibrary] = useState<BackendPromptLibrary>({ groups: [] });
  const [backendLlmProviders, setBackendLlmProviders] = useState<LlmProviderCatalog[]>([]);
  const [backendImageProviders, setBackendImageProviders] = useState<ImageProviderCatalog[]>([]);
  const [backendVideoProviders, setBackendVideoProviders] = useState<VideoProviderCatalog[]>([]);
  const [videoConfig, setVideoConfig] = useState<VideoGenerationConfig>({ provider: "geeknow", baseUrl: "https://api.geeknow.ai", hasApiKey: false, model: "", aspectRatio: "16:9", durationSeconds: 5, quality: "standard", profiles: {} });
  const [backendLlmLogs, setBackendLlmLogs] = useState<BackendLlmLog[]>([]);
  const [backendImageLogs, setBackendImageLogs] = useState<BackendImageLog[]>([]);
  const [backendImageTasks, setBackendImageTasks] = useState<BackendImageTask[]>([]);
  const [backendLlmLogDetail, setBackendLlmLogDetail] = useState<BackendLlmLog | null>(null);
  const [backendImageLogDetail, setBackendImageLogDetail] = useState<BackendImageLog | null>(null);
  const [backendLlmHasApiKey, setBackendLlmHasApiKey] = useState(false);
  const [agentConfig, setAgentConfig] = useState<AgentProviderConfig>({ enabled: false, provider: "deepseek", name: "DeepSeek 官方", baseUrl: "https://api.deepseek.com", model: "deepseek-flash", hasApiKey: false, reasoningEffort: "default", profiles: {}, apiKey: "" });
  const [backendImageHasApiKey, setBackendImageHasApiKey] = useState(false);
  const runningTopTasks = useMemo(
    () => buildRunningTopTasks({
      runningAssetExtractKinds,
      runningStoryNodeId,
      runningStoryBatchLabel,
      imageTasks: backendImageTasks,
      llmLogs: backendLlmLogs,
    }),
    [runningAssetExtractKinds, runningStoryNodeId, runningStoryBatchLabel, backendImageTasks, backendLlmLogs],
  );
  useEffect(() => {
    let disposed = false;
    setSeriesPipeline(null);
    if (!activeProject.projectId) return () => { disposed = true; };
    void loadSeriesPipelineState(activeProject.projectId)
      .then((nextPipeline) => {
        if (!disposed) setSeriesPipeline(nextPipeline);
      })
      .catch(() => {
        if (!disposed) setSeriesPipeline(null);
      });
    return () => { disposed = true; };
  }, [activeProject.projectId]);

  useEffect(() => {
    void initializeBackendRoots();
    void refreshBackendStatus();
  }, []);

  useEffect(() => {
    if (activePage === "context") setActivePage("planning");
  }, [activePage, setActivePage]);

  useEffect(() => {
    let cancelled = false;
    setIsScriptTruthReady(null);
    setHasPendingScriptCheck(false);
    if (!activeProject.projectId) {
      setIsScriptTruthReady(false);
      return () => { cancelled = true; };
    }
    void loadProjectScriptFormatCheck(activeProject.projectId)
      .then((result) => {
        if (!cancelled) setIsScriptTruthReady(Boolean(result));
      })
      .catch(() => {
        if (!cancelled) setIsScriptTruthReady(false);
      });
    return () => { cancelled = true; };
  }, [activeProject.projectId]);

  useEffect(() => {
    if (isScriptTruthReady !== false) return;
    if (["planning", "assets", "storyboard", "video"].includes(activePage)) {
      setActivePage("script");
      showToast("请先确认剧本真源");
    }
  }, [activePage, isScriptTruthReady, setActivePage]);

  useEffect(() => {
    if (!backendImageTasks.some((task) => task.status === "running")) return;
    const timer = window.setInterval(() => {
      void refreshBackendStatus();
    }, 2500);
    return () => window.clearInterval(timer);
  }, [backendImageTasks]);

  function applyProject(project: StoryboardProject) {
    const normalizedProject = normalizeProject(project, fallbackOptions);
    const nextAnalysis = normalizedProject.analysis;
    setScript(normalizedProject.script);
    setAspectRatio(normalizedProject.options.aspectRatio);
    setContentType(normalizedProject.options.contentType);
    setContentLanguage(normalizedProject.options.contentLanguage);
    setVisualStandard(normalizedProject.options.visualStandard);
    setAnalysis(nextAnalysis);
    setSelectedEpisodeId(nextAnalysis.episodes[0]?.episodeId ?? "EP01");
    setHasDraftChanges(false);
    appendLog("project", "info", `已切换到 ${normalizedProject.name}`, normalizedProject.folderName ?? toSafeFolderName(normalizedProject.name));
  }

  function updateActiveProject(mutator: (project: StoryboardProject) => StoryboardProject) {
    setProjectStore((current) => ({
      ...current,
      projects: current.projects.map((project) => (project.projectId === current.activeProjectId ? mutator(project) : project)),
    }));
  }

  function handleSaveProject() {
    const savedProject = updateProjectSnapshot(activeProject, {
      projectId: activeProject.projectId,
      name: activeProject.name,
      script,
      options,
      analysis,
    });
    updateActiveProject((project) =>
      project.projectId === activeProject.projectId ? savedProject : project,
    );
    setHasDraftChanges(false);
    showToast("项目已保存");
    appendLog("project", "success", "项目已保存", `${activeProject.name} 已更新。`);
    if (projectRoot && activeProject.projectId) {
      void saveBackendProject({ ...savedProject, rootName: projectRoot.rootName }).then(
        () => appendLog("project-files", "success", "项目文件已写入根目录", `${projectRoot.rootName}/${savedProject.folderName || toSafeFolderName(savedProject.name)}`),
        (error) => appendLog("project-files", "warning", "项目文件写入失败", error instanceof Error ? error.message : "未知错误"),
      );
    }
  }

  async function initializeBackendRoots() {
    try {
      const state = await getBackendRoots();
      setProjectRoots(state.roots);
      const activeRoot = state.roots.find((root) => root.isActive) ?? null;
      setProjectRoot(activeRoot);
      if (activeRoot) await refreshProjectsFromRoot(activeRoot);
    } catch (error) {
      appendLog("project-root", "warning", "后端根目录配置读取失败", error instanceof Error ? error.message : "未知错误");
    }
  }

  async function handleAddProjectRoot() {
    try {
      const path = rootPathDraft.trim();
      if (!path) return;
      const state = await addBackendRoot(path);
      setProjectRoots(state.roots);
      const activeRoot = state.roots.find((root) => root.isActive) ?? null;
      setProjectRoot(activeRoot);
      setIsRootDialogOpen(false);
      setRootPathDraft("");
      if (activeRoot) await refreshProjectsFromRoot(activeRoot);
      showToast(`当前根目录：${activeRoot?.rootName ?? ""}`);
      appendLog("project-root", "success", "项目根目录已保存并刷新", activeRoot?.rootPath ?? "");
    } catch (error) {
      const message = error instanceof Error ? error.message : "保存根目录失败。";
      appendLog("project-root", "error", "保存根目录失败", message);
    }
  }

  async function handlePickProjectRoot() {
    try {
      const picked = await pickBackendDirectory();
      if (!picked.rootPath) {
        appendLog("project-root", "info", "已取消选择根目录");
        return;
      }
      const state = await addBackendRoot(picked.rootPath);
      setProjectRoots(state.roots);
      const activeRoot = state.roots.find((root) => root.isActive) ?? null;
      setProjectRoot(activeRoot);
      if (activeRoot) await refreshProjectsFromRoot(activeRoot);
      showToast(`当前根目录：${activeRoot?.rootName ?? ""}`);
      appendLog("project-root", "success", "已选择项目根目录", activeRoot?.rootPath ?? "");
    } catch (error) {
      const message = error instanceof Error ? error.message : "选择根目录失败。";
      appendLog("project-root", "error", "选择根目录失败", message);
    }
  }

  async function refreshProjectsFromRoot(root?: BackendRoot | null) {
    try {
      const rootState = await getBackendRoots();
      setProjectRoots(rootState.roots);
      const activeRoot = rootState.roots.find((item) => item.isActive) ?? root ?? null;
      setProjectRoot(activeRoot);
      if (!activeRoot) return;
      const { projects } = await listBackendProjects();
      const normalizedProjects = projects.map((project) => normalizeProject(project, fallbackOptions));
      if (!normalizedProjects.length) {
        setProjectStore({ activeProjectId: "", projects: [] });
        setScript("");
        setAnalysis(buildScriptIndex("", fallbackOptions));
        appendLog("project-root", "info", "根目录暂无项目", activeRoot.rootName);
        return;
      }
      setProjectStore({
        activeProjectId: normalizedProjects[0].projectId,
        projects: normalizedProjects,
      });
      await loadAndApplyProject(normalizedProjects[0], activeRoot);
      appendLog("project-root", "success", "项目列表已刷新", `${activeRoot.rootName} / ${normalizedProjects.length} 个项目。`);
    } catch (error) {
      const message = error instanceof Error ? error.message : "读取项目根目录失败。";
      appendLog("project-root", "error", "读取项目根目录失败", message);
    }
  }

  async function handleSelectProjectRoot(root: BackendRoot) {
    try {
      const state = await activateBackendRoot(root.rootPath);
      setProjectRoots(state.roots);
      const activeRoot = state.roots.find((item) => item.isActive) ?? root;
      setProjectRoot(activeRoot);
      await refreshProjectsFromRoot(activeRoot);
      appendLog("project-root", "success", "已切换项目根目录", activeRoot.rootPath);
    } catch (error) {
      appendLog("project-root", "error", "切换根目录失败", error instanceof Error ? error.message : "未知错误");
    }
  }

  async function removeProjectRootAuthorization(root: BackendRoot) {
    try {
      const state = await removeBackendRoot(root.rootPath);
      setProjectRoots(state.roots);
      const activeRoot = state.roots.find((item) => item.isActive) ?? null;
      setProjectRoot(activeRoot);
      setRootPendingRemove(null);
      if (activeRoot) {
        await refreshProjectsFromRoot(activeRoot);
      } else {
        await initializeBackendRoots();
      }
      appendLog("project-root", "info", "根目录已从后端配置移除", `${root.rootPath} 的项目文件夹未删除。`);
    } catch (error) {
      appendLog("project-root", "error", "移除根目录失败", error instanceof Error ? error.message : "未知错误");
    }
  }

  async function handleCreateProject(createOptions?: { contentLanguage: string; contentType: string; aspectRatio: string; visualStandard: Exclude<VisualStandard, ""> }) {
    const name = newProjectName.trim() || createDefaultProjectName(projectStore.projects.length);
    const nextOptions = {
      ...fallbackOptions,
      aspectRatio: createOptions?.aspectRatio || fallbackOptions.aspectRatio,
      contentType: createOptions?.contentType || fallbackOptions.contentType,
      contentLanguage: createOptions?.contentLanguage || fallbackOptions.contentLanguage,
      visualStandard: createOptions?.visualStandard || fallbackOptions.visualStandard,
    };
    const project = normalizeProject((await createBackendProject(name, nextOptions)).project, fallbackOptions);
    setProjectStore((current) => ({
      activeProjectId: project.projectId,
      projects: [project, ...current.projects],
    }));
    applyProject(project);
    setNewProjectName("");
    setIsCreateProjectDialogOpen(false);
    await refreshProjectsFromRoot();
    setActivePage("series");
  }

  async function handleDeleteProject(project: StoryboardProject) {
    const remaining = projectStore.projects.filter((item) => item.projectId !== project.projectId);
    const nextActive = project.projectId === projectStore.activeProjectId ? remaining[0] : activeProject;
    setProjectStore({
      activeProjectId: nextActive?.projectId ?? "",
      projects: remaining,
    });
    if (nextActive) {
      applyProject(nextActive);
    } else {
      setScript("");
      setAnalysis(buildScriptIndex("", fallbackOptions));
      setHasDraftChanges(false);
    }
    setProjectPendingDelete(null);
    appendLog("project", "warning", `已删除项目 ${project.name}`, "已从本地项目列表移除。");
    if (projectRoot) {
      try {
        await deleteBackendProject(project.projectId);
        appendLog("project-files", "success", "项目文件夹已删除", `${projectRoot.rootName}/${project.folderName || toSafeFolderName(project.name)}`);
        await refreshProjectsFromRoot(projectRoot);
      } catch (error) {
        const message = error instanceof Error ? error.message : "删除项目文件夹失败。";
        appendLog("project-files", "warning", "项目文件夹未删除", message);
      }
    }
  }

  async function loadAndApplyProject(project: StoryboardProject, root = projectRoot) {
    if (!root || project.script) {
      applyProject(project);
      void loadAssetReviewForProject(project.projectId);
      void loadStoryWorkflowForProject(project.projectId);
      return;
    }
    const loadedProject = normalizeProject((await loadBackendProject(project.projectId)).project, fallbackOptions);
    setProjectStore((current) => ({
      ...current,
      projects: current.projects.map((item) => (item.projectId === loadedProject.projectId ? loadedProject : item)),
    }));
    applyProject(loadedProject);
    void loadAssetReviewForProject(loadedProject.projectId);
    void loadStoryWorkflowForProject(loadedProject.projectId);
  }

  async function loadStoryWorkflowForProject(projectId: string) {
    if (!projectId) {
      setStoryWorkflow(null);
      return;
    }
    try {
      const state = await loadStoryWorkflowState(projectId);
      setStoryWorkflow(state);
      appendLog("story-workflow", "info", "分镜阶段状态已读取", `${state.nodes.length} 个节点。`);
    } catch (error) {
      setStoryWorkflow(null);
      appendLog("story-workflow", "warning", "分镜阶段状态读取失败", error instanceof Error ? error.message : "未知错误");
    }
  }

  async function loadAssetReviewForProject(projectId: string) {
    if (!projectId) {
      setAssetReviewBundle(emptyAssetReviewBundle);
      setIsAssetReviewDirty(false);
      return;
    }
    try {
      const bundle = normalizeAssetReviewBundle(await loadProjectAssetReview(projectId));
      setAssetReviewBundle(bundle);
      setIsAssetReviewDirty(false);
      appendLog("asset-review", "info", "资产审阅文件已读取", `${countAssetBundleRows(bundle)} 条记录/真源。`);
    } catch (error) {
      setAssetReviewBundle(emptyAssetReviewBundle);
      setIsAssetReviewDirty(false);
      appendLog("asset-review", "warning", "资产审阅文件未读取", error instanceof Error ? error.message : "未知错误");
    }
  }

  function handleSelectProject(projectId: string) {
    const project = projectStore.projects.find((item) => item.projectId === projectId);
    if (!project) return;
    setProjectStore((current) => ({ ...current, activeProjectId: projectId }));
    void loadAndApplyProject(project);
  }

  function openSeriesProject(projectId: string) {
    handleSelectProject(projectId);
    setActivePage("script");
  }

  async function handleUpdateProjectCover(projectId: string, file: File) {
    const baseProject = projectStore.projects.find((project) => project.projectId === projectId);
    if (!baseProject) return;
    try {
      const dataUrl = await readFileAsDataUrl(file);
      const result = projectRoot
        ? await uploadBackendProjectCover(projectId, file.name, dataUrl)
        : { project: { ...baseProject, coverImage: dataUrl, updatedAt: new Date().toISOString() } };
      const nextProject: StoryboardProject = {
        ...baseProject,
        ...result.project,
        script: result.project.script || baseProject.script,
        analysis: result.project.analysis || baseProject.analysis,
        options: result.project.options || baseProject.options,
      };
      setProjectStore((current) => {
        const projects = current.projects.map((project) => (project.projectId === projectId ? nextProject : project));
        return { ...current, projects };
      });
      if (projectId === activeProject.projectId) {
        updateActiveProject((project) => (project.projectId === projectId ? nextProject : project));
      }
      appendLog("project-files", "success", "项目封面已保存", projectRoot ? `${nextProject.folderName || toSafeFolderName(nextProject.name)}/assets/project` : "当前未连接后端根目录，封面仅保存在本地状态。");
      showToast("项目封面已保存");
    } catch (error) {
      appendLog("project-files", "warning", "项目封面保存失败", error instanceof Error ? error.message : "未知错误");
      showToast("项目封面保存失败");
    }
  }

  async function handleUpdateProjectOptions(projectId: string, nextOptions: AnalysisOptions) {
    const project = projectStore.projects.find((item) => item.projectId === projectId);
    if (!project || JSON.stringify(project.options) === JSON.stringify(nextOptions)) return;
    const nextProject = {
      ...project,
      updatedAt: new Date().toISOString(),
      options: nextOptions,
    };
    setProjectStore((current) => ({
      ...current,
      projects: current.projects.map((item) => item.projectId === projectId ? nextProject : item),
    }));
    if (projectId === activeProject.projectId) {
      setAspectRatio(nextOptions.aspectRatio);
      setContentType(nextOptions.contentType);
      setContentLanguage(nextOptions.contentLanguage);
      setVisualStandard(nextOptions.visualStandard);
    }
    try {
      await saveBackendProject({ ...nextProject, rootName: projectRoot?.rootName });
      showToast("项目设置已保存");
      appendLog("project-options", "info", "项目设置已更新", `${nextOptions.contentType} / ${nextOptions.aspectRatio} / ${visualStandardLabel(nextOptions.visualStandard)}`);
    } catch (error) {
      setProjectStore((current) => ({
        ...current,
        projects: current.projects.map((item) => item.projectId === projectId ? project : item),
      }));
      if (projectId === activeProject.projectId) applyProject(project);
      showToast("项目设置保存失败");
      appendLog("project-options", "error", "项目设置保存失败", error instanceof Error ? error.message : "未知错误");
    }
  }

  function updateImageConfig(config: ImageGenerationConfig) {
    const normalized = normalizeImageConfig(config);
    // Apply the user's current selection immediately; backend persistence may
    // take a round trip and must not delay the right-hand generation panel.
    setImageConfig(normalized);
    saveImageGenerationConfig(normalized);
    void saveBackendImageSettings(normalized)
      .then((settings) => {
        const stored = normalizeImageConfig({ ...settings.image, apiKey: "" });
        setBackendImageHasApiKey(settings.image.hasApiKey);
        setImageConfig(stored);
        saveImageGenerationConfig(stored);
        appendLog("image-config", "success", "生图配置已保存到后端", `${settings.image.provider} / ${settings.image.model}`);
        void refreshBackendStatus();
      })
      .catch((error) => appendLog("image-config", "error", "生图配置保存失败", error instanceof Error ? error.message : "未知错误"));
  }

  function updateAssetReviewBundle(nextBundle: AssetReviewBundle) {
    setAssetReviewBundle(normalizeAssetReviewBundle(nextBundle));
    setIsAssetReviewDirty(true);
  }

  async function handleSaveAssetReview(nextBundle = assetReviewBundle) {
    if (!activeProject.projectId) return;
    try {
      const saved = normalizeAssetReviewBundle(await saveProjectAssetReview(activeProject.projectId, nextBundle));
      setAssetReviewBundle(saved);
      setIsAssetReviewDirty(false);
      appendLog("asset-review", "success", "资产审阅文件已保存", `${countAssetBundleRows(saved)} 条记录/真源。`);
      showToast("资产审阅已保存");
    } catch (error) {
      appendLog("asset-review", "error", "资产审阅保存失败", error instanceof Error ? error.message : "未知错误");
      showToast("资产审阅保存失败");
    }
  }

  async function handleExtractChapterAssets(kind: AssetKind, mode: AssetExtractMode = "preserve") {
    if (!activeProject.projectId || runningAssetExtractKinds.includes(kind)) return;
    const projectId = activeProject.projectId;
    const kindLabel = assetKindLabel(kind);
    setRunningAssetExtractKinds((current) => current.includes(kind) ? current : [...current, kind]);
    const isOverwrite = mode === "overwrite";
    appendLog(
      "asset-review",
      "info",
      isOverwrite ? `开始重新提取${kindLabel}资产` : `开始按章节提取${kindLabel}资产`,
      isOverwrite
        ? `忽略现有${kindLabel}资产并重新分析；失败后可从本类检查点续跑。`
        : `保留现有${kindLabel} ID 和图片；本类按章节串行，失败后可从检查点续跑。`,
    );
    try {
      const result = await extractProjectChapterAssets(projectId, kind, mode);
      const bundle = normalizeAssetReviewBundle(result.bundle);
      if (projectId !== activeProject.projectId) return;
      setAssetReviewBundle((current) => {
        const normalizedCurrent = normalizeAssetReviewBundle(current);
        return {
          records: { ...normalizedCurrent.records, [kind]: bundle.records[kind] },
          trueSources: { ...normalizedCurrent.trueSources, [kind]: bundle.trueSources[kind] },
        };
      });
      setIsAssetReviewDirty(false);
      void refreshBackendStatus();
      const resumedCount = result.execution.resumedChapters.length;
      const executedCount = result.execution.executedChapters.length;
      const executionDetail = resumedCount
        ? `从检查点恢复 ${resumedCount} 章，新调用 LLM ${executedCount} 章。`
        : `新调用 LLM ${executedCount} 章。`;
      appendLog(
        "asset-review",
        "success",
        `${kindLabel}资产提取完成`,
        `${executionDetail}${bundle.records[kind].length} 条记录，${bundle.trueSources[kind].length} 条真源。`,
      );
      showToast(resumedCount && !executedCount ? `${kindLabel}资产已从检查点恢复` : `${kindLabel}资产提取完成`);
    } catch (error) {
      appendLog("asset-review", "error", `${kindLabel}资产提取失败`, error instanceof Error ? error.message : "未知错误");
      showToast(`${kindLabel}资产提取失败`);
    } finally {
      setRunningAssetExtractKinds((current) => current.filter((item) => item !== kind));
    }
  }

  async function handleRunStoryWorkflowNode(nodeId: StoryWorkflowNodeId, options: StoryWorkflowRunOptions = {}) {
    if (!activeProject.projectId || runningStoryNodeId || runningStoryBatchLabel) return null;
    const nodeTitle = storyWorkflow?.nodes.find((node) => node.id === nodeId)?.title ?? nodeId;
    setRunningStoryNodeId(nodeId);
    appendLog("story-workflow", "info", `开始执行 ${nodeTitle}`, options.chapterId ? `当前章节：${options.chapterId}` : "后端将读取项目剧本、规则包 Prompt 和已存在节点产物。");
    try {
      const result = await runStoryWorkflowNode(activeProject.projectId, {
        nodeId,
        episodeId: options.episodeId || selectedEpisodeId,
        sceneId: options.sceneId || selectedWorkflowSceneId,
        chapterId: options.chapterId,
        blockId: options.blockId,
        blockStart: options.blockStart,
        blockEnd: options.blockEnd,
        executionMode: options.executionMode,
        targetChapterCount: options.targetChapterCount,
      });
      setStoryWorkflow((current) => {
        if (!current) return current;
        if (nodeId === "chapter_summary") return current;
        return {
          ...current,
          artifacts: {
            ...current.artifacts,
            [nodeId]: result.artifact,
          },
        };
      });
      void refreshBackendStatus();
      void loadStoryWorkflowForProject(activeProject.projectId);
      if (result.artifact.status === "error") {
        appendLog("story-workflow", "error", `${nodeTitle} 执行失败`, result.artifact.error || "节点返回错误状态。");
        showToast(`${nodeTitle} 执行失败`);
        return result.artifact;
      }
      appendLog("story-workflow", "success", `${nodeTitle} 执行完成`, workflowArtifactWriteMessage(nodeId, options.episodeId || selectedEpisodeId, options.sceneId || selectedWorkflowSceneId, options.chapterId));
      showToast(`${nodeTitle} 执行完成`);
      return result.artifact;
    } catch (error) {
      appendLog("story-workflow", "error", `${nodeTitle} 执行失败`, error instanceof Error ? error.message : "未知错误");
      showToast(`${nodeTitle} 执行失败`);
      void loadStoryWorkflowForProject(activeProject.projectId);
      void refreshBackendStatus();
      return null;
    } finally {
      setRunningStoryNodeId("");
    }
  }

  async function handleRunStoryWorkflowNodes(nodeIds: StoryWorkflowNodeId[], label: string, options: StoryWorkflowRunOptions = {}) {
    if (!activeProject.projectId || runningStoryNodeId || runningStoryBatchLabel) return;
    setRunningStoryBatchLabel(label);
    const nodeTitles = nodeIds.map((nodeId) => storyWorkflow?.nodes.find((node) => node.id === nodeId)?.title ?? nodeId);
    appendLog("story-workflow", "info", `开始执行 ${label}`, nodeTitles.join(" -> "));
    try {
      const result = await runStoryWorkflowAll(activeProject.projectId, {
        nodeId: nodeIds[0],
        nodeIds,
        episodeId: options.episodeId || selectedEpisodeId,
        sceneId: options.sceneId || selectedWorkflowSceneId,
        chapterId: options.chapterId,
        chapterIds: options.chapterIds,
        blockId: options.blockId,
        blockStart: options.blockStart,
        blockEnd: options.blockEnd,
        executionMode: options.executionMode,
        targetChapterCount: options.targetChapterCount,
      });
      setStoryWorkflow((current) => {
        if (!current) return current;
        const nextArtifacts = { ...current.artifacts };
        for (const artifact of result.artifacts) {
          if (artifact.nodeId !== "chapter_summary") nextArtifacts[artifact.nodeId] = artifact;
        }
        return { ...current, artifacts: nextArtifacts };
      });
      void refreshBackendStatus();
      void loadStoryWorkflowForProject(activeProject.projectId);
      appendLog("story-workflow", "success", `${label} 执行完成`, `${result.artifacts.length} 个节点已写入 artifacts/story_workflow；分镜/视频节点按当前集场隔离保存。`);
      showToast(`${label} 执行完成`);
    } catch (error) {
      appendLog("story-workflow", "error", `${label} 执行失败`, error instanceof Error ? error.message : "未知错误");
      showToast(`${label} 执行失败`);
      void loadStoryWorkflowForProject(activeProject.projectId);
      void refreshBackendStatus();
    } finally {
      setRunningStoryBatchLabel("");
    }
  }

  async function handleRunStoryWorkflowEpisodeScenes(nodeIds: StoryWorkflowNodeId[], sceneIds: string[], options: StoryWorkflowRunOptions = {}) {
    const uniqueSceneIds = sceneIds.filter((sceneId, index) => sceneId && sceneIds.indexOf(sceneId) === index);
    if (!activeProject.projectId || runningStoryNodeId || runningStoryBatchLabel || !uniqueSceneIds.length) return;
    const episodeId = options.episodeId || selectedEpisodeId;
    setRunningStoryBatchLabel("本集全部场次");
    appendLog("story-workflow", "info", "开始执行本集全部场次", `${episodeId}：${uniqueSceneIds.join(" -> ")}`);
    try {
      let artifactCount = 0;
      const episodeNodeIds = nodeIds.filter((nodeId) => nodeId === "episode_summary");
      const sceneNodeIds = nodeIds.filter((nodeId) => nodeId !== "episode_summary");
      if (episodeNodeIds.length) {
        const result = await runStoryWorkflowAll(activeProject.projectId, {
          nodeId: episodeNodeIds[0],
          nodeIds: episodeNodeIds,
          episodeId,
          sceneId: uniqueSceneIds[0],
          executionMode: options.executionMode,
        });
        artifactCount += result.artifacts.length;
        setStoryWorkflow((current) => {
          if (!current) return current;
          const nextArtifacts = { ...current.artifacts };
          for (const artifact of result.artifacts) nextArtifacts[artifact.nodeId] = artifact;
          return { ...current, artifacts: nextArtifacts };
        });
      }
      for (const sceneId of uniqueSceneIds) {
        if (!sceneNodeIds.length) break;
        const result = await runStoryWorkflowAll(activeProject.projectId, {
          nodeId: sceneNodeIds[0],
          nodeIds: sceneNodeIds,
          episodeId,
          sceneId,
          executionMode: options.executionMode,
        });
        artifactCount += result.artifacts.length;
        setStoryWorkflow((current) => {
          if (!current) return current;
          const nextArtifacts = { ...current.artifacts };
          for (const artifact of result.artifacts) {
            if (artifact.nodeId !== "chapter_summary") nextArtifacts[artifact.nodeId] = artifact;
          }
          return { ...current, artifacts: nextArtifacts };
        });
      }
      void refreshBackendStatus();
      void loadStoryWorkflowForProject(activeProject.projectId);
      appendLog("story-workflow", "success", "本集全部场次执行完成", `单集上下文分析 1 次，${uniqueSceneIds.length} 个场次分别处理，共写入 ${artifactCount} 个节点产物。`);
      showToast("本集全部场次执行完成");
    } catch (error) {
      appendLog("story-workflow", "error", "本集全部场次执行失败", error instanceof Error ? error.message : "未知错误");
      showToast("本集全部场次执行失败");
      void loadStoryWorkflowForProject(activeProject.projectId);
      void refreshBackendStatus();
    } finally {
      setRunningStoryBatchLabel("");
    }
  }

  async function handleFilesUpload(files: FileList | null) {
    if (!files?.length) return;
    try {
      const converted: ScriptImportResult[] = [];
      for (const file of Array.from(files)) converted.push(await handleConvertScriptFile(file));
      const merged = converted.map((item, index) => ensureEpisodeHeading(item.text, index + 1)).filter(Boolean).join("\n");
      await applyScriptToProject(merged, false, "分集剧本已导入");
      appendLog("input", "info", "分集剧本已导入", `${converted.length} 个文件，${merged.length.toLocaleString()} 字。`);
    } catch {
      return;
    }
  }

  async function handleEpisodeFileUpload(file: File | undefined, mode: "append" | "replace", episodeNumber: number) {
    if (!file) return;
    let imported: ScriptImportResult;
    try {
      imported = await handleConvertScriptFile(file);
    } catch {
      return;
    }
    const text = imported.text;
    const episodeNumberSafe = Math.max(1, Math.floor(episodeNumber || 1));
    const currentPreview = splitScriptIntoEpisodes(script, episodeSplitRules);
    const nextEpisodeText = ensureEpisodeHeading(text, mode === "append" ? currentPreview.episodes.length + 1 : episodeNumberSafe);
    if (mode === "append") {
      await applyScriptToProject([script.trim(), nextEpisodeText].filter(Boolean).join("\n"), false, "单集已追加");
      appendLog("input", "info", "单集已追加", `${file.name} -> 第 ${currentPreview.episodes.length + 1} 集。`);
      return;
    }
    const nextEpisodes = currentPreview.episodes.length ? [...currentPreview.episodes] : [];
    const replaceIndex = episodeNumberSafe - 1;
    while (nextEpisodes.length <= replaceIndex) {
      const number = nextEpisodes.length + 1;
      nextEpisodes.push({ episodeNumber: number, title: `第${number}集`, text: `第${number}集` });
    }
    nextEpisodes[replaceIndex] = {
      episodeNumber: episodeNumberSafe,
      title: `第${episodeNumberSafe}集`,
      text: nextEpisodeText,
    };
    await applyScriptToProject(nextEpisodes.map((episode) => episode.text.trim()).filter(Boolean).join("\n"), false, "单集已替换");
    appendLog("input", "info", "单集已替换", `${file.name} -> 第 ${episodeNumberSafe} 集。`);
  }

  async function handleConvertScriptFile(file: File): Promise<ScriptImportResult> {
    try {
      const result = await convertScriptFile(file);
      appendLog(
        "input",
        "success",
        "剧本文件已转为纯文本",
        `${result.filename} / ${result.sourceFormat.toUpperCase()} / ${result.characterCount.toLocaleString()} 字${result.warnings.length ? ` / ${result.warnings.join("；")}` : ""}`,
      );
      return result;
    } catch (error) {
      const message = error instanceof Error ? error.message : "文件转换失败。";
      appendLog("input", "error", "剧本文件转换失败", `${file.name} / ${message}`);
      showToast(message);
      throw error;
    }
  }

  async function applyScriptToProject(
    nextScript: string,
    shouldPersist: boolean,
    message: string,
    sourceUpdateMode: "replace" | "incremental" = "replace",
  ) {
    const nextAnalysis = buildScriptIndex(nextScript, options);
    setScript(nextScript);
    setAnalysis(nextAnalysis);
    setSelectedEpisodeId(nextAnalysis.episodes[0]?.episodeId ?? "EP01");
    setIsScriptTruthReady(false);
    updateActiveProject((project) =>
      updateProjectSnapshot(project, {
        projectId: project.projectId,
        name: project.name,
        script: nextScript,
        options,
        analysis: nextAnalysis,
      }),
    );
    setHasDraftChanges(!shouldPersist);
    appendLog("input", shouldPersist ? "success" : "info", message, `${nextAnalysis.episodes.length} 集 / ${nextScript.length.toLocaleString()} 字。`);
    if (shouldPersist && projectRoot) {
      const savedProject = updateProjectSnapshot(activeProject, {
        projectId: activeProject.projectId,
        name: activeProject.name,
        script: nextScript,
        options,
        analysis: nextAnalysis,
      });
      try {
        await saveBackendProject({ ...savedProject, rootName: projectRoot.rootName }, sourceUpdateMode);
        appendLog("project-files", "success", "分集剧本已写入后端项目文件夹", `${projectRoot.rootName}/${savedProject.folderName || toSafeFolderName(savedProject.name)}/input/episodes`);
      } catch (error) {
        appendLog("project-files", "warning", "分集剧本写入后端失败", error instanceof Error ? error.message : "未知错误");
        throw error;
      }
    }
  }

  function updateOption(update: () => void) {
    update();
    setHasDraftChanges(true);
  }

  function updateEpisodeSplitRules(rules: EpisodeSplitRule[]) {
    setEpisodeSplitRules(rules);
    saveEpisodeSplitRules(rules);
    appendLog("script-check", "info", "分集规则已更新", `${rules.filter((rule) => rule.enabled).length} 条启用。`);
  }

  async function handleRunScriptCheck(): Promise<ScriptFormatCheckResult> {
    appendLog("script-check", "info", "开始剧本格式化校检", `${script.length.toLocaleString()} 字，一次校检任务；每集仅调用一次 LLM。`);
    try {
      const result = await runProjectScriptFormatCheck(activeProject.projectId);
      appendLog(
        "script-check",
        result.status === "pass" ? "success" : "warning",
        result.status === "pass" ? "剧本格式化校检通过" : "剧本格式化校检不通过",
        result.status === "pass"
          ? `${result.episodes.filter((episode) => episode.changed).length} 集有改动，程序检查通过，等待人工确认真源。`
          : `${result.episodes.filter((episode) => episode.status === "fail").length} 集程序检查不通过，结果仍可逐集对照。`,
      );
      showToast(result.status === "pass" ? "校检完成，等待确认" : "校检完成，请检查标记分集");
      void refreshBackendStatus();
      return result;
    } catch (error) {
      const message = error instanceof Error ? error.message : "未知错误";
      appendLog("script-check", "error", "剧本格式化校检失败", message);
      showToast("校检失败");
      void refreshBackendStatus();
      throw error;
    }
  }

  async function handleAdoptScriptCheck(episodes: Array<{ episodeId: string; script: string; llmError?: string }>, promptId: string): Promise<ScriptFormatCheckResult> {
    try {
      const result = await adoptProjectScriptFormat(activeProject.projectId, episodes, promptId);
      setIsScriptTruthReady(true);
      appendLog("script-check", "success", "校检稿已确认为剧本真源", `${result.episodes.length} 集已写入统一真源目录。`);
      showToast("校检稿已采用");
      return result;
    } catch (error) {
      const message = error instanceof Error ? error.message : "未知错误";
      appendLog("script-check", "error", "采用校检稿失败", message);
      showToast("采用校检稿失败");
      throw error;
    }
  }

  async function handleRetryScriptCheckEpisode(episodeId: string): Promise<ScriptFormatEpisodeResult> {
    appendLog("script-check", "info", "重试单集格式化校检", episodeId);
    try {
      const episode = await retryProjectScriptFormatEpisode(activeProject.projectId, episodeId);
      appendLog(
        "script-check",
        episode.status === "pass" ? "success" : "warning",
        episode.status === "pass" ? "单集校检通过" : "单集校检仍未通过",
        episode.llmError || episode.validationIssues.join("；") || episodeId,
      );
      showToast(episode.status === "pass" ? `${episodeId} 重试通过` : `${episodeId} 重试完成，请检查结果`);
      void refreshBackendStatus();
      return episode;
    } catch (error) {
      const message = error instanceof Error ? error.message : "未知错误";
      appendLog("script-check", "error", "单集校检重试失败", `${episodeId}：${message}`);
      showToast(`${episodeId} 重试失败`);
      void refreshBackendStatus();
      throw error;
    }
  }

  async function handleSkipScriptCheck(): Promise<ScriptFormatCheckResult> {
    try {
      const result = await useProjectSourceAsScriptTruth(activeProject.projectId);
      setIsScriptTruthReady(true);
      appendLog("script-check", "success", "已跳过剧本格式化校检", `${result.episodes.length} 集原始分集稿已复制为后续真源，未调用 LLM。`);
      showToast("已跳过校检并沿用原稿");
      return result;
    } catch (error) {
      const message = error instanceof Error ? error.message : "未知错误";
      appendLog("script-check", "error", "跳过校检失败", message);
      showToast("跳过校检失败");
      throw error;
    }
  }

  function handleLoadScriptCheck() {
    return loadProjectScriptFormatCheck(activeProject.projectId).then((result) => {
      setIsScriptTruthReady(Boolean(result));
      return result;
    });
  }

  async function handleSaveFormattedEpisode(episodeId: string, nextScript: string) {
    const result = await saveProjectScriptFormatDraft(activeProject.projectId, episodeId, nextScript);
    setIsScriptTruthReady(true);
    appendLog("script-check", "success", "人工校检稿已保存", `${episodeId} 已更新，原始分集稿未改动。`);
    showToast("校检稿已保存");
    return result;
  }

  function appendLog(source: string, level: DevLogLevel, message: string, detail?: string) {
    setDevLogs((current) => [createDevLog(source, level, message, detail), ...current].slice(0, 80));
  }

  async function refreshBackendStatus() {
    try {
      const [health, settings, rulepacks, promptLibraryResult, llmProviders, imageProviders, videoProviders, logs, imageLogs, imageTasks] = await Promise.all([
        getBackendHealth(),
        getBackendSettings(),
        listBackendRulepacks(),
        loadBackendPromptLibrary(),
        listBackendLlmProviders(),
        listBackendImageProviders(),
        listBackendVideoProviders(),
        listBackendLlmLogs(80),
        listBackendImageLogs(120),
        listBackendImageTasks(120),
      ]);
      setBackendHealth(health);
      setGeneralConfig(settings.general);
      setBackendRulepacks(rulepacks.rulepacks);
      setBackendPromptLibrary(promptLibraryResult);
      setBackendLlmProviders(llmProviders.providers);
      setBackendImageProviders(imageProviders.providers);
      setBackendVideoProviders(videoProviders.providers);
      setBackendLlmLogs(logs.logs);
      setBackendImageLogs(imageLogs.logs);
      setBackendImageTasks(imageTasks.tasks);
      setBackendLlmHasApiKey(settings.llm.hasApiKey);
      setAgentConfig({ ...settings.agent });
      setBackendImageHasApiKey(settings.image.hasApiKey);
      setVideoConfig((current) => ({ ...settings.video, apiKey: current.apiKey } as VideoGenerationConfig));
      setLlmConfig((current) =>
        normalizeLlmConfig({
          ...current,
          provider: settings.llm.provider,
          name: settings.llm.name,
          protocol: settings.llm.protocol,
          model: settings.llm.model,
          baseUrl: settings.llm.baseUrl,
          hasApiKey: settings.llm.hasApiKey,
          temperature: settings.llm.temperature,
          reasoningEffort: settings.llm.reasoningEffort,
          jsonMode: settings.llm.jsonMode,
          apiKey: current.apiKey,
        }),
      );
      const storedImageConfig = normalizeImageConfig({ ...settings.image, apiKey: "" });
      setImageConfig(storedImageConfig);
      saveImageGenerationConfig(storedImageConfig);
    } catch (error) {
      appendLog("backend", "error", "后端状态读取失败", error instanceof Error ? error.message : "未知错误");
    }
  }

  async function updateLlmConfig(config: LlmExecutorConfig) {
    const normalized = normalizeLlmConfig(config);
    try {
      const settings = await saveBackendLlmSettings(normalized);
      const stored = normalizeLlmConfig({ ...settings.llm, mode: "openai-compatible", apiKey: "" });
      setBackendLlmHasApiKey(settings.llm.hasApiKey);
      setLlmConfig(stored);
      saveLlmExecutorConfig(stored);
      appendLog("llm-config", "success", "LLM 配置已保存到后端", `${settings.llm.name} / ${settings.llm.model}`);
      void refreshBackendStatus();
    } catch (error) {
      appendLog("llm-config", "error", "LLM 配置保存到后端失败", error instanceof Error ? error.message : "未知错误");
      throw error;
    }
  }

  async function updateAgentConfig(config: AgentProviderConfig) {
    const apiKey = config.apiKey === "******" ? "" : config.apiKey;
    try {
      const settings = await saveBackendAgentSettings({ ...config, apiKey });
        setAgentConfig({ ...settings.agent });
      appendLog("agent-config", "success", "Codex CLI Provider 已保存", `${settings.agent.name} / ${settings.agent.model}`);
      void refreshBackendStatus();
    } catch (error) {
      appendLog("agent-config", "error", "Codex CLI Provider 保存失败", error instanceof Error ? error.message : "未知错误");
      throw error;
    }
  }

  async function updateVideoConfig(config: VideoGenerationConfig & { apiKey?: string }) {
    const settings = await saveBackendVideoSettings(config);
    setVideoConfig((current) => ({ ...settings.video, apiKey: config.apiKey?.trim() ? "" : current.apiKey } as VideoGenerationConfig));
    setBackendVideoProviders((await listBackendVideoProviders()).providers);
  }

  async function createVideoProvider() {
    const result = await createBackendVideoProvider({ name: "新视频 Provider", protocol: "openai-videos" });
    setVideoConfig((result.settings.video as unknown) as VideoGenerationConfig);
    setBackendVideoProviders(result.providers);
  }

  async function deleteVideoProvider(providerId: string) {
    const result = await deleteBackendVideoProvider(providerId);
    setVideoConfig((result.settings.video as unknown) as VideoGenerationConfig);
    setBackendVideoProviders(result.providers);
  }

  async function createAgentProvider() {
    const result = await createBackendAgentProvider({ name: "新 Agent Provider" });
    setAgentConfig({ ...result.settings.agent });
    void refreshBackendStatus();
  }

  async function deleteAgentProvider(providerId: string) {
    const result = await deleteBackendAgentProvider(providerId);
    setAgentConfig({ ...result.settings.agent });
    void refreshBackendStatus();
  }

  async function createLlmProvider() {
    try {
      const result = await createBackendLlmProvider({ name: "新供应商", protocol: "openai-chat-completions" });
      const stored = normalizeLlmConfig({ ...result.settings.llm, mode: "openai-compatible", apiKey: "" });
      setBackendLlmProviders(result.providers);
      setBackendLlmHasApiKey(result.settings.llm.hasApiKey);
      setLlmConfig(stored);
      saveLlmExecutorConfig(stored);
      appendLog("llm-config", "success", "已新增文本供应商", stored.name);
    } catch (error) {
      appendLog("llm-config", "error", "新增文本供应商失败", error instanceof Error ? error.message : "未知错误");
      throw error;
    }
  }

  async function deleteLlmProvider(providerId: string) {
    try {
      const result = await deleteBackendLlmProvider(providerId);
      const stored = normalizeLlmConfig({ ...result.settings.llm, mode: "openai-compatible", apiKey: "" });
      setBackendLlmProviders(result.providers);
      setBackendLlmHasApiKey(result.settings.llm.hasApiKey);
      setLlmConfig(stored);
      saveLlmExecutorConfig(stored);
      appendLog("llm-config", "warning", "已删除文本供应商", providerId);
    } catch (error) {
      appendLog("llm-config", "error", "删除文本供应商失败", error instanceof Error ? error.message : "未知错误");
      throw error;
    }
  }

  function updateGeneralConfig(config: BackendSettings["general"]) {
    void saveBackendGeneralSettings(config)
      .then((settings) => {
        setGeneralConfig(settings.general);
        appendLog("general-config", "success", "基本配置已保存", `生图并发数：${settings.general.imageConcurrency}`);
        void refreshBackendStatus();
      })
      .catch((error) => appendLog("general-config", "error", "基本配置保存失败", error instanceof Error ? error.message : "未知错误"));
  }

  async function handleCreateBackendPromptVersion(input: { promptId: string; sourceVersionId?: string; name?: string; description?: string; content?: string }) {
    try {
      const result = await createBackendPromptVersion(input);
      setBackendPromptLibrary(result.library);
      appendLog("prompt-library", "success", "提示词版本已新建", result.version.name);
      void refreshBackendStatus();
    } catch (error) {
      appendLog("prompt-library", "error", "新建提示词版本失败", error instanceof Error ? error.message : "未知错误");
    }
  }

  async function handleUpdateBackendPromptVersion(versionId: string, input: { name?: string; description?: string; content?: string }) {
    try {
      const result = await updateBackendPromptVersion(versionId, input);
      setBackendPromptLibrary(result.library);
      appendLog("prompt-library", "success", "提示词版本已保存", result.version.name);
      void refreshBackendStatus();
    } catch (error) {
      appendLog("prompt-library", "error", "保存提示词版本失败", error instanceof Error ? error.message : "未知错误");
    }
  }

  async function handleDeleteBackendPromptVersion(versionId: string) {
    try {
      const result = await deleteBackendPromptVersion(versionId);
      setBackendPromptLibrary(result.library);
      appendLog("prompt-library", "warning", "提示词版本已删除", versionId);
      void refreshBackendStatus();
    } catch (error) {
      appendLog("prompt-library", "error", "删除提示词版本失败", error instanceof Error ? error.message : "未知错误");
    }
  }

  async function handleActivateBackendPromptVersion(promptId: string, versionId: string) {
    try {
      const result = await activateBackendPromptVersion(promptId, versionId);
      setBackendPromptLibrary(result.library);
      appendLog("prompt-library", "success", "当前提示词版本已启用", result.version.name);
      void refreshBackendStatus();
    } catch (error) {
      appendLog("prompt-library", "error", "启用提示词版本失败", error instanceof Error ? error.message : "未知错误");
    }
  }

  async function clearBackendLogs() {
    try {
      await clearBackendLlmLogs();
      setBackendLlmLogs([]);
      appendLog("backend-log", "info", "后端 LLM 日志已清空");
    } catch (error) {
      appendLog("backend-log", "error", "清空后端 LLM 日志失败", error instanceof Error ? error.message : "未知错误");
    }
  }

  async function clearBackendTaskLogs() {
    try {
      await Promise.all([clearBackendLlmLogs(), clearBackendImageLogs()]);
      setBackendLlmLogs([]);
      setBackendImageLogs([]);
      setBackendImageTasks([]);
      setBackendLlmLogDetail(null);
      setBackendImageLogDetail(null);
      appendLog("backend-log", "info", "任务记录已清空");
    } catch (error) {
      appendLog("backend-log", "error", "清空任务记录失败", error instanceof Error ? error.message : "未知错误");
    }
  }

  async function inspectBackendLlmLog(logId: string) {
    try {
      const detail = await getBackendLlmLog(logId);
      setBackendLlmLogDetail(detail.log);
    } catch (error) {
      appendLog("backend-log", "error", "读取 LLM 日志详情失败", error instanceof Error ? error.message : "未知错误");
    }
  }

  async function inspectBackendImageLog(logId: string) {
    try {
      const detail = await getBackendImageLog(logId);
      setBackendImageLogDetail(detail.log);
      setBackendLlmLogDetail(null);
    } catch (error) {
      appendLog("backend-log", "error", "读取图片任务详情失败", error instanceof Error ? error.message : "未知错误");
    }
  }

  function showToast(message: string) {
    setToast(message);
    window.setTimeout(() => setToast(""), 2200);
  }

  return (
    <main className="app-shell" data-theme={themeMode === "dark" ? "dark" : "light"}>
      <section className={`workspace ${isCollapsed ? "nav-collapsed" : ""} ${activePage === "episode" ? "episode-mode" : ""}`}>
        <aside className="left-pane">
          <AppNav
            activePage={activePage}
            isCollapsed={isCollapsed}
            setActivePage={setActivePage}
            onToggleCollapse={() => setIsNavCollapsed(isCollapsed ? "false" : "true")}
            onToggleLogs={() => setIsLogCollapsed(isLogCollapsed === "true" ? "false" : "true")}
            logIssueCount={devLogIssueCount}
            isScriptTruthReady={isScriptTruthReady === true}
            hasPendingScriptCheck={hasPendingScriptCheck}
            hasActiveProject={Boolean(activeProject?.projectId)}
          />
        </aside>

        <section className="right-pane">
          <TopBar
            project={activeProject}
            activePage={activePage}
            selectedEpisodeId={selectedEpisodeId}
            runningTasks={runningTopTasks}
            themeMode={themeMode === "dark" ? "dark" : "light"}
            onNavigate={setActivePage}
            onToggleTheme={() => setThemeMode(themeMode === "dark" ? "light" : "dark")}
            onOpenTools={() => setIsToolDrawerOpen(true)}
          />
          {toast && <div className="toast">{toast}</div>}
          {activePage === "projects" && (
            <ProjectCenterView
              projects={projectStore.projects}
              activeProjectId={projectStore.activeProjectId}
              onOpenCreateProject={() => {
                setNewProjectName("");
                setIsCreateProjectDialogOpen(true);
              }}
              onOpenProject={openSeriesProject}
              onRequestDeleteProject={setProjectPendingDelete}
              onUpdateProjectCover={handleUpdateProjectCover}
              onUpdateProjectOptions={(projectId, value) => void handleUpdateProjectOptions(projectId, value)}
            />
          )}
          {activePage === "script" && (
            <ScriptWorkspace
              projectId={activeProject.projectId}
              script={script}
              analysis={analysis}
              onEpisodeFileUpload={handleEpisodeFileUpload}
              onBatchEpisodeUpload={handleFilesUpload}
              onConvertScriptFile={handleConvertScriptFile}
              onRunScriptCheck={handleRunScriptCheck}
              onAdoptScriptCheck={handleAdoptScriptCheck}
              onSkipScriptCheck={handleSkipScriptCheck}
              onLoadScriptCheck={handleLoadScriptCheck}
              onSaveFormattedEpisode={handleSaveFormattedEpisode}
              onRetryFormattedEpisode={handleRetryScriptCheckEpisode}
              onPendingDecisionChange={setHasPendingScriptCheck}
              episodeSplitRules={episodeSplitRules}
              onOpenRuleConfig={() => setIsScriptRuleDialogOpen(true)}
              onEpisodeSplitRulesChange={updateEpisodeSplitRules}
              onConfirmSplitScript={async (nextScript, updateMode) => {
                await applyScriptToProject(nextScript, true, "合集分集已确认并保存", updateMode);
                showToast("分集已确认并保存");
              }}
            />
          )}
          {activePage === "assets" && (
            <AssetReviewView
              projectId={activeProject.projectId}
              bundle={assetReviewBundle}
              isDirty={isAssetReviewDirty}
              runningExtractKinds={runningAssetExtractKinds}
              onChange={updateAssetReviewBundle}
              onSave={(bundle) => void handleSaveAssetReview(bundle)}
              onExtractChapterAssets={(kind, mode) => void handleExtractChapterAssets(kind, mode)}
              onImageEvent={(level, message, detail) => {
                appendLog("asset-image", level, message, detail);
                showToast(message);
                void refreshBackendStatus();
              }}
              onTaskRefresh={() => void refreshBackendStatus()}
            />
          )}
          {activePage === "planning" && (
            <StoryPlanningView
              projectId={activeProject.projectId}
              state={storyWorkflow}
              runningNodeId={runningStoryNodeId}
              runningBatchLabel={runningStoryBatchLabel}
              onRunNode={handleRunStoryWorkflowNode}
              onRunNodes={(nodeIds, options) => void handleRunStoryWorkflowNodes(nodeIds, "剧本统筹", options)}
              onRefresh={() => void loadStoryWorkflowForProject(activeProject.projectId)}
            />
          )}
          {activePage === "storyboard" && (
            <StoryboardPlanningView
              projectId={activeProject.projectId}
              state={storyWorkflow}
              episodes={analysis.episodes}
              selectedEpisodeId={selectedEpisodeId}
              onSelectEpisode={setSelectedEpisodeId}
              selectedSceneId={selectedWorkflowSceneId}
              onSelectScene={setSelectedWorkflowSceneId}
              executionMode={storyboardExecutionMode}
              onExecutionModeChange={setStoryboardExecutionMode}
              runningNodeId={runningStoryNodeId}
              runningBatchLabel={runningStoryBatchLabel}
              onRunNode={handleRunStoryWorkflowNode}
              onRunNodes={(nodeIds, options) => void handleRunStoryWorkflowNodes(nodeIds, "分镜统筹", options)}
              onRunEpisodeScenes={(nodeIds, sceneIds, options) => void handleRunStoryWorkflowEpisodeScenes(nodeIds, sceneIds, options)}
              onRefresh={() => void loadStoryWorkflowForProject(activeProject.projectId)}
            />
          )}
          {activePage === "video" && (
            <VideoGenerationView
              projectId={activeProject.projectId}
              state={storyWorkflow}
              selectedEpisodeId={selectedEpisodeId}
              onSelectEpisode={setSelectedEpisodeId}
              selectedSceneId={selectedWorkflowSceneId}
              onSelectScene={setSelectedWorkflowSceneId}
            />
          )}
          {["series", "series-analysis", "series-assets", "series-continuity", "series-episodes"].includes(activePage) && (
            <SeriesWorkspaceView
              key={activeProject.projectId || "empty-series-workspace"}
              project={activeProject}
              analysis={analysis}
              onBackToProjects={() => setActivePage("projects")}
              onOpenGlobalStage={setActivePage}
              initialWorkspaceStage={activePage === "series-analysis" ? "analysis" : activePage === "series-assets" ? "assets" : activePage === "series-continuity" ? "continuity" : activePage === "series-episodes" ? "episodes" : "overview"}
              onNavigateShellPage={setActivePage}
              onPipelineChange={setSeriesPipeline}
              onEnterEpisode={(episodeId) => { setSelectedEpisodeId(episodeId); setActivePage("episode"); }}
              onOpenDeployment={() => setActivePage("deployment")}
            />
          )}
          {activePage === "episode" && (
            <EpisodeWorkspaceView
              project={activeProject}
              episode={analysis.episodes.find((episode) => episode.episodeId === selectedEpisodeId) ?? analysis.episodes[0]}
              episodes={analysis.episodes}
              workflow={storyWorkflow}
              isScriptTruthReady={isScriptTruthReady === true}
              onBackToSeries={() => setActivePage("series")}
              onSelectEpisode={setSelectedEpisodeId}
              onOpenStage={(stage) => {
                if (stage === "script") setActivePage("script");
                else if (stage === "assets") setActivePage("assets");
                else if (stage === "storyboard") setActivePage("storyboard");
                else if (stage === "video") setActivePage("video");
              }}
            />
          )}
          {activePage === "deployment" && <DeploymentPreviewView projectId={activeProject.projectId} />}
          {activePage === "tasks" && (
            <TaskRecordView
              llmLogs={backendLlmLogs}
              imageLogs={backendImageLogs}
              imageTasks={backendImageTasks}
              llmDetail={backendLlmLogDetail}
              imageDetail={backendImageLogDetail}
              onRefresh={() => void refreshBackendStatus()}
              onInspectLlmLog={(logId) => void inspectBackendLlmLog(logId)}
              onInspectImageLog={(logId) => void inspectBackendImageLog(logId)}
              onClearAll={() => void clearBackendTaskLogs()}
            />
          )}
          {activePage === "pipeline" && (
            <PipelineConfigView
              llmConfig={llmConfig}
              backendHealth={backendHealth}
              backendPromptLibrary={backendPromptLibrary}
              backendLlmLogs={backendLlmLogs}
              backendLlmLogDetail={backendLlmLogDetail}
              backendLlmHasApiKey={backendLlmHasApiKey}
              agentConfig={agentConfig}
              llmProviders={backendLlmProviders}
              generalConfig={generalConfig}
              imageConfig={imageConfig}
              imageProviders={backendImageProviders}
              videoConfig={videoConfig}
              videoProviders={backendVideoProviders}
              backendImageHasApiKey={backendImageHasApiKey}
              projectRoots={projectRoots}
              activeProjectRoot={projectRoot}
              onRefreshBackendStatus={() => void refreshBackendStatus()}
              onClearBackendLogs={() => void clearBackendLogs()}
              onInspectBackendLlmLog={(logId) => void inspectBackendLlmLog(logId)}
              onCloseBackendLlmLog={() => setBackendLlmLogDetail(null)}
              onGeneralConfigChange={updateGeneralConfig}
              onLlmConfigChange={updateLlmConfig}
              onAgentConfigChange={updateAgentConfig}
              onCreateAgentProvider={createAgentProvider}
              onDeleteAgentProvider={deleteAgentProvider}
              onCreateLlmProvider={() => createLlmProvider()}
              onDeleteLlmProvider={(providerId) => deleteLlmProvider(providerId)}
              onImageConfigChange={updateImageConfig}
              onVideoConfigChange={updateVideoConfig}
              onCreateVideoProvider={createVideoProvider}
              onDeleteVideoProvider={deleteVideoProvider}
              onPickProjectRoot={() => void handlePickProjectRoot()}
              onOpenManualProjectRoot={() => setIsRootDialogOpen(true)}
              onSelectProjectRoot={(root) => void handleSelectProjectRoot(root)}
              onRemoveProjectRoot={setRootPendingRemove}
              onRefreshProjectRoot={() => void refreshProjectsFromRoot()}
              onCreatePromptVersion={(input) => void handleCreateBackendPromptVersion(input)}
              onUpdatePromptVersion={(versionId, input) => void handleUpdateBackendPromptVersion(versionId, input)}
              onDeletePromptVersion={(versionId) => void handleDeleteBackendPromptVersion(versionId)}
              onActivatePromptVersion={(promptId, versionId) => void handleActivateBackendPromptVersion(promptId, versionId)}
            />
          )}
        </section>
      </section>
      {isToolDrawerOpen && (
        <ToolDrawer
          imageConfig={imageConfig}
          videoConfig={videoConfig}
          imageProviders={backendImageProviders}
          videoProviders={backendVideoProviders}
          backendHasApiKey={backendImageHasApiKey}
          onClose={() => setIsToolDrawerOpen(false)}
          onRefresh={() => void refreshBackendStatus()}
          onImageConfigChange={updateImageConfig}
          onVideoConfigChange={updateVideoConfig}
          onCreateVideoProvider={createVideoProvider}
          onDeleteVideoProvider={deleteVideoProvider}
        />
      )}
      {isCreateProjectDialogOpen && (
        <ProjectNameDialog
          value={newProjectName}
          defaultName={createDefaultProjectName(projectStore.projects.length)}
          onChange={setNewProjectName}
          onCancel={() => setIsCreateProjectDialogOpen(false)}
          onConfirm={(createOptions) => void handleCreateProject(createOptions)}
        />
      )}
      {isRootDialogOpen && (
        <ProjectRootDialog
          value={rootPathDraft}
          onChange={setRootPathDraft}
          onCancel={() => setIsRootDialogOpen(false)}
          onConfirm={() => void handleAddProjectRoot()}
        />
      )}
      {isScriptRuleDialogOpen && (
        <ScriptRuleConfigDialog
          episodeSplitRules={episodeSplitRules}
          script={script}
          onEpisodeSplitRulesChange={updateEpisodeSplitRules}
          onClose={() => setIsScriptRuleDialogOpen(false)}
        />
      )}
      {projectPendingDelete && (
        <DeleteProjectDialog
          project={projectPendingDelete}
          onCancel={() => setProjectPendingDelete(null)}
          onConfirm={() => void handleDeleteProject(projectPendingDelete)}
        />
      )}
      {rootPendingRemove && (
        <RemoveRootDialog
          root={rootPendingRemove}
          onCancel={() => setRootPendingRemove(null)}
          onConfirm={() => removeProjectRootAuthorization(rootPendingRemove)}
        />
      )}
      {isLogCollapsed !== "true" && (
        <DevLogPanel
          logs={devLogs}
          onToggle={() => setIsLogCollapsed("true")}
          onClear={() => setDevLogs([createDevLog("pipeline", "info", "日志已清空")])}
        />
      )}
    </main>
  );
}


function useLocalState(key: string, defaultValue: string) {
  const [value, setValue] = useState(() => localStorage.getItem(key) ?? defaultValue);

  useEffect(() => {
    localStorage.setItem(key, value);
  }, [key, value]);

  return [value, setValue] as const;
}

function useLocalNumber(key: string, defaultValue: number) {
  const [value, setValue] = useState(() => Number(localStorage.getItem(key) ?? defaultValue));

  useEffect(() => {
    localStorage.setItem(key, String(value));
  }, [key, value]);

  return [value, setValue] as const;
}

function readFileAsDataUrl(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result || ""));
    reader.onerror = () => reject(reader.error || new Error("文件读取失败"));
    reader.readAsDataURL(file);
  });
}

function workflowArtifactWriteMessage(nodeId: StoryWorkflowNodeId, episodeId: string, sceneId: string, chapterId?: string) {
  if (nodeId === "chapter_summary") return `章节生产上下文已写入 ${chapterId || "当前章节"} 对应的 chapter_summary_xx.json。`;
  if (nodeId === "episode_summary") return `单集概要已写入 artifacts/story_workflow/episode_summary/${episodeId || "EP01"}.json。`;
  if (nodeId === "scene_summary" || nodeId === "storyboard_design" || nodeId === "video_prompt") {
    return `${nodeId} 已写入 artifacts/story_workflow/${nodeId}/${episodeId || "EP01"}_${sceneId || "SC01"}.json。`;
  }
  return `${nodeId} 已写入 artifacts/story_workflow/${nodeId}.json。`;
}

export default App;

const rootElement = document.getElementById("root")!;
const globalRootKey = "__scriptStoryboardRoot";
const root = ((window as unknown as Record<string, Root | undefined>)[globalRootKey] ??= createRoot(rootElement));

root.render(
  <StrictMode>
    <App />
  </StrictMode>,
);
