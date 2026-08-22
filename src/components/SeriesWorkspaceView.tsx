import {
  ArrowLeft,
  BookOpen,
  Check,
  CheckCircle2,
  ChevronRight,
  Clapperboard,
  ClipboardCheck,
  FileText,
  ListChecks,
  LayoutDashboard,
  LoaderCircle,
  PackageSearch,
  Palette,
  Play,
  RefreshCcw,
  BookText,
  MessageSquareText,
  Sparkles,
  TriangleAlert,
  Users,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useState, type ReactNode } from "react";
import {
  createAgentRun,
  cancelAgentRun,
  listAgentRuns,
  loadAgentCapabilities,
  loadAgentRun,
  loadSeriesPipelineState,
  resolveAgentRunConflicts,
  reviewAgentRun,
  saveSeriesProjectArtDirection,
  type AgentRunRecord,
  type AgentRuntimeCapabilities,
  type ContinuityConflict,
  type ContinuityConflictResolution,
  type SeriesAgentStage,
  type SeriesPipelineState,
  type SeriesStageStatus,
} from "../lib/agentRuntimeApi";
import type { StoryboardProject } from "../lib/projectStore";
import type { ScriptAnalysis } from "../lib/storyboard";
import { SeriesAssetCatalogView } from "./SeriesAssetCatalogView";
import { SeriesContinuityWorkspace } from "./SeriesContinuityWorkspace";
import { SeriesCoordinationOverview, SeriesFormalOverview, type CoordinationView } from "./SeriesFormalOverview";
import { SeriesAgentDrawer } from "./SeriesAgentDrawer";

type WorkspaceStage = "overview" | "coordination" | SeriesAgentStage;

const AGENT_STAGES: SeriesAgentStage[] = [
  "series-screenplay",
  "series-direction",
  "series-art",
  "series-assets",
  "series-continuity",
];

const STAGES: Array<{
  id: WorkspaceStage;
  index: number;
  label: string;
  short: string;
  description: string;
  icon: ReactNode;
}> = [
  { id: "overview", index: 0, label: "项目总览", short: "进度与单集入口", description: "全集进度、待办与单集生产准备", icon: <LayoutDashboard size={18} /> },
  { id: "coordination", index: 1, label: "全集统筹", short: "故事与导演", description: "集中审阅剧本分析、导演指导与待处理问题", icon: <BookOpen size={18} /> },
  { id: "series-screenplay", index: 2, label: "全集剧本分析", short: "故事与人物", description: "完整故事、人物小传、分集梗概与剧情篇章", icon: <BookOpen size={18} /> },
  { id: "series-direction", index: 3, label: "导演定调", short: "导演指导", description: "项目导演总指导与篇章导演指导", icon: <Users size={18} /> },
  { id: "series-art", index: 4, label: "美术与资产", short: "项目美术对齐", description: "先确定项目美术方案，再进行全集资产设计", icon: <Palette size={18} /> },
  { id: "series-assets", index: 5, label: "美术与资产", short: "全集资产设计", description: "人物、场景、道具身份、版本与具体设计", icon: <PackageSearch size={18} /> },
  { id: "series-continuity", index: 6, label: "场记顺场表", short: "使用与状态", description: "逐场资产版本、入场状态与持续事件", icon: <ListChecks size={18} /> },
];

const STAGE_PREREQUISITES: Record<SeriesAgentStage, string[]> = {
  "series-screenplay": ["分集剧本原文"],
  "series-direction": ["正式全集剧本分析"],
  "series-art": ["分集剧本原文", "正式全集剧本分析", "项目视觉制式"],
  "series-assets": ["分集剧本原文", "正式全集剧本分析", "已确认项目美术方案", "项目视觉制式"],
  "series-continuity": ["分集剧本原文", "正式全集资产目录"],
};

