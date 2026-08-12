import {
  ArrowLeft,
  BookOpen,
  Check,
  CheckCircle2,
  ChevronRight,
  Circle,
  ClipboardCheck,
  FileText,
  ListChecks,
  LoaderCircle,
  PackageSearch,
  Palette,
  Play,
  RefreshCcw,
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
import { SeriesFormalOverview } from "./SeriesFormalOverview";
import { SeriesAgentDrawer } from "./SeriesAgentDrawer";

type WorkspaceStage = "source" | SeriesAgentStage | "complete";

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
  { id: "source", index: 1, label: "剧本导入", short: "原始剧本", description: "当前项目的分集剧本真源", icon: <FileText size={18} /> },
  { id: "series-screenplay", index: 2, label: "全集剧本分析", short: "故事与人物", description: "完整故事、人物小传、分集梗概与分章", icon: <BookOpen size={18} /> },
  { id: "series-direction", index: 3, label: "导演定调", short: "导演视听", description: "导演总指导与视听风格包", icon: <Users size={18} /> },
  { id: "series-art", index: 4, label: "美术定调", short: "美术风格", description: "美术总指导与四类风格包", icon: <Palette size={18} /> },
  { id: "series-assets", index: 5, label: "全集资产", short: "身份与版本", description: "人物、场景、道具身份与稳定版本", icon: <PackageSearch size={18} /> },
  { id: "series-continuity", index: 6, label: "场记顺场表", short: "使用与状态", description: "逐场资产版本、入场状态与持续事件", icon: <ListChecks size={18} /> },
  { id: "complete", index: 7, label: "全集完成", short: "正式产物", description: "全集正式产物检查", icon: <ClipboardCheck size={18} /> },
];

const STAGE_PREREQUISITES: Record<SeriesAgentStage, string[]> = {
  "series-screenplay": ["分集剧本原文"],
  "series-direction": ["分集剧本原文", "已确认全集剧本分析", "导演视听风格库"],
  "series-art": ["分集剧本原文", "已确认全集剧本分析", "项目锁定参数", "美术风格库"],
  "series-assets": ["分集剧本原文", "已确认全集剧本分析", "已确认美术定调", "三类资产风格包"],
  "series-continuity": ["分集剧本原文", "已确认全集资产目录"],
};