export function SeriesWorkspaceView({
  project,
  analysis,
  onBackToProjects,
  onOpenGlobalStage,
  onPipelineChange,
  onEnterEpisode,
}: {
  project: StoryboardProject;
  analysis: ScriptAnalysis;
  onBackToProjects: () => void;
  onOpenGlobalStage: (stage: "script" | "planning" | "assets") => void;
  onPipelineChange?: (pipeline: SeriesPipelineState) => void;
  onEnterEpisode: (episodeId: string) => void;
  onOpenDeployment: () => void;
}) {
  const [activeStage, setActiveStage] = useState<WorkspaceStage>("overview");
  const [coordinationView, setCoordinationView] = useState<CoordinationView>("screenplay");
  const [pipeline, setPipeline] = useState<SeriesPipelineState | null>(null);
  const [capabilities, setCapabilities] = useState<AgentRuntimeCapabilities | null>(null);
  const [runs, setRuns] = useState<AgentRunRecord[]>([]);
  const [selectedRun, setSelectedRun] = useState<AgentRunRecord | null>(null);
  const [requirements, setRequirements] = useState<Record<SeriesAgentStage, string>>({
    "series-screenplay": "",
    "series-direction": "",
    "series-art": "",
    "series-assets": "",
    "series-continuity": "",
  });
  const [isWorking, setIsWorking] = useState(false);
  const [error, setError] = useState("");
  const [chatOpen, setChatOpen] = useState(false);
  const [drawerMode, setDrawerMode] = useState<"script" | "agent">("agent");
  const [chatSelection, setChatSelection] = useState({ assetId: "", assetName: "", versionId: "", versionName: "", sceneId: "" });
  const updateChatAsset = useCallback((selection: { assetId: string; assetName: string; versionId: string; versionName: string }) => setChatSelection((current) => ({ ...current, ...selection })), []);
  const updateChatScene = useCallback((sceneId: string) => setChatSelection((current) => ({ ...current, sceneId })), []);

  const coordinationAgentStage: SeriesAgentStage | null = coordinationView === "screenplay" ? "series-screenplay" : coordinationView === "direction" ? "series-direction" : null;
  const currentAgentStage = activeStage === "coordination" ? coordinationAgentStage : isAgentStage(activeStage) ? activeStage : null;
  const stageRuns = useMemo(
    () => currentAgentStage ? runs.filter((run) => run.stage === currentAgentStage) : [],
    [currentAgentStage, runs],
  );
  const latestStageRunId = stageRuns[0]?.runId ?? "";

  useEffect(() => {
    void refreshWorkspace();
  }, [project.projectId]);

  useEffect(() => {
    if (!currentAgentStage) {
      setSelectedRun(null);
      return;
    }
    const latest = stageRuns[0];
    if (latest) void selectRun(latest, false);
    else setSelectedRun(null);
  }, [currentAgentStage, latestStageRunId]);

  useEffect(() => {
    if (!selectedRun || !["queued", "running"].includes(selectedRun.status)) return;
    let disposed = false;
    const timer = window.setInterval(async () => {
      try {
        const detail = await loadAgentRun(project.projectId, selectedRun.stage, selectedRun.runId);
        if (disposed) return;
        setSelectedRun(detail);
        setRuns((current) => current.map((item) => item.runId === detail.runId ? { ...item, ...detail } : item));
        if (!["queued", "running"].includes(detail.status)) await refreshWorkspace();
      } catch (pollError) {
        if (!disposed) setError(errorMessage(pollError, "运行状态读取失败"));
      }
    }, 1800);
    return () => {
      disposed = true;
      window.clearInterval(timer);
    };
  }, [project.projectId, selectedRun?.runId, selectedRun?.stage, selectedRun?.status]);

  async function refreshWorkspace() {
    setIsWorking(true);
    setError("");
    try {
      const [nextCapabilities, nextRuns, nextPipeline] = await Promise.all([
        loadAgentCapabilities(project.projectId),
        listAgentRuns(project.projectId),
        loadSeriesPipelineState(project.projectId),
      ]);
      const seriesRuns = nextRuns.runs.filter((run) => isAgentStage(run.stage));
      setCapabilities(nextCapabilities);
      setRuns(seriesRuns);
      setPipeline(nextPipeline);
      onPipelineChange?.(nextPipeline);
      if (selectedRun) {
        const current = seriesRuns.find((run) => run.runId === selectedRun.runId);
        if (current) setSelectedRun(await loadAgentRun(project.projectId, current.stage, current.runId));
      }
    } catch (loadError) {
      setError(errorMessage(loadError, "全集工作区读取失败"));
    } finally {
      setIsWorking(false);
    }
  }

  async function selectRun(run: AgentRunRecord, showBusy = true) {
    if (showBusy) setIsWorking(true);
    setError("");
    try {
      setSelectedRun(await loadAgentRun(project.projectId, run.stage, run.runId));
    } catch (loadError) {
      setError(errorMessage(loadError, "运行详情读取失败"));
    } finally {
      if (showBusy) setIsWorking(false);
    }
  }

  async function startRun(stage: SeriesAgentStage) {
    setIsWorking(true);
    setError("");
    try {
      const created = await createAgentRun(project.projectId, {
        stage,
        episodeId: "",
        instruction: requirements[stage],
        baseRunId: pipeline?.stages[stage].formal ? "" : selectedRun?.stage === stage && selectedRun.status === "completed" && selectedRun.reviewStatus === "unreviewed" ? selectedRun.runId : "",
      });
      setRuns((current) => [created, ...current]);
      setSelectedRun(created);
      await refreshWorkspace();
    } catch (runError) {
      setError(errorMessage(runError, "Agent 启动失败"));
    } finally {
      setIsWorking(false);
    }
  }

  async function resolveConflicts(run: AgentRunRecord, resolutions: ContinuityConflictResolution[]) {
    setIsWorking(true);
    setError("");
    try {
      const resolved = await resolveAgentRunConflicts(project.projectId, run.stage, run.runId, resolutions);
      setRuns((current) => current.map((item) => item.runId === resolved.runId ? { ...item, ...resolved } : item));
      setSelectedRun(resolved);
      await refreshWorkspace();
    } catch (resolveError) {
      setError(errorMessage(resolveError, "冲突处理失败"));
    } finally {
      setIsWorking(false);
    }
  }

  async function cancelRun(run: AgentRunRecord) {
    setIsWorking(true);
    setError("");
    try {
      const cancelled = await cancelAgentRun(project.projectId, run.stage, run.runId);
      setRuns((current) => current.map((item) => item.runId === cancelled.runId ? { ...item, ...cancelled } : item));
      setSelectedRun(cancelled);
      await refreshWorkspace();
    } catch (cancelError) {
      setError(errorMessage(cancelError, "取消运行失败"));
    } finally {
      setIsWorking(false);
    }
  }

  async function acceptArtRun(run: AgentRunRecord) {
    setIsWorking(true);
    setError("");
    try {
      const confirmed = await reviewAgentRun(project.projectId, "series-art", run.runId, true);
      setRuns((current) => current.map((item) => item.runId === confirmed.runId ? { ...item, ...confirmed } : item));
      setSelectedRun(confirmed);
      await refreshWorkspace();
      setActiveStage("series-assets");
    } catch (reviewError) {
      setError(errorMessage(reviewError, "美术方案确认失败"));
    } finally {
      setIsWorking(false);
    }
  }

  async function saveArtRun(run: AgentRunRecord, artDirectionBrief: string) {
    setIsWorking(true);
    setError("");
    try {
      await saveSeriesProjectArtDirection(project.projectId, {
        schema_version: "series-project-art-direction/v3",
        art_direction_brief: artDirectionBrief,
      }, run.runId);
      await refreshWorkspace();
      setActiveStage("series-assets");
    } catch (saveError) {
      setError(errorMessage(saveError, "美术方案保存失败"));
    } finally {
      setIsWorking(false);
    }
  }

  function selectWorkspaceStage(stage: WorkspaceStage) {
    if (["series-screenplay", "series-direction"].includes(stage)) {
      setCoordinationView(stage === "series-screenplay" ? "screenplay" : "direction");
      setActiveStage("coordination");
      return;
    }
    setActiveStage(stage);
  }

  function openDrawer(mode: "script" | "agent") {
    setDrawerMode(mode);
    setChatOpen(true);
  }

  return (
    <section className="series-workspace series-production-page">
      <header className="series-production-header">
        <button className={`series-back-button ${activeStage === "overview" ? "icon-only" : ""}`} title={activeStage === "overview" ? "返回项目中心" : "返回项目总览"} aria-label={activeStage === "overview" ? "返回项目中心" : "返回项目总览"} onClick={activeStage === "overview" ? onBackToProjects : () => selectWorkspaceStage("overview")}><ArrowLeft size={17} />{activeStage !== "overview" && <span>总览</span>}</button>
        <div className="series-project-title">
          <h2>{project.name}</h2>
          <p>{STAGES.find((row) => row.id === activeStage)?.label} · {pipeline?.source.episodeCount ?? analysis.episodes.length} 集 · {(pipeline?.source.characterCount ?? project.stats?.totalCharacters ?? 0).toLocaleString()} 字</p>
        </div>
        {activeStage === "coordination" ? <CoordinationTabs view={coordinationView} pipeline={pipeline} onChange={setCoordinationView} compact /> : <div className="series-runtime-status">
          <span className={capabilities?.runnable ? "online" : "offline"} />
          <div><strong>{capabilities?.runnable ? "全集 Agent 已就绪" : "全集 Agent 未就绪"}</strong><small>{capabilities?.version || capabilities?.blockedReason || "正在检查本机运行环境"}</small></div>
          <button title="刷新工作区" onClick={() => void refreshWorkspace()} disabled={isWorking}><RefreshCcw size={16} /></button>
        </div>}
        <div className="series-header-tools"><button className={chatOpen && drawerMode === "script" ? "active" : ""} title="查阅正式剧本" onClick={() => chatOpen && drawerMode === "script" ? setChatOpen(false) : openDrawer("script")}><BookText size={17} /><span>剧本</span></button><button className={chatOpen && drawerMode === "agent" ? "active" : ""} title="打开全集 Agent" onClick={() => chatOpen && drawerMode === "agent" ? setChatOpen(false) : openDrawer("agent")}><MessageSquareText size={17} /><span>Agent</span></button></div>
      </header>

      <div className={`series-production-body ${chatOpen ? "chat-open" : ""}`}>
      <div className="series-production-layout">
        <main className="series-stage-workarea">
          {error && <div className="series-workspace-error"><TriangleAlert size={17} />{error}</div>}
          {activeStage === "overview" && (
            <OverviewStage
              pipeline={pipeline}
              analysis={analysis}
              runs={runs}
              hasVisualStandard={Boolean(project.options.visualStandard)}
              onSelectStage={selectWorkspaceStage}
              onEnterEpisode={onEnterEpisode}
              onManageScript={() => onOpenGlobalStage("script")}
            />
          )}
          {activeStage === "coordination" && (
            <div className="series-coordination-page">
              {coordinationView === "issues"
                ? <section className="series-coordination-issues-page"><SeriesCoordinationOverview projectId={project.projectId} view="issues" refreshToken={coordinationRefreshToken(pipeline)} /></section>
                : currentAgentStage && <AgentStage
                    stage={currentAgentStage}
                    projectId={project.projectId}
                    pipeline={pipeline}
                    capabilities={capabilities}
                    runs={stageRuns}
                    selectedRun={selectedRun?.stage === currentAgentStage ? selectedRun : null}
                    hasVisualStandard={Boolean(project.options.visualStandard)}
                    requirement={requirements[currentAgentStage]}
                    isWorking={isWorking}
                    compactHeading
                    onRequirementChange={(value) => setRequirements((current) => ({ ...current, [currentAgentStage]: value }))}
                    onStart={() => void startRun(currentAgentStage)}
                    onSelect={(run) => void selectRun(run)}
                    onResolveConflicts={(run, resolutions) => void resolveConflicts(run, resolutions)}
                    onCancel={(run) => void cancelRun(run)}
                    onConfirmArt={(run) => void acceptArtRun(run)}
                    onSaveArt={(run, brief) => void saveArtRun(run, brief)}
                    onAssetSelection={updateChatAsset}
                    onSceneSelection={updateChatScene}
                    onOpenDiscussion={() => { setCoordinationView("direction"); openDrawer("agent"); }}
                    onNavigateStage={selectWorkspaceStage}
                  />}
            </div>
          )}
          {currentAgentStage && activeStage !== "coordination" && (
            <AgentStage
              stage={currentAgentStage}
              projectId={project.projectId}
              pipeline={pipeline}
              capabilities={capabilities}
              runs={stageRuns}
              selectedRun={selectedRun?.stage === currentAgentStage ? selectedRun : null}
              hasVisualStandard={Boolean(project.options.visualStandard)}
              requirement={requirements[currentAgentStage]}
              isWorking={isWorking}
              compactHeading
              onRequirementChange={(value) => setRequirements((current) => ({ ...current, [currentAgentStage]: value }))}
              onStart={() => void startRun(currentAgentStage)}
              onSelect={(run) => void selectRun(run)}
              onResolveConflicts={(run, resolutions) => void resolveConflicts(run, resolutions)}
              onCancel={(run) => void cancelRun(run)}
              onConfirmArt={(run) => void acceptArtRun(run)}
              onSaveArt={(run, brief) => void saveArtRun(run, brief)}
              onAssetSelection={updateChatAsset}
              onSceneSelection={updateChatScene}
              onOpenDiscussion={() => { openDrawer("agent"); }}
              onNavigateStage={selectWorkspaceStage}
            />
          )}
        </main>
      </div>
      <SeriesAgentDrawer projectId={project.projectId} open={chatOpen} mode={drawerMode} episodes={analysis.episodes} onModeChange={setDrawerMode} onClose={() => setChatOpen(false)} onChanged={() => void refreshWorkspace()} context={{ projectName: project.name, stage: currentAgentStage ?? activeStage, stageLabel: STAGES.find((row) => row.id === activeStage)?.label ?? "全集工作区", ...chatSelection }} />
      </div>
    </section>
  );
}