export function SeriesWorkspaceView({
  project,
  analysis,
  onBackToProjects,
  onOpenGlobalStage,
  onPipelineChange,
}: {
  project: StoryboardProject;
  analysis: ScriptAnalysis;
  onBackToProjects: () => void;
  onOpenGlobalStage: (stage: "script" | "planning" | "assets") => void;
  onPipelineChange?: (pipeline: SeriesPipelineState) => void;
  onEnterEpisode: (episodeId: string) => void;
  onOpenDeployment: () => void;
}) {
  const [activeStage, setActiveStage] = useState<WorkspaceStage>("source");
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
  const [screenplayChapterMinChars, setScreenplayChapterMinChars] = useState(10000);
  const [isWorking, setIsWorking] = useState(false);
  const [error, setError] = useState("");
  const [chatOpen, setChatOpen] = useState(false);
  const [chatSelection, setChatSelection] = useState({ assetId: "", assetName: "", versionId: "", versionName: "", sceneId: "" });
  const updateChatAsset = useCallback((selection: { assetId: string; assetName: string; versionId: string; versionName: string }) => setChatSelection((current) => ({ ...current, ...selection })), []);
  const updateChatScene = useCallback((sceneId: string) => setChatSelection((current) => ({ ...current, sceneId })), []);

  const currentAgentStage = isAgentStage(activeStage) ? activeStage : null;
  const stageRuns = useMemo(
    () => currentAgentStage ? runs.filter((run) => run.stage === currentAgentStage) : [],
    [currentAgentStage, runs],
  );
  const latestStageRunId = stageRuns[0]?.runId ?? "";

  useEffect(() => {
    void refreshWorkspace(true);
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
        if (!["queued", "running"].includes(detail.status)) await refreshWorkspace(false);
      } catch (pollError) {
        if (!disposed) setError(errorMessage(pollError, "运行状态读取失败"));
      }
    }, 1800);
    return () => {
      disposed = true;
      window.clearInterval(timer);
    };
  }, [project.projectId, selectedRun?.runId, selectedRun?.stage, selectedRun?.status]);

  async function refreshWorkspace(setInitialStage = false) {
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
      if (setInitialStage) setActiveStage(firstActiveStage(nextPipeline));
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
        chapterMinChars: stage === "series-screenplay" ? screenplayChapterMinChars : undefined,
        baseRunId: pipeline?.stages[stage].formal ? "" : selectedRun?.stage === stage && selectedRun.status === "completed" && selectedRun.reviewStatus === "unreviewed" ? selectedRun.runId : "",
      });
      setRuns((current) => [created, ...current]);
      setSelectedRun(created);
      await refreshWorkspace(false);
    } catch (runError) {
      setError(errorMessage(runError, "Agent 启动失败"));
    } finally {
      setIsWorking(false);
    }
  }

  async function confirmRun(run: AgentRunRecord) {
    setIsWorking(true);
    setError("");
    try {
      const reviewed = await reviewAgentRun(project.projectId, run.stage, run.runId, true);
      setRuns((current) => current.map((item) => item.runId === reviewed.runId ? { ...item, ...reviewed } : item));
      setSelectedRun(await loadAgentRun(project.projectId, run.stage, run.runId));
      await refreshWorkspace(false);
    } catch (reviewError) {
      setError(errorMessage(reviewError, "正式产物写入失败"));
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
      await refreshWorkspace(false);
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
      await refreshWorkspace(false);
    } catch (cancelError) {
      setError(errorMessage(cancelError, "取消运行失败"));
    } finally {
      setIsWorking(false);
    }
  }

  return (
    <section className="series-workspace series-production-page">
      <header className="series-production-header">
        <button className="series-back-button" onClick={onBackToProjects}><ArrowLeft size={17} />项目中心</button>
        <div className="series-project-title">
          <span>全集工作区</span>
          <h2>{project.name}</h2>
          <p>{pipeline?.source.episodeCount ?? analysis.episodes.length} 集 · {(pipeline?.source.characterCount ?? project.stats?.totalCharacters ?? 0).toLocaleString()} 字</p>
        </div>
        <div className="series-runtime-status">
          <span className={capabilities?.runnable ? "online" : "offline"} />
          <div><strong>{capabilities?.runnable ? "全集 Agent 已就绪" : "全集 Agent 未就绪"}</strong><small>{capabilities?.version || capabilities?.blockedReason || "正在检查本机运行环境"}</small></div>
          <button title="刷新工作区" onClick={() => void refreshWorkspace(false)} disabled={isWorking}><RefreshCcw size={16} /></button>
        </div>
        <button className={`series-agent-open ${chatOpen ? "active" : ""}`} title="打开全集 Agent" onClick={() => setChatOpen((value) => !value)}><MessageSquareText size={17} /><span>Agent</span></button>
      </header>

      <div className={`series-production-body ${chatOpen ? "chat-open" : ""}`}>
      <div className="series-production-layout">
        <aside className="series-stage-rail">
          <div className="series-stage-rail-title"><strong>全集生产</strong><span>{confirmedCount(pipeline)} / 5 已确认</span></div>
          <nav aria-label="全集生产阶段">
            {STAGES.map((stage) => {
              const status = workspaceStageStatus(stage.id, pipeline);
              return (
                <button key={stage.id} title={stage.label} className={activeStage === stage.id ? "active" : ""} onClick={() => setActiveStage(stage.id)}>
                  <span className={`series-stage-index ${status}`}>{stageStatusIcon(status, stage.icon)}</span>
                  <span><strong>{stage.label}</strong><small>{stage.short}</small></span>
                  <ChevronRight size={16} />
                </button>
              );
            })}
          </nav>
        </aside>

        <main className="series-stage-workarea">
          {error && <div className="series-workspace-error"><TriangleAlert size={17} />{error}</div>}
          {activeStage === "source" && (
            <SourceStage
              pipeline={pipeline}
              analysis={analysis}
              onOpenScript={() => onOpenGlobalStage("script")}
            />
          )}
          {currentAgentStage && (
            <AgentStage
              stage={currentAgentStage}
              projectId={project.projectId}
              pipeline={pipeline}
              capabilities={capabilities}
              runs={stageRuns}
              selectedRun={selectedRun?.stage === currentAgentStage ? selectedRun : null}
              requirement={requirements[currentAgentStage]}
              chapterMinChars={screenplayChapterMinChars}
              isWorking={isWorking}
              onRequirementChange={(value) => setRequirements((current) => ({ ...current, [currentAgentStage]: value }))}
              onChapterMinCharsChange={setScreenplayChapterMinChars}
              onStart={() => void startRun(currentAgentStage)}
              onSelect={(run) => void selectRun(run)}
              onConfirm={(run) => void confirmRun(run)}
              onResolveConflicts={(run, resolutions) => void resolveConflicts(run, resolutions)}
              onCancel={(run) => void cancelRun(run)}
              onAssetSelection={updateChatAsset}
              onSceneSelection={updateChatScene}
            />
          )}
          {activeStage === "complete" && <CompleteStage pipeline={pipeline} onSelectStage={setActiveStage} />}
        </main>
      </div>
      <SeriesAgentDrawer projectId={project.projectId} open={chatOpen} onClose={() => setChatOpen(false)} context={{ projectName: project.name, stage: currentAgentStage ?? activeStage, stageLabel: STAGES.find((row) => row.id === activeStage)?.label ?? "全集工作区", ...chatSelection }} />
      </div>
    </section>
  );
}