function AgentStage({ stage, projectId, pipeline, capabilities, runs, selectedRun, hasVisualStandard, requirement, isWorking, compactHeading = false, onRequirementChange, onStart, onSelect, onResolveConflicts, onCancel, onConfirmArt, onSaveArt, onAssetSelection, onSceneSelection, onOpenDiscussion, onNavigateStage }: {
  stage: SeriesAgentStage;
  projectId: string;
  pipeline: SeriesPipelineState | null;
  capabilities: AgentRuntimeCapabilities | null;
  runs: AgentRunRecord[];
  selectedRun: AgentRunRecord | null;
  hasVisualStandard: boolean;
  requirement: string;
  isWorking: boolean;
  compactHeading?: boolean;
  onRequirementChange: (value: string) => void;
  onStart: () => void;
  onSelect: (run: AgentRunRecord) => void;
  onResolveConflicts: (run: AgentRunRecord, resolutions: ContinuityConflictResolution[]) => void;
  onCancel: (run: AgentRunRecord) => void;
  onConfirmArt: (run: AgentRunRecord) => void;
  onSaveArt: (run: AgentRunRecord, artDirectionBrief: string) => void;
  onAssetSelection: (selection: { assetId: string; assetName: string; versionId: string; versionName: string }) => void;
  onSceneSelection: (sceneId: string) => void;
  onOpenDiscussion?: () => void;
  onNavigateStage: (stage: WorkspaceStage) => void;
}) {
  const [resultView, setResultView] = useState<"workbench" | "review">("review");
  const [showFullCandidate, setShowFullCandidate] = useState(false);
  const [showRunHistory, setShowRunHistory] = useState(false);
  const [showRunControls, setShowRunControls] = useState(true);
  const descriptor = STAGES.find((item) => item.id === stage)!;
  const stageState = pipeline?.stages[stage];
  const hasFormalWorkbench = Boolean(stageState?.formal);
  const candidateRevision = !stageState?.formal && selectedRun?.status === "completed" && selectedRun.reviewStatus === "unreviewed" && selectedRun.validation?.status === "passed";
  const revisionMode = Boolean(stageState?.formal || candidateRevision);
  const visualStandardReady = stage !== "series-art" || hasVisualStandard;
  const canStart = capabilities?.runnable && visualStandardReady && ["ready", "confirmed", "stale", "failed", "awaiting_review"].includes(stageState?.status ?? "not_ready") && !runs.some((run) => ["queued", "running"].includes(run.status)) && (!revisionMode || Boolean(requirement.trim()));
  useEffect(() => {
    setResultView(hasFormalWorkbench ? "workbench" : "review");
    setShowRunControls(!stageState?.formal);
    setShowFullCandidate(false);
    setShowRunHistory(false);
  }, [stage, hasFormalWorkbench]);
  const formalWorkbenchActions = stageState?.formal && !showRunControls ? <>
    <button onClick={() => { setResultView("review"); setShowRunHistory(true); }}>运行记录 {runs.length}</button>
    <button onClick={() => setShowRunControls(true)}><RefreshCcw size={13} />修订</button>
  </> : undefined;
  return (
    <div className={`series-stage-page ${compactHeading ? "compact-heading" : ""}`}>
      {!compactHeading && <StageHeading index={descriptor.index} title={descriptor.label} description={descriptor.description} status={stageState?.status ?? "not_ready"} />}
      {(stage === "series-art" || stage === "series-assets") && <ArtAssetProgress pipeline={pipeline} activeStage={stage} hasVisualStandard={hasVisualStandard} onSelect={onNavigateStage} />}
      {stage === "series-art" && stageState?.updateSuggested && <section className="series-workspace-error"><TriangleAlert size={17} />项目视觉制式或正式剧本分析已变化，现有美术方案仍可使用，建议按当前输入修订。</section>}
      {stageState?.formal && !showRunControls ? compactHeading ? null : <section className="series-formal-toolbar"><div><CheckCircle2 size={16} /><span><strong>正在使用正式产物</strong><small>{stageState.artifactPath}</small></span></div><button onClick={() => setShowRunControls(true)}><RefreshCcw size={14} />修订正式结果</button></section> : <section className="series-stage-inputs">
        <div className="series-stage-input-head"><strong>本次输入</strong><span>运行时锁定快照</span></div>
        <div className="series-stage-input-grid">
          {STAGE_PREREQUISITES[stage].map((item) => <span key={item}><Check size={15} />{item}</span>)}
        </div>
        <div className="series-stage-requirement">
          <label>
            <span>{revisionMode ? "修订要求" : "本次要求"} <small>{revisionMode ? "必须明确填写" : "可留空"}</small></span>
            <textarea value={requirement} onChange={(event) => onRequirementChange(event.target.value)} placeholder={revisionMode ? "明确写出需要修正的结论、范围和预期结果；没有提到的既有结论保持不变。" : stageRequirementPlaceholder(stage)} />
          </label>
        </div>
        <div className="series-stage-run-row">
          <button className="primary-button" disabled={!canStart || isWorking} onClick={onStart}>{isWorking ? <LoaderCircle className="spin" size={17} /> : <Play size={17} />}{stageState?.formal ? "生成正式结果修订候选" : candidateRevision ? "修订当前候选" : stage === "series-art" ? "生成项目美术总指导" : `启动 ${descriptor.label}`}</button>
          {stageState?.formal && <button onClick={() => setShowRunControls(false)}>收起修订区</button>}
          <span>{stage === "series-art" && !hasVisualStandard ? "先在项目中心选择项目视觉制式" : revisionMode && !requirement.trim() ? "先写明需要修改什么；未提及且无硬事实冲突的内容会保持不变" : stage === "series-art" && stageState?.formal ? "生成修订候选后，由你确认或编辑保存" : startHint(stageState?.status ?? "not_ready", capabilities)}</span>
        </div>
      </section>}

      <div className={`series-run-workspace ${resultView === "workbench" || !showRunHistory ? "formal-workbench-mode" : ""}`}>
        {resultView === "review" && showRunHistory && <aside className="series-run-history">
          <header><strong>运行记录</strong><span>{runs.length}</span></header>
          {runs.map((run) => (
            <button key={run.runId} className={selectedRun?.runId === run.runId ? "active" : ""} onClick={() => onSelect(run)}>
              <span className={`run-dot ${run.status}`} />
              <div><strong>{runStatusLabel(run.status)}</strong><small>{runModeLabel(run)} · {formatTime(run.createdAt)}</small></div>
              {run.reviewStatus === "confirmed" && <CheckCircle2 size={15} />}
            </button>
          ))}
          {!runs.length && <p>尚无运行记录</p>}
        </aside>}
        <section className="series-run-review">
          {selectedRun ? (
            <>
              {!(compactHeading && resultView === "workbench") && <header className="series-review-header">
                <div><strong>{resultView === "workbench" ? stageWorkspaceLabel(stage) : hasBlockingConflicts(selectedRun) ? "需要决定" : "运行详情"}</strong><span>{resultView === "workbench" ? "正式业务结果" : reviewStatusText(selectedRun)}</span></div>
                <div className="series-review-header-actions">{compactHeading && stageState?.formal && !showRunControls && <button onClick={() => setShowRunControls(true)}><RefreshCcw size={14} />修订</button>}<button className={showRunHistory ? "active" : ""} onClick={() => setShowRunHistory((value) => !value)}>运行记录 {runs.length}</button>{hasFormalWorkbench && <div className="series-review-switch"><button className={resultView === "workbench" ? "active" : ""} onClick={() => setResultView("workbench")}>{stageWorkspaceLabel(stage)}</button><button className={resultView === "review" ? "active" : ""} onClick={() => setResultView("review")}>运行详情</button></div>}</div>
              </header>}
              {selectedRun.status === "queued" || selectedRun.status === "running" ? <RunProgress run={selectedRun} isWorking={isWorking} onCancel={() => onCancel(selectedRun)} /> : null}
              {selectedRun.error && <div className="series-review-error">{selectedRun.error}</div>}
              {selectedRun.validation?.status === "failed" && <div className="series-review-error">{selectedRun.validation.errors.join("；")}</div>}
              <div className="series-review-scroll">
                {stage === "series-continuity" && resultView === "review" && <ContinuityConflictPanel run={selectedRun} isWorking={isWorking} onResolve={(resolutions) => onResolveConflicts(selectedRun, resolutions)} />}
                {stage === "series-assets" && stageState?.formal && resultView === "workbench"
                  ? <SeriesAssetCatalogView projectId={projectId} refreshToken={`${stageState?.confirmedAt ?? ""}:${selectedRun.runId}:${selectedRun.reviewStatus}`} onSelectionChange={onAssetSelection} toolbarActions={formalWorkbenchActions} />
                  : stage === "series-continuity" && stageState?.formal && resultView === "workbench"
                    ? <SeriesContinuityWorkspace projectId={projectId} refreshToken={`${stageState?.confirmedAt ?? ""}:${selectedRun.runId}:${selectedRun.reviewStatus}`} onSceneChange={onSceneSelection} toolbarActions={formalWorkbenchActions} />
                    : ["series-screenplay", "series-direction", "series-art"].includes(stage) && stageState?.formal && resultView === "workbench"
                      ? <SeriesFormalOverview projectId={projectId} stage={stage as Extract<SeriesAgentStage, "series-screenplay" | "series-direction" | "series-art">} refreshToken={`${stageState?.confirmedAt ?? ""}:${selectedRun.runId}:${selectedRun.reviewStatus}`} onOpenDiscussion={stage === "series-direction" || stage === "series-art" ? onOpenDiscussion : undefined} actions={compactHeading ? <><button onClick={() => { setResultView("review"); setShowRunHistory(true); }}>运行记录 {runs.length}</button><button onClick={() => setShowRunControls(true)}><RefreshCcw size={13} />修订</button></> : undefined} />
                  : resultView === "review" && stage === "series-art" && selectedRun.status === "completed" && selectedRun.reviewStatus !== "confirmed" && selectedRun.validation?.status === "passed"
                    ? <ArtDirectionCandidateReview run={selectedRun} isWorking={isWorking} onAccept={() => onConfirmArt(selectedRun)} onSave={(brief) => onSaveArt(selectedRun, brief)} />
                  : resultView === "review" ? <CandidateReviewSections run={selectedRun} expanded={showFullCandidate} onToggle={() => setShowFullCandidate((value) => !value)} /> : null}
              </div>
            </>
          ) : (
            <div className="series-review-empty"><Sparkles size={26} /><strong>尚无运行结果</strong><span>{stage === "series-art" ? "生成完成后，在这里对齐并确认项目美术总指导。" : "启动本阶段后，完成结果会自动进入正式工作台。"}</span></div>
          )}
        </section>
      </div>
    </div>
  );
}

function ContinuityConflictPanel({ run, isWorking, onResolve }: {
  run: AgentRunRecord;
  isWorking: boolean;
  onResolve: (resolutions: ContinuityConflictResolution[]) => void;
}) {
  const allConflicts = ((run.candidateOutput?.conflicts ?? []) as unknown[]).filter(
    (row): row is ContinuityConflict => typeof row === "object" && row !== null && "conflict_id" in row,
  );
  const saved = run.conflictResolutions ?? [];
  const savedById = new Map(saved.map((row) => [row.conflictId, row]));
  const conflicts = allConflicts.filter((row) => row.blocking || savedById.has(row.conflict_id));
  const managed = conflicts;
  const [drafts, setDrafts] = useState<Record<string, ContinuityConflictResolution>>({});

  useEffect(() => {
    setDrafts(Object.fromEntries(conflicts.map((conflict) => {
      const existing = savedById.get(conflict.conflict_id);
      return [conflict.conflict_id, existing ?? {
        conflictId: conflict.conflict_id,
        decision: "",
        selectedTargetRef: "",
        effectiveSceneId: "",
        resultingState: "",
        applyAt: "scene_start",
      }];
    })));
  }, [run.runId, saved.length]);

  if (!conflicts.length) return null;
  const options = new Map((run.conflictResolutionOptions ?? []).map((row) => [row.conflictId, row]));
  const update = (conflictId: string, patch: Partial<ContinuityConflictResolution>) => {
    setDrafts((current) => ({ ...current, [conflictId]: { ...current[conflictId], conflictId, ...patch } }));
  };
  const unresolved = managed.filter((conflict) => !drafts[conflict.conflict_id]?.decision.trim());
  const missingSelections = managed.filter((conflict) => requiresTargetSelection(conflict) && !drafts[conflict.conflict_id]?.selectedTargetRef);
  const missingStateData = managed.filter((conflict) => conflict.conflict_type === "continuity_break" && (
    !drafts[conflict.conflict_id]?.effectiveSceneId
    || !drafts[conflict.conflict_id]?.resultingState?.trim()
    || !drafts[conflict.conflict_id]?.applyAt
  ));
  const ready = managed.length > 0 && !unresolved.length && !missingSelections.length && !missingStateData.length;

  return (
    <section className={`continuity-conflict-panel ${managed.some((row) => row.blocking) ? "blocking" : "resolved"}`}>
      <header>
        <div><TriangleAlert size={18} /><span><strong>{managed.some((row) => row.blocking) ? `${managed.filter((row) => row.blocking).length} 个问题需要决定` : `${saved.length} 项决定已应用`}</strong><small>{managed.some((row) => row.blocking) ? "提交后只校验当前结果，不会重跑 Agent" : "正式顺场表已自动更新"}</small></span></div>
      </header>
      {conflicts.map((conflict) => {
        const draft = drafts[conflict.conflict_id] ?? { conflictId: conflict.conflict_id, decision: "", selectedTargetRef: "", effectiveSceneId: "", resultingState: "", applyAt: "scene_start" as const };
        const option = options.get(conflict.conflict_id);
        const isManaged = managed.some((row) => row.conflict_id === conflict.conflict_id);
        return (
          <article className={isManaged ? "blocking" : "notice"} key={conflict.conflict_id}>
            <div className="conflict-title"><span>{conflict.blocking ? "必须处理" : isManaged ? "已裁决" : "提示"}</span><strong>{conflict.review_question}</strong><small>{conflict.scene_ids.join(" · ")}</small></div>
            <p>{conflict.finding}</p>
            {isManaged && (
              <div className="conflict-resolution-fields">
                {requiresTargetSelection(conflict) && (
                  <label><span>绑定到正式资产</span><select value={draft.selectedTargetRef} onChange={(event) => update(conflict.conflict_id, { selectedTargetRef: event.target.value })}><option value="">请选择</option>{option?.targets.map((target) => <option value={target.ref} key={target.ref}>{target.label}（{target.ref}）</option>)}</select></label>
                )}
                {conflict.conflict_type === "continuity_break" && (
                  <>
                    <label><span>状态生效场次</span><select value={draft.effectiveSceneId} onChange={(event) => update(conflict.conflict_id, { effectiveSceneId: event.target.value })}><option value="">请选择</option>{option?.scenes.map((sceneId) => <option value={sceneId} key={sceneId}>{sceneId}</option>)}</select></label>
                    <label><span>生效时点</span><select value={draft.applyAt ?? "scene_start"} onChange={(event) => update(conflict.conflict_id, { applyAt: event.target.value as "scene_start" | "scene_end" })}><option value="scene_start">本场入场起</option><option value="scene_end">本场事件后</option></select></label>
                    <label className="wide"><span>生效后的制作状态</span><input value={draft.resultingState ?? ""} onChange={(event) => update(conflict.conflict_id, { resultingState: event.target.value })} placeholder="例如：无可见伤痕" /></label>
                  </>
                )}
                <label className="wide"><span>决定说明 <small>仅用于本次变更记录</small></span><textarea value={draft.decision} onChange={(event) => update(conflict.conflict_id, { decision: event.target.value })} placeholder="说明为什么这样处理" /></label>
                <button type="button" className="secondary-button" onClick={() => update(conflict.conflict_id, { decision: conflict.recommendation })}>采用 Agent 建议并编辑</button>
              </div>
            )}
            {!isManaged && <div className="conflict-agent-action"><CheckCircle2 size={15} />候选已按动作正文处理，不阻断正式落盘</div>}
          </article>
        );
      })}
      {managed.length > 0 && run.reviewStatus !== "confirmed" && <footer><span>{unresolved.length || missingSelections.length || missingStateData.length ? "请补全会写入顺场表的处理结果" : "全部问题已有明确决定"}</span><button className="primary-button" disabled={!ready || isWorking} onClick={() => onResolve(managed.map((conflict) => drafts[conflict.conflict_id]))}>{isWorking ? <LoaderCircle className="spin" size={16} /> : <Check size={16} />}{isWorking ? "正在应用并复核" : "应用决定"}</button></footer>}
    </section>
  );
}