function SourceStage({ pipeline, analysis, onOpenScript }: {
  pipeline: SeriesPipelineState | null;
  analysis: ScriptAnalysis;
  onOpenScript: () => void;
}) {
  const episodeIds = pipeline?.source.episodeIds ?? analysis.episodes.map((item) => item.episodeId);
  return (
    <div className="series-stage-page">
      <StageHeading index={1} title="剧本导入" description="原始分集剧本" status={episodeIds.length ? "confirmed" : "not_ready"} />
      <section className="series-source-summary">
        <div><span>分集</span><strong>{episodeIds.length}</strong></div>
        <div><span>总字数</span><strong>{(pipeline?.source.characterCount ?? 0).toLocaleString()}</strong></div>
        <div className="wide"><span>当前范围</span><strong>{episodeIds.length ? `${episodeIds[0]} - ${episodeIds[episodeIds.length - 1]}` : "尚未导入"}</strong></div>
      </section>
      <section className="series-source-list">
        <header><div><FileText size={17} /><strong>分集剧本真源</strong></div><button className="primary-button" onClick={onOpenScript}>{episodeIds.length ? "管理剧本" : "导入剧本"}</button></header>
        {episodeIds.length ? <div>{episodeIds.map((id) => <span key={id}>{id}</span>)}</div> : <p>项目中还没有分集剧本。</p>}
      </section>
      <div className="series-stage-footnote"><CheckCircle2 size={16} />剧本格式校验当前为可选项；全集 Agent 直接读取已导入的原始分集剧本。</div>
    </div>
  );
}