function requiresTargetSelection(conflict: ContinuityConflict) {
  return ["missing_asset", "missing_version", "ambiguous_identity", "ambiguous_version"].includes(conflict.conflict_type);
}

function CoordinationTabs({ view, pipeline, onChange, compact = false }: { view: CoordinationView; pipeline: SeriesPipelineState | null; onChange: (view: CoordinationView) => void; compact?: boolean }) {
  const tabs: Array<{ id: CoordinationView; label: string; stage?: SeriesAgentStage; icon: ReactNode }> = [
    { id: "screenplay", label: "剧本分析", stage: "series-screenplay", icon: <BookOpen size={15} /> },
    { id: "direction", label: "导演定调", stage: "series-direction", icon: <Clapperboard size={15} /> },
    { id: "issues", label: "待处理", icon: <TriangleAlert size={15} /> },
  ];
  return <div className={`series-coordination-tabs ${compact ? "compact" : ""}`}>{!compact && <div><strong>全集统筹</strong><span>故事理解与导演指导</span></div>}<nav>{tabs.map((tab) => { const status = tab.stage ? pipeline?.stages[tab.stage].status ?? "not_ready" : "ready"; return <button key={tab.id} className={view === tab.id ? "active" : ""} onClick={() => onChange(tab.id)}>{tab.icon}<span>{tab.label}</span>{!compact && <em className={status}>{tab.id === "issues" ? "集中查看" : statusLabel(status)}</em>}</button>; })}</nav></div>;
}

function OverviewStage({ pipeline, analysis, runs, hasVisualStandard, onSelectStage, onEnterEpisode, onManageScript }: {
  pipeline: SeriesPipelineState | null;
  analysis: ScriptAnalysis;
  runs: AgentRunRecord[];
  hasVisualStandard: boolean;
  onSelectStage: (stage: WorkspaceStage) => void;
  onEnterEpisode: (episodeId: string) => void;
  onManageScript: () => void;
}) {
  const source = pipeline?.source;
  const episodeIds = source?.episodeIds ?? [];
  const hasScript = Boolean(source?.episodeCount);
  const attentionStages = AGENT_STAGES.filter((stage) => ["awaiting_review", "failed", "stale"].includes(pipeline?.stages[stage].status ?? ""));
  const runningCount = runs.filter((run) => ["queued", "running"].includes(run.status)).length;
  const latestRun = [...runs].sort((left, right) => Date.parse(right.createdAt) - Date.parse(left.createdAt))[0];
  const latestRunStage = latestRun && STAGES.find((stage) => stage.id === latestRun.stage);
  const nextStage = nextProductionStage(pipeline);
  const nextDescriptor = STAGES.find((stage) => stage.id === nextStage)!;
  const readyForEpisodes = Boolean(pipeline?.complete);

  return (
    <div className="series-overview-page">
      <header className="series-overview-heading">
        <div><span>全集生产总览</span><h3>{pipeline?.complete ? "全集产物已准备，可以进入单集生产" : hasScript ? `当前应处理：${nextDescriptor.label}` : "当前应处理：导入剧本"}</h3><p>{attentionStages.length ? `${attentionStages.length} 个阶段需要决定或处理异常` : runningCount ? `${runningCount} 项任务正在后台运行` : `${confirmedBusinessCount(pipeline, hasVisualStandard)} / 4 个业务阶段已完成`}{latestRun && latestRunStage ? ` · 最近：${latestRunStage.label} ${runStatusLabel(latestRun.status)}，${formatTime(latestRun.finishedAt || latestRun.startedAt || latestRun.createdAt)}` : ""}</p></div>
        <button className="primary-button" onClick={hasScript ? () => onSelectStage(nextStage) : onManageScript}>{pipeline?.complete ? "查看场记顺场表" : hasScript ? `进入${nextDescriptor.label}` : "导入剧本"}<ChevronRight size={16} /></button>
      </header>

      <section className="series-overview-metrics" aria-label="全集范围统计">
        <button className="series-overview-script-input" onClick={onManageScript}><span><FileText size={15} />剧本输入</span><strong>{hasScript ? `${episodeIds[0]} - ${episodeIds[episodeIds.length - 1]}` : pipeline ? "尚未导入" : "正在读取"}</strong><small>{hasScript ? "管理或继续导入" : "导入分集剧本"}<ChevronRight size={14} /></small></button>
        <div><span>分集</span><strong>{source?.episodeCount ?? episodeIds.length}</strong></div>
        <div><span>章节</span><strong>{source?.chapterCount ?? 0}</strong></div>
        <div><span>正式资产</span><strong>{source?.assetCount ?? 0}</strong></div>
        <div><span>场次</span><strong>{source?.sceneCount ?? 0}</strong></div>
      </section>

      <div className="series-overview-workspace">
        <section className="series-overview-production">
          <header><div><ListChecks size={17} /><span><strong>全集生产区域</strong><small>进入工作台处理正式结论和生产资产</small></span></div><em className={pipeline?.complete ? "complete" : "pending"}>{pipeline?.complete ? "全集已完成" : `${confirmedBusinessCount(pipeline, hasVisualStandard)} / 4 已完成`}</em></header>
          <div className="series-overview-stage-list">
            <button onClick={() => onSelectStage("coordination")}><span className={`series-stage-index ${coordinationStatus(pipeline)}`}>{stageStatusIcon(coordinationStatus(pipeline), <BookOpen size={18} />)}</span><div><strong>全集统筹</strong><small>剧本分析、导演指导与统一待处理</small><code>{coordinationConfirmedCount(pipeline)} / 2 项正式结论已完成</code></div><em className={`series-status-chip ${coordinationStatus(pipeline)}`}>{statusLabel(coordinationStatus(pipeline))}</em><ChevronRight size={15} /></button>
            <button onClick={() => onSelectStage(artAssetsEntryStage(pipeline))}><span className={`series-stage-index ${artAssetsStatus(pipeline, hasVisualStandard)}`}>{stageStatusIcon(artAssetsStatus(pipeline, hasVisualStandard), <Palette size={18} />)}</span><div><strong>美术与资产</strong><small>{pipeline?.stages["series-art"].updateSuggested ? "项目输入已变化，建议更新美术总指导" : pipeline?.stages["series-assets"].formal ? artifactSummary("series-assets", source) : pipeline?.stages["series-art"].formal ? "项目美术已确认，下一步进行全集资产设计" : !hasVisualStandard ? "先在项目设置选择视觉制式" : stageActionSummary(pipeline?.stages["series-art"].status ?? "not_ready")}</small><code>{artAssetConfirmedCount(pipeline)} / 2 步已完成</code></div><em className={`series-status-chip ${artAssetsStatus(pipeline, hasVisualStandard)}`}>{statusLabel(artAssetsStatus(pipeline, hasVisualStandard))}</em><ChevronRight size={15} /></button>
            <details className="series-overview-advanced"><summary>高级数据与核验</summary><button onClick={() => onSelectStage("series-continuity")}><span className={`series-stage-index ${pipeline?.stages["series-continuity"].status ?? "not_ready"}`}>{stageStatusIcon(pipeline?.stages["series-continuity"].status ?? "not_ready", <ListChecks size={18} />)}</span><div><strong>场记顺场表</strong><small>供 AI 和程序消费；普通用户只需处理被推送的异常</small></div><em className={`series-status-chip ${pipeline?.stages["series-continuity"].status ?? "not_ready"}`}>{statusLabel(pipeline?.stages["series-continuity"].status ?? "not_ready")}</em><ChevronRight size={15} /></button></details>
          </div>
        </section>

        <section className="series-overview-episodes">
          <header><div><Play size={17} /><span><strong>单集生产</strong><small>{readyForEpisodes ? "全集结论将编译为本集输入" : `完成${nextDescriptor.label}后继续准备`}</small></span></div><em className={readyForEpisodes ? "ready" : "waiting"}>{readyForEpisodes ? "可进入" : "准备中"}</em></header>
          <div className="series-overview-episode-list">
            {episodeIds.map((episodeId) => (
              <button key={episodeId} disabled={!readyForEpisodes} onClick={() => onEnterEpisode(episodeId)}>
                <span><strong>{episodeId}</strong><small>{readyForEpisodes ? "进入单集工作台" : "等待全集产物生成"}</small></span>
                <ChevronRight size={16} />
              </button>
            ))}
            {!episodeIds.length && <p>{pipeline ? "导入分集剧本后，这里会出现单集生产入口。" : "正在读取分集信息…"}</p>}
          </div>
        </section>
      </div>
    </div>
  );
}