function AgentStage({ stage, projectId, pipeline, capabilities, runs, selectedRun, requirement, chapterMinChars, isWorking, onRequirementChange, onChapterMinCharsChange, onStart, onSelect, onConfirm, onResolveConflicts, onCancel, onAssetSelection, onSceneSelection }: {
  stage: SeriesAgentStage;
  projectId: string;
  pipeline: SeriesPipelineState | null;
  capabilities: AgentRuntimeCapabilities | null;
  runs: AgentRunRecord[];
  selectedRun: AgentRunRecord | null;
  requirement: string;
  chapterMinChars: number;
  isWorking: boolean;
  onRequirementChange: (value: string) => void;
  onChapterMinCharsChange: (value: number) => void;
  onStart: () => void;
  onSelect: (run: AgentRunRecord) => void;
  onConfirm: (run: AgentRunRecord) => void;
  onResolveConflicts: (run: AgentRunRecord, resolutions: ContinuityConflictResolution[]) => void;
  onCancel: (run: AgentRunRecord) => void;
  onAssetSelection: (selection: { assetId: string; assetName: string; versionId: string; versionName: string }) => void;
  onSceneSelection: (sceneId: string) => void;
}) {
  const [resultView, setResultView] = useState<"workbench" | "review">("review");
  const [showRunControls, setShowRunControls] = useState(true);
  const descriptor = STAGES.find((item) => item.id === stage)!;
  const stageState = pipeline?.stages[stage];
  const hasFormalWorkbench = Boolean(stageState?.formal);
  const candidateRevision = !stageState?.formal && selectedRun?.status === "completed" && selectedRun.reviewStatus === "unreviewed" && selectedRun.validation?.status === "passed";
  const revisionMode = Boolean(stageState?.formal || candidateRevision);
  const canStart = capabilities?.runnable && ["ready", "confirmed", "stale", "failed", "awaiting_review"].includes(stageState?.status ?? "not_ready") && !runs.some((run) => ["queued", "running"].includes(run.status)) && (!revisionMode || Boolean(requirement.trim()));
  useEffect(() => {
    setResultView(hasFormalWorkbench ? "workbench" : "review");
    setShowRunControls(!stageState?.formal);
  }, [stage, hasFormalWorkbench]);
  return (
    <div className="series-stage-page">
      <StageHeading index={descriptor.index} title={descriptor.label} description={descriptor.description} status={stageState?.status ?? "not_ready"} />
      {stageState?.formal && !showRunControls ? <section className="series-formal-toolbar"><div><CheckCircle2 size={16} /><span><strong>正在使用已确认的正式产物</strong><small>{stageState.artifactPath}</small></span></div><button onClick={() => setShowRunControls(true)}><RefreshCcw size={14} />修订正式结果</button></section> : <section className="series-stage-inputs">
        <div className="series-stage-input-head"><strong>本次输入</strong><span>运行时锁定快照</span></div>
        <div className="series-stage-input-grid">
          {STAGE_PREREQUISITES[stage].map((item) => <span key={item}><Check size={15} />{item}</span>)}
        </div>
        <div className="series-stage-requirement">
          <label>
            <span>{revisionMode ? "修订要求" : "本次要求"} <small>{revisionMode ? "必须明确填写" : "可留空"}</small></span>
            <textarea value={requirement} onChange={(event) => onRequirementChange(event.target.value)} placeholder={revisionMode ? "明确写出需要修正的结论、范围和预期结果；没有提到的既有结论保持不变。" : stageRequirementPlaceholder(stage)} />
          </label>
          {stage === "series-screenplay" && (
            <label className="series-stage-number-input">
              <span>剧情阶段建议最小字数 <small>防止划分过碎</small></span>
              <input
                type="number"
                min={1000}
                step={1000}
                value={chapterMinChars}
                onChange={(event) => onChapterMinCharsChange(Math.max(1000, Number(event.target.value) || 1000))}
              />
            </label>
          )}
        </div>
        <div className="series-stage-run-row">
          <button className="primary-button" disabled={!canStart || isWorking} onClick={onStart}>{isWorking ? <LoaderCircle className="spin" size={17} /> : <Play size={17} />}{stageState?.formal ? "生成正式结果修订候选" : candidateRevision ? "修订当前候选" : `启动 ${descriptor.label}`}</button>
          {stageState?.formal && <button onClick={() => setShowRunControls(false)}>收起修订区</button>}
          <span>{revisionMode && !requirement.trim() ? "先写明需要修改什么；未提及且无硬事实冲突的内容会保持不变" : startHint(stageState?.status ?? "not_ready", capabilities)}</span>
        </div>
      </section>}

      <div className={`series-run-workspace ${resultView === "workbench" ? "formal-workbench-mode" : ""}`}>
        {resultView === "review" && <aside className="series-run-history">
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
              <header className="series-review-header">
                <div><strong>{runStatusLabel(selectedRun.status)}</strong><span>{runModeLabel(selectedRun)} · {reviewStatusText(selectedRun)}</span></div>
                {hasFormalWorkbench && <div className="series-review-switch"><button className={resultView === "workbench" ? "active" : ""} onClick={() => setResultView("workbench")}>{stage === "series-assets" ? "资产工作台" : stage === "series-continuity" ? "顺场工作台" : "正式结果"}</button><button className={resultView === "review" ? "active" : ""} onClick={() => setResultView("review")}>原始审核稿</button></div>}
                {canConfirm(selectedRun) && <button className="primary-button" disabled={isWorking} onClick={() => onConfirm(selectedRun)}>{isWorking ? <LoaderCircle className="spin" size={16} /> : <Check size={16} />}{isWorking ? "正在正式落盘" : "确认并正式落盘"}</button>}
                {selectedRun.reviewStatus === "confirmed" && <span className="formal-path"><CheckCircle2 size={15} />{selectedRun.formalArtifact || stageState?.artifactPath}</span>}
              </header>
              {stage === "series-screenplay" && selectedRun.parameters?.chapterMinChars && (
                <div className="series-run-parameters">本次剧情阶段建议最小字数：{selectedRun.parameters.chapterMinChars.toLocaleString()}</div>
              )}
              {selectedRun.status === "queued" || selectedRun.status === "running" ? <RunProgress run={selectedRun} isWorking={isWorking} onCancel={() => onCancel(selectedRun)} /> : null}
              {selectedRun.error && <div className="series-review-error">{selectedRun.error}</div>}
              {selectedRun.validation?.status === "failed" && <div className="series-review-error">{selectedRun.validation.errors.join("；")}</div>}
              <div className="series-review-scroll">
                {stage === "series-continuity" && resultView === "review" && <ContinuityConflictPanel run={selectedRun} isWorking={isWorking} onResolve={(resolutions) => onResolveConflicts(selectedRun, resolutions)} />}
                {stage === "series-assets" && stageState?.formal && resultView === "workbench"
                  ? <SeriesAssetCatalogView projectId={projectId} refreshToken={`${stageState?.confirmedAt ?? ""}:${selectedRun.runId}:${selectedRun.reviewStatus}`} onSelectionChange={onAssetSelection} />
                  : stage === "series-continuity" && stageState?.formal && resultView === "workbench"
                    ? <SeriesContinuityWorkspace projectId={projectId} refreshToken={`${stageState?.confirmedAt ?? ""}:${selectedRun.runId}:${selectedRun.reviewStatus}`} onSceneChange={onSceneSelection} />
                    : ["series-screenplay", "series-direction", "series-art"].includes(stage) && stageState?.formal && resultView === "workbench"
                      ? <SeriesFormalOverview projectId={projectId} stage={stage as Extract<SeriesAgentStage, "series-screenplay" | "series-direction" | "series-art">} refreshToken={`${stageState?.confirmedAt ?? ""}:${selectedRun.runId}:${selectedRun.reviewStatus}`} />
                  : selectedRun.reviewMarkdown ? <ReviewDocument markdown={selectedRun.reviewMarkdown} /> : selectedRun.status === "completed" ? <OutputFallback run={selectedRun} /> : null}
              </div>
            </>
          ) : (
            <div className="series-review-empty"><Sparkles size={26} /><strong>尚无候选</strong><span>启动本阶段后，中文审核结果会显示在这里。</span></div>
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
  const conflicts = ((run.candidateOutput?.conflicts ?? []) as unknown[]).filter(
    (row): row is ContinuityConflict => typeof row === "object" && row !== null && "conflict_id" in row,
  );
  const saved = run.conflictResolutions ?? [];
  const savedById = new Map(saved.map((row) => [row.conflictId, row]));
  const managed = conflicts.filter((row) => row.blocking || savedById.has(row.conflict_id));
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
  }, [run.runId, run.reviewMarkdown]);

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
        <div><TriangleAlert size={18} /><span><strong>{managed.some((row) => row.blocking) ? `${managed.filter((row) => row.blocking).length} 个问题需要决定` : `${saved.length} 项裁决已应用`}</strong><small>{managed.some((row) => row.blocking) ? "处理后只重新校验当前结果，不会重跑 Agent" : "正式落盘前仍可修改并重新应用"}</small></span></div>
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
                <label className="wide"><span>裁决说明 <small>仅用于本次审核追溯</small></span><textarea value={draft.decision} onChange={(event) => update(conflict.conflict_id, { decision: event.target.value })} placeholder="说明为什么这样处理" /></label>
                <button type="button" className="secondary-button" onClick={() => update(conflict.conflict_id, { decision: conflict.recommendation })}>采用 Agent 建议并编辑</button>
              </div>
            )}
            {!isManaged && <div className="conflict-agent-action"><CheckCircle2 size={15} />候选已按动作正文处理，不阻断正式落盘</div>}
          </article>
        );
      })}
      {managed.length > 0 && run.reviewStatus !== "confirmed" && <footer><span>{unresolved.length || missingSelections.length || missingStateData.length ? "请补全会写入顺场表的处理结果" : "全部阻断问题已有明确处理结果"}</span><button className="primary-button" disabled={!ready || isWorking} onClick={() => onResolve(managed.map((conflict) => drafts[conflict.conflict_id]))}>{isWorking ? <LoaderCircle className="spin" size={16} /> : <Check size={16} />}{isWorking ? "正在应用并复核" : saved.length ? "保存修改并重新校验" : "应用裁决并重新校验"}</button></footer>}
    </section>
  );
}