function StageHeading({ index, title, description, status }: { index: number; title: string; description: string; status: SeriesStageStatus }) {
  return <header className="series-stage-heading"><span>{String(index).padStart(2, "0")}</span><div><h3>{title}</h3><p>{description}</p></div><em className={`series-status-chip ${status}`}>{statusLabel(status)}</em></header>;
}

function RunProgress({ run, isWorking, onCancel }: { run: AgentRunRecord; isWorking: boolean; onCancel: () => void }) {
  const events = (run.events ?? []).slice(-7).reverse();
  const lastActivity = events[0]?.time || run.startedAt;
  const progress = run.progress;
  const percent = progress?.episodeCount ? Math.round((progress.episodesRead / progress.episodeCount) * 100) : 0;
  return <div className="series-run-progress"><LoaderCircle className="spin" size={20} /><div><strong>{progress?.label || "Agent 正在处理锁定的全集快照"}</strong>{progress?.episodeCount ? <div className="series-progress-meter"><span style={{ width: `${Math.max(3, percent)}%` }} /></div> : null}<small>{progress?.episodeCount ? `已读取 ${progress.episodesRead} / ${progress.episodeCount} 集` : "正在准备输入"}{lastActivity ? ` · 最后活动 ${formatTime(lastActivity)}` : ""}</small>{progress?.currentAction && <span>{progress.currentAction}</span>}{events.length ? events.filter((event) => event.kind !== "progress").slice(0, 3).map((event, index) => <span key={`${event.time}-${index}`}>{progressEventText(event.message)}</span>) : null}{progress?.canCancel && <button disabled={isWorking} onClick={onCancel}>取消本次运行</button>}</div></div>;
}

function CandidateReviewSections({ run, expanded, onToggle }: { run: AgentRunRecord; expanded: boolean; onToggle: () => void }) {
  const conflicts = Array.isArray(run.candidateOutput?.conflicts)
    ? run.candidateOutput.conflicts.filter((item) => typeof item !== "string" && item.blocking === true)
    : [];
  const priorConflicts = Array.isArray(run.candidateOutput?.conflicts_with_prior) ? run.candidateOutput.conflicts_with_prior : [];
  const decisions = [...conflicts, ...priorConflicts];
  const hasAttention = decisions.length > 0 || run.validation?.status === "failed";
  return <div className="candidate-review-sections">
    <section className={`candidate-attention-summary ${hasAttention ? "has-items" : "clear"}`}>
      <header><div>{hasAttention ? <TriangleAlert size={17} /> : <CheckCircle2 size={17} />}<span><strong>{hasAttention ? "需要决定" : run.reviewStatus === "confirmed" ? "已自动完成" : "运行已结束"}</strong><small>{hasAttention ? `${decisions.length} 项会影响正式结果的问题` : reviewStatusText(run)}</small></span></div></header>
      {decisions.length > 0 && <div>{decisions.slice(0, 4).map((item, index) => <p key={`conflict-${index}`}>{typeof item === "string" ? item : String((item as Record<string, unknown>).finding || (item as Record<string, unknown>).description || (item as Record<string, unknown>).scope || `问题 ${index + 1}`)}</p>)}</div>}
    </section>
    <section className={`candidate-full-data ${expanded ? "expanded" : ""}`}>
      <button onClick={onToggle}><span><strong>高级运行数据</strong><small>仅用于排障，不需要普通用户审核</small></span><ChevronRight size={16} /></button>
      {expanded && <pre>{JSON.stringify(run.candidateOutput ?? run.rawOutput ?? {}, null, 2)}</pre>}
    </section>
  </div>;
}

function ArtDirectionCandidateReview({ run, isWorking, onAccept, onSave }: { run: AgentRunRecord; isWorking: boolean; onAccept: () => void; onSave: (brief: string) => void }) {
  const sourceBrief = String(run.candidateOutput?.art_direction_brief ?? "");
  const [brief, setBrief] = useState(sourceBrief);
  useEffect(() => setBrief(sourceBrief), [run.runId, sourceBrief]);
  const changed = brief.trim() !== sourceBrief.trim();
  return <section className="art-direction-alignment">
    <header><div><Palette size={18} /><span><strong>项目美术方案</strong><small>确认后进入全集资产设计</small></span></div></header>
    <label><span>可直接修改 Agent 的方案</span><textarea value={brief} onChange={(event) => setBrief(event.target.value)} /></label>
    <footer><span>{changed ? "当前包含人工修改" : "当前为 Agent 完整推荐"}</span><div><button disabled={isWorking} onClick={onAccept}>接受推荐并继续</button><button className="primary-button" disabled={isWorking || !brief.trim()} onClick={() => onSave(brief)}>{isWorking ? <LoaderCircle className="spin" size={16} /> : <Check size={16} />}{changed ? "保存修改并继续" : "保存并继续"}</button></div></footer>
  </section>;
}

function ArtAssetProgress({ pipeline, activeStage, hasVisualStandard, onSelect }: { pipeline: SeriesPipelineState | null; activeStage: SeriesAgentStage; hasVisualStandard: boolean; onSelect: (stage: WorkspaceStage) => void }) {
  const artStatus = hasVisualStandard ? pipeline?.stages["series-art"].status ?? "not_ready" : "not_ready";
  const assetStatus = pipeline?.stages["series-assets"].status ?? "not_ready";
  return <div className="art-asset-progress" aria-label="美术与资产阶段进度">
    <button className={activeStage === "series-art" ? "active" : artStatus === "confirmed" ? "complete" : ""} onClick={() => onSelect("series-art")}><span>{artStatus === "confirmed" ? <Check size={14} /> : "1"}</span><strong>项目美术对齐</strong><small>{statusLabel(artStatus)}</small></button>
    <ChevronRight size={15} />
    <button className={activeStage === "series-assets" ? "active" : assetStatus === "confirmed" ? "complete" : ""} onClick={() => onSelect("series-assets")}><span>{assetStatus === "confirmed" ? <Check size={14} /> : "2"}</span><strong>全集资产设计</strong><small>{statusLabel(assetStatus)}</small></button>
  </div>;
}

function stageWorkspaceLabel(stage: SeriesAgentStage) {
  return stage === "series-assets" ? "资产工作台" : stage === "series-continuity" ? "顺场工作台" : "正式结果";
}

function isAgentStage(value: string): value is SeriesAgentStage {
  return AGENT_STAGES.includes(value as SeriesAgentStage);
}

function nextProductionStage(pipeline: SeriesPipelineState | null): WorkspaceStage {
  return AGENT_STAGES.find((stage) => pipeline?.stages[stage].status !== "confirmed") ?? "series-continuity";
}

function coordinationConfirmedCount(pipeline: SeriesPipelineState | null) {
  return (["series-screenplay", "series-direction"] as SeriesAgentStage[]).filter((stage) => pipeline?.stages[stage].status === "confirmed").length;
}