function requiresTargetSelection(conflict: ContinuityConflict) {
  return ["missing_asset", "missing_version", "ambiguous_identity", "ambiguous_version"].includes(conflict.conflict_type);
}

function CompleteStage({ pipeline, onSelectStage }: { pipeline: SeriesPipelineState | null; onSelectStage: (stage: WorkspaceStage) => void }) {
  return (
    <div className="series-stage-page">
      <StageHeading index={7} title="全集完成状态" description="正式产物" status={pipeline?.complete ? "confirmed" : "not_ready"} />
      <section className="series-completion-summary">
        <div className={pipeline?.complete ? "complete" : "pending"}>{pipeline?.complete ? <CheckCircle2 size={28} /> : <ListChecks size={28} />}<strong>{pipeline?.complete ? "全集阶段已完成" : "全集阶段尚未完成"}</strong><span>{confirmedCount(pipeline)} / 5 项正式产物已确认</span></div>
        <div className="series-artifact-list">
          {AGENT_STAGES.map((stage) => {
            const descriptor = STAGES.find((item) => item.id === stage)!;
            const state = pipeline?.stages[stage];
            return <button key={stage} onClick={() => onSelectStage(stage)}><span>{state?.status === "confirmed" ? <CheckCircle2 size={17} /> : <Circle size={17} />}</span><div><strong>{descriptor.label}</strong><small>{state?.formal ? state.artifactPath : "尚未形成正式产物"}</small></div><em>{statusLabel(state?.status ?? "not_ready")}</em></button>;
          })}
        </div>
      </section>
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

function ReviewDocument({ markdown }: { markdown: string }) {
  const lines = markdown.split(/\r?\n/);
  const nodes: ReactNode[] = [];
  let table: string[] = [];
  const flushTable = () => {
    if (!table.length) return;
    nodes.push(<pre className="review-table" key={`table-${nodes.length}`}>{table.join("\n")}</pre>);
    table = [];
  };
  lines.forEach((raw, index) => {
    const line = raw.trim();
    if (line.startsWith("|")) {
      table.push(cleanMarkdown(line));
      return;
    }
    flushTable();
    if (!line) return;
    if (line === "---") nodes.push(<hr key={index} />);
    else if (line.startsWith("### ")) nodes.push(<h4 key={index}>{cleanMarkdown(line.slice(4))}</h4>);
    else if (line.startsWith("## ")) nodes.push(<h3 key={index}>{cleanMarkdown(line.slice(3))}</h3>);
    else if (line.startsWith("# ")) nodes.push(<h2 key={index}>{cleanMarkdown(line.slice(2))}</h2>);
    else if (line.startsWith("> ")) nodes.push(<blockquote key={index}>{cleanMarkdown(line.slice(2))}</blockquote>);
    else if (line.startsWith("- ")) nodes.push(<div className="review-list-item" key={index}><span />{cleanMarkdown(line.slice(2))}</div>);
    else nodes.push(<p key={index}>{cleanMarkdown(line)}</p>);
  });
  flushTable();
  return <article className="series-review-document">{nodes}</article>;
}

function OutputFallback({ run }: { run: AgentRunRecord }) {
  const output = run.candidateOutput ?? run.rawOutput;
  return <div className="series-review-empty"><TriangleAlert size={22} /><strong>中文审核页尚未生成</strong><span>{output ? "结构化候选已保存，可刷新后重试。" : "本次运行没有可审核的候选输出。"}</span></div>;
}

function isAgentStage(value: string): value is SeriesAgentStage {
  return AGENT_STAGES.includes(value as SeriesAgentStage);
}

function firstActiveStage(pipeline: SeriesPipelineState): WorkspaceStage {
  if (!pipeline.source.episodeCount) return "source";
  const next = AGENT_STAGES.find((stage) => pipeline.stages[stage].status !== "confirmed");
  return next ?? "complete";
}

function workspaceStageStatus(stage: WorkspaceStage, pipeline: SeriesPipelineState | null): SeriesStageStatus {
  if (stage === "source") return pipeline?.source.episodeCount ? "confirmed" : "not_ready";
  if (stage === "complete") return pipeline?.complete ? "confirmed" : "not_ready";
  return pipeline?.stages[stage].status ?? "not_ready";
}

function confirmedCount(pipeline: SeriesPipelineState | null) {
  return AGENT_STAGES.filter((stage) => pipeline?.stages[stage].status === "confirmed").length;
}

function stageStatusIcon(status: SeriesStageStatus, fallback: ReactNode) {
  if (status === "confirmed") return <Check size={15} />;
  if (status === "running") return <LoaderCircle className="spin" size={15} />;
  if (status === "awaiting_review") return <ClipboardCheck size={15} />;
  if (status === "failed" || status === "stale") return <TriangleAlert size={15} />;
  return fallback;
}

function statusLabel(status: SeriesStageStatus) {
  return { not_ready: "未就绪", ready: "可运行", running: "运行中", awaiting_review: "待审核", confirmed: "已确认", failed: "运行失败", stale: "需更新" }[status];
}

function runStatusLabel(status: AgentRunRecord["status"]) {
  return { queued: "等待执行", running: "正在分析", completed: "分析完成", execution_failed: "执行失败", cancelled: "已取消" }[status];
}

function runModeLabel(run: AgentRunRecord) {
  return { initial: "首次分析", candidate_revision: "候选修订", formal_revision: "正式结果修订" }[run.runMode ?? "initial"];
}

function reviewStatusText(run: AgentRunRecord) {
  if (run.reviewStatus === "confirmed") return "已写入正式产物";
  if (run.stage === "series-continuity" && run.candidateOutput?.verification && (run.candidateOutput.verification as Record<string, unknown>).ready_for_confirmation === false) return "存在待处理冲突，暂不可确认";
  if (run.validation?.status === "passed") return "结构校验通过，等待人工确认";
  if (run.validation?.status === "failed") return "结构校验未通过";
  return "候选尚未完成";
}

function canConfirm(run: AgentRunRecord) {
  const continuityReady = run.stage !== "series-continuity"
    || !run.candidateOutput?.verification
    || (run.candidateOutput.verification as Record<string, unknown>).ready_for_confirmation !== false;
  const resolutionsComplete = run.stage !== "series-continuity" || (run.conflictResolutions ?? []).every((row) => (
    row.conflictType !== "continuity_break" || Boolean(row.effectiveSceneId && row.resultingState?.trim() && row.applyAt)
  ));
  return run.status === "completed" && run.validation?.status === "passed" && run.reviewStatus !== "confirmed" && continuityReady && resolutionsComplete;
}

function startHint(status: SeriesStageStatus, capabilities: AgentRuntimeCapabilities | null) {
  if (!capabilities?.runnable) return capabilities?.blockedReason || "本机 Codex CLI 尚未就绪";
  if (status === "not_ready") return "请先确认前置阶段";
  if (status === "stale") return "剧本范围已变化，需要重新分析并确认";
  if (status === "confirmed") return "可重新运行；确认新候选后替换当前正式版本";
  return "启动后可离开本阶段，运行记录会持续保存";
}

function stageRequirementPlaceholder(stage: SeriesAgentStage) {
  return {
    "series-screenplay": "例如：重点核对人物身份变化；未填写则按剧本自行分析。",
    "series-direction": "例如：表演克制，避免夸张喜剧处理；未填写则由导演自行定调。",
    "series-art": "例如：现代纽约但保留轻奇幻异族质感；未填写则由美术自行定调。",
    "series-assets": "例如：亲属人物注意骨相联系；未填写则按已确认美术方案执行。",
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

function cleanMarkdown(value: string) {
  return value.replace(/\*\*/g, "").replace(/`/g, "");
}

function errorMessage(error: unknown, fallback: string) {
  return error instanceof Error ? error.message : fallback;
}