function coordinationStatus(pipeline: SeriesPipelineState | null): SeriesStageStatus {
  const statuses = (["series-screenplay", "series-direction"] as SeriesAgentStage[]).map((stage) => pipeline?.stages[stage].status ?? "not_ready");
  if (statuses.some((status) => status === "failed")) return "failed";
  if (statuses.some((status) => status === "stale")) return "stale";
  if (statuses.some((status) => status === "running")) return "running";
  if (statuses.some((status) => status === "awaiting_review")) return "awaiting_review";
  if (statuses.every((status) => status === "confirmed")) return "confirmed";
  if (statuses.some((status) => status === "ready" || status === "confirmed")) return "ready";
  return "not_ready";
}

function coordinationRefreshToken(pipeline: SeriesPipelineState | null) {
  return (["series-screenplay", "series-direction"] as SeriesAgentStage[]).map((stage) => pipeline?.stages[stage].confirmedAt ?? "").join(":");
}

function artAssetsEntryStage(pipeline: SeriesPipelineState | null): SeriesAgentStage {
  if (pipeline?.stages["series-art"].updateSuggested) return "series-art";
  return pipeline?.stages["series-art"].status === "confirmed" ? "series-assets" : "series-art";
}

function artAssetConfirmedCount(pipeline: SeriesPipelineState | null) {
  return (["series-art", "series-assets"] as SeriesAgentStage[]).filter((stage) => pipeline?.stages[stage].status === "confirmed").length;
}

function artAssetsStatus(pipeline: SeriesPipelineState | null, hasVisualStandard: boolean): SeriesStageStatus {
  if (!hasVisualStandard && !pipeline?.stages["series-art"].formal) return "not_ready";
  const statuses = (["series-art", "series-assets"] as SeriesAgentStage[]).map((stage) => pipeline?.stages[stage].status ?? "not_ready");
  if (statuses.some((status) => status === "failed")) return "failed";
  if (statuses.some((status) => status === "stale")) return "stale";
  if (statuses.some((status) => status === "running")) return "running";
  if (statuses.some((status) => status === "awaiting_review")) return "awaiting_review";
  if (statuses.every((status) => status === "confirmed")) return "confirmed";
  if (statuses.some((status) => status === "ready" || status === "confirmed")) return "ready";
  return "not_ready";
}

function stageActionSummary(status: SeriesStageStatus) {
  return {
    not_ready: "等待前置阶段完成",
    ready: "已具备运行条件",
    running: "Agent 正在分析",
    awaiting_review: "存在需要决定的问题",
    confirmed: "正式产物已生成",
    failed: "本次运行失败，需要处理",
    stale: "上游已变化，需要更新",
  }[status];
}

function artifactSummary(stage: SeriesAgentStage, source: SeriesPipelineState["source"] | undefined) {
  return {
    "series-screenplay": `${source?.chapterCount ?? 0} 个章节 · 分集梗概与人物信息`,
    "series-direction": "导演总指导与篇章导演指导",
    "series-art": "已确认的项目美术总指导",
    "series-assets": `${source?.assetCount ?? 0} 项正式资产及版本`,
    "series-continuity": `${source?.sceneCount ?? 0} 场资产使用与起始状态`,
  }[stage];
}

function confirmedBusinessCount(pipeline: SeriesPipelineState | null, hasVisualStandard: boolean) {
  const screenplay = pipeline?.stages["series-screenplay"].status === "confirmed" ? 1 : 0;
  const direction = pipeline?.stages["series-direction"].status === "confirmed" ? 1 : 0;
  const artAssets = artAssetsStatus(pipeline, hasVisualStandard) === "confirmed" ? 1 : 0;
  const continuity = pipeline?.stages["series-continuity"].status === "confirmed" ? 1 : 0;
  return screenplay + direction + artAssets + continuity;
}

function stageStatusIcon(status: SeriesStageStatus, fallback: ReactNode) {
  if (status === "confirmed") return <Check size={15} />;
  if (status === "running") return <LoaderCircle className="spin" size={15} />;
  if (status === "awaiting_review") return <ClipboardCheck size={15} />;
  if (status === "failed" || status === "stale") return <TriangleAlert size={15} />;
  return fallback;
}

function statusLabel(status: SeriesStageStatus) {
  return { not_ready: "未就绪", ready: "可运行", running: "运行中", awaiting_review: "需要决定", confirmed: "已完成", failed: "运行失败", stale: "需更新" }[status];
}

function runStatusLabel(status: AgentRunRecord["status"]) {
  return { queued: "等待执行", running: "正在分析", completed: "分析完成", execution_failed: "执行失败", cancelled: "已取消" }[status];
}

function runModeLabel(run: AgentRunRecord) {
  return { initial: "首次分析", incremental: "新增剧本继承", candidate_revision: "候选修订", formal_revision: "正式结果修订" }[run.runMode ?? "initial"];
}

function reviewStatusText(run: AgentRunRecord) {
  if (run.reviewStatus === "confirmed") return "已自动写入正式产物";
  if (hasBlockingConflicts(run)) return "存在会影响正式结果的问题";
  if (run.validation?.status === "passed") return "结构校验通过";
  if (run.validation?.status === "failed") return "结构校验未通过";
  return "运行尚未完成";
}

function hasBlockingConflicts(run: AgentRunRecord) {
  const conflicts = Array.isArray(run.candidateOutput?.conflicts) ? run.candidateOutput.conflicts : [];
  const priorConflicts = Array.isArray(run.candidateOutput?.conflicts_with_prior) ? run.candidateOutput.conflicts_with_prior : [];
  return conflicts.some((item) => typeof item !== "string" && item.blocking === true) || priorConflicts.length > 0;
}

function startHint(status: SeriesStageStatus, capabilities: AgentRuntimeCapabilities | null) {
  if (!capabilities?.runnable) return capabilities?.blockedReason || "本机 Codex CLI 尚未就绪";
  if (status === "not_ready") return "请先完成前置阶段";
  if (status === "stale") return "上游正式结果已变化，需要更新当前结果";
  if (status === "confirmed") return "可重新运行；校验通过后自动替换正式版本";
  return "启动后可离开本阶段，运行记录会持续保存";
}

function stageRequirementPlaceholder(stage: SeriesAgentStage) {
  return {
    "series-screenplay": "例如：重点核对人物身份变化；未填写则按剧本自行分析。",
    "series-direction": "例如：表演克制，避免夸张喜剧处理；未填写则由导演自行定调。",
    "series-art": "例如：现代纽约但保留轻奇幻异族质感；参考资料只约束指定对象；未填写则由美术自行定调。",
    "series-assets": "例如：亲属人物注意骨相联系；未填写则按正式美术方案执行。",
    "series-continuity": "例如：重点核对持有物转移；未填写则按剧本顺序完整核验。",
  }[stage];
}

function formatTime(value: string) {
  return value ? new Date(value).toLocaleString("zh-CN", { hour12: false, month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit" }) : "";
}

function progressEventText(value: string) {
  const text = value.trim();
  if (text.startsWith("{")) return "Agent 已完成一轮结构化分析，正在继续处理";
  return text.length > 140 ? `${text.slice(0, 140)}...` : text;
}

function errorMessage(error: unknown, fallback: string) {
  return error instanceof Error ? error.message : fallback;
}
