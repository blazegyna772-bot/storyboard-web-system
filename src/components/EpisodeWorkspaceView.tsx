import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import {
  ArrowLeft,
  Boxes,
  CheckCircle2,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  CircleAlert,
  Expand,
  FileText,
  Film,
  Image,
  Layers3,
  ListFilter,
  Mic2,
  MoreHorizontal,
  Package,
  Play,
  RefreshCcw,
  Save,
  Search,
  SlidersHorizontal,
  Sparkles,
  WandSparkles,
  X,
} from "lucide-react";
import type { StoryboardProject } from "../lib/projectStore";
import type { EpisodeResult } from "../lib/storyboard";
import type { StoryWorkflowState } from "../lib/storyWorkflowApi";
import { loadAssetProductionSlice, type AssetProductionSlice, type EpisodeAssetProjection } from "../lib/assetProductionApi";
import { compileEpisodeContext, loadEpisodeContext, type EpisodeContextSlice } from "../lib/episodeContextApi";
import { compileEpisodeGenerationPackages, compileEpisodePanels, generateEpisodePanelImage, generateEpisodePanelPrompts, loadEpisodePanels, panelMediaUrl, saveEpisodePanels, updateEpisodePanelMedia, uploadEpisodePanelMedia, type EpisodePanel, type EpisodePanelsSlice, type PanelMediaItem } from "../lib/episodePanelsApi";
import { toBackendAssetImageUrl } from "../lib/assetApi";
import { assetKindOptions } from "../lib/assetLabels";
import { compileEpisodeDialogue, compileEpisodeEditManifest, loadEpisodeDialogue, saveEpisodeDialogue, uploadDialogueAudio, uploadEpisodeDeliveryMedia, type DialogueLine, type DialogueManifest } from "../lib/deliveryApi";
import { createAgentRun, listAgentRuns, loadAgentCapabilities, loadAgentRun, reviewAgentRun, type AgentRunRecord, type AgentRunStage, type AgentRuntimeCapabilities } from "../lib/agentRuntimeApi";

type PanelView = "edit" | "assemble";

type PanelModel = {
  panelId: string;
  title: string;
  sourceText: string;
  imagePrompt: string;
  videoPrompt: string;
  storyboardText: string;
  estimatedSeconds?: number;
  sceneId: string;
  sourceSceneId: string;
  assetRefMode: "auto" | "manual";
  assetRefs: Array<Record<string, string>>;
  media: { images: PanelMediaItem[]; videos: PanelMediaItem[]; audio: PanelMediaItem[] };
  isPlaceholder?: boolean;
};

export function EpisodeWorkspaceView({
  project,
  episode,
  episodes,
  workflow,
  isScriptTruthReady,
  onBackToSeries,
  onSelectEpisode,
  onOpenStage,
}: {
  project: StoryboardProject;
  episode: EpisodeResult;
  episodes: EpisodeResult[];
  workflow: StoryWorkflowState | null;
  isScriptTruthReady: boolean;
  onBackToSeries: () => void;
  onSelectEpisode: (episodeId: string) => void;
  onOpenStage: (stage: "storyboard" | "video" | "assets" | "script") => void;
}) {
  const [view, setView] = useState<PanelView>("edit");
  const [selectedPanelId, setSelectedPanelId] = useState("PENDING");
  const [query, setQuery] = useState("");
  const [assetData, setAssetData] = useState<AssetProductionSlice | null>(null);
  const [assetLoadError, setAssetLoadError] = useState("");
  const [episodeContext, setEpisodeContext] = useState<EpisodeContextSlice | null>(null);
  const [contextLoadError, setContextLoadError] = useState("");
  const [isCompilingContext, setIsCompilingContext] = useState(false);
  const [panelData, setPanelData] = useState<EpisodePanelsSlice | null>(null);
  const [panelLoadError, setPanelLoadError] = useState("");
  const [panelNotice, setPanelNotice] = useState("");
  const [isCompilingPanels, setIsCompilingPanels] = useState(false);
  const [isSavingPanel, setIsSavingPanel] = useState(false);
  const [isInferringPanel, setIsInferringPanel] = useState(false);
  const [isCompilingPackage, setIsCompilingPackage] = useState(false);
  const [isUploadingMedia, setIsUploadingMedia] = useState(false);
  const [isCompilingDelivery, setIsCompilingDelivery] = useState(false);
  const [isDialogueOpen, setIsDialogueOpen] = useState(false);
  const [dialogueManifest, setDialogueManifest] = useState<DialogueManifest | null>(null);
  const [isDialogueWorking, setIsDialogueWorking] = useState(false);
  const [isAgentReviewOpen, setIsAgentReviewOpen] = useState(false);
  const [agentCapabilities, setAgentCapabilities] = useState<AgentRuntimeCapabilities | null>(null);
  const [agentRuns, setAgentRuns] = useState<AgentRunRecord[]>([]);
  const [selectedAgentRun, setSelectedAgentRun] = useState<AgentRunRecord | null>(null);
  const [isAgentWorking, setIsAgentWorking] = useState(false);
  const panels = useMemo(() => buildPanels(episode, workflow, panelData), [episode, workflow, panelData]);
  const visiblePanels = panels.filter((panel) => `${panel.panelId} ${panel.title} ${panel.sourceText}`.toLowerCase().includes(query.trim().toLowerCase()));
  const selectedPanel = visiblePanels.find((panel) => panel.panelId === selectedPanelId) ?? visiblePanels[0] ?? panels[0];
  const selectedIndex = Math.max(0, panels.findIndex((panel) => panel.panelId === selectedPanel.panelId));
  const formalEpisodeAssets = assetData?.snapshotProjection ?? null;

  useEffect(() => {
    function handlePaste(event: ClipboardEvent) {
      if (view !== "assemble" || selectedPanel.isPlaceholder || isUploadingMedia) return;
      const image = Array.from(event.clipboardData?.files ?? []).find((file) => file.type.startsWith("image/"));
      if (!image) return;
      event.preventDefault();
      const extension = image.type.split("/")[1]?.replace("jpeg", "jpg") || "png";
      const namedImage = image.name && image.name !== "image.png" ? image : new File([image], `粘贴图片-${Date.now()}.${extension}`, { type: image.type || "image/png" });
      void handleUploadMedia(selectedPanel.panelId, "image", namedImage);
    }
    window.addEventListener("paste", handlePaste);
    return () => window.removeEventListener("paste", handlePaste);
  }, [episode.episodeId, isUploadingMedia, project.projectId, selectedPanel.isPlaceholder, selectedPanel.panelId, view]);

  useEffect(() => {
    let cancelled = false;
    setAssetData(null);
    setAssetLoadError("");
    if (!project.projectId || !episode.episodeId) return () => { cancelled = true; };
    void loadAssetProductionSlice(project.projectId, episode.episodeId)
      .then((next) => { if (!cancelled) setAssetData(next); })
      .catch((error) => { if (!cancelled) setAssetLoadError(error instanceof Error ? error.message : "本集资产读取失败"); });
    return () => { cancelled = true; };
  }, [episode.episodeId, project.projectId]);

  useEffect(() => {
    let cancelled = false;
    setPanelData(null);
    setPanelLoadError("");
    if (!project.projectId || !episode.episodeId) return () => { cancelled = true; };
    void loadEpisodePanels(project.projectId, episode.episodeId)
      .then((next) => { if (!cancelled) setPanelData(next); })
      .catch((error) => { if (!cancelled) setPanelLoadError(error instanceof Error ? error.message : "panel 读取失败"); });
    return () => { cancelled = true; };
  }, [episode.episodeId, project.projectId]);

  useEffect(() => {
    let cancelled = false;
    setEpisodeContext(null);
    setContextLoadError("");
    if (!project.projectId || !episode.episodeId) return () => { cancelled = true; };
    void loadEpisodeContext(project.projectId, episode.episodeId)
      .then((next) => { if (!cancelled) setEpisodeContext(next); })
      .catch((error) => { if (!cancelled) setContextLoadError(error instanceof Error ? error.message : "本集上下文读取失败"); });
    return () => { cancelled = true; };
  }, [episode.episodeId, project.projectId]);

  useEffect(() => {
    if (!isAgentReviewOpen || !selectedAgentRun || !["queued", "running"].includes(selectedAgentRun.status)) return;
    let cancelled = false;
    let refreshing = false;
    const refresh = async () => {
      if (refreshing) return;
      refreshing = true;
      try {
        const detail = await loadAgentRun(project.projectId, selectedAgentRun.stage, selectedAgentRun.runId);
        if (cancelled) return;
        setSelectedAgentRun(detail);
        setAgentRuns((current) => current.map((item) => item.runId === detail.runId ? { ...item, ...detail } : item));
      } finally {
        refreshing = false;
      }
    };
    void refresh();
    const timer = window.setInterval(() => void refresh(), 1500);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [isAgentReviewOpen, project.projectId, selectedAgentRun?.runId, selectedAgentRun?.stage, selectedAgentRun?.status]);

  return (
    <section className="panel-centered-workbench">
      <header className="panel-workbench-header">
        <button onClick={onBackToSeries}><ArrowLeft size={17} />全集</button>
        <div className="panel-workbench-title"><strong>{project.name}</strong><span>/</span><h2>{episode.episodeId} · {episode.title || "未命名集"}</h2></div>
        <label className="panel-episode-switcher">切换集<select value={episode.episodeId} onChange={(event) => onSelectEpisode(event.target.value)}>{episodes.map((item) => <option key={item.episodeId} value={item.episodeId}>{item.episodeId} · {item.title || "未命名集"}</option>)}</select><ChevronDown size={14} /></label>
      </header>

      <div className="panel-workbench-toolbar">
        <label className="panel-filter-input"><ListFilter size={15} /><input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="筛选 panel" /></label>
        <button><Boxes size={15} />任务队列</button>
        <div className="panel-view-switch" aria-label="panel工作视图"><button className={view === "edit" ? "active" : ""} onClick={() => setView("edit")}><FileText size={15} />分镜编辑</button><button className={view === "assemble" ? "active" : ""} onClick={() => setView("assemble")}><SlidersHorizontal size={15} />生成装配</button></div>
        <span className="panel-count-label">{panelData?.document ? `${panels.length} 个 panel` : "panel 待编译"}</span>
        <button disabled={!panelData?.status.canCompile || isCompilingPanels} onClick={() => void handleCompilePanels()}><RefreshCcw size={15} />{isCompilingPanels ? "编译中" : panelData?.status.stale ? "重编译 panel" : "编译 panel"}</button>
        <button><Image size={15} />图片批量</button><button disabled={!panelData?.document || isInferringPanel} onClick={() => void handleGeneratePanelPrompts(panelData?.document?.panels.map((panel) => panel.panelId) ?? [])}><Layers3 size={15} />{isInferringPanel ? "推理中" : "全部 panel 推理"}</button>
        <button disabled={!panelData?.document || isCompilingPackage} onClick={() => void handleCompileGenerationPackage()}><Package size={15} />{isCompilingPackage ? "编译中" : "编译生成包"}</button>
        <button disabled={!panelData?.document || isCompilingDelivery} onClick={() => void handleCompileDelivery()}><Film size={15} />{isCompilingDelivery ? "整理中" : "后期多轨清单"}</button>
        <button disabled={!panelData?.document} onClick={() => void openDialogueReview()}><Mic2 size={15} />台词与音频</button>
        <button disabled={!panelData?.document} onClick={() => void openAgentReview()}><Sparkles size={15} />Agent 复核</button>
        <button className="toolbar-spacer-action"><Sparkles size={15} />风格参考</button><button><RefreshCcw size={15} />批量替换</button>
      </div>

      <div className="panel-workbench-body">
        <aside className="panel-list-column">
          <div className="panel-list-heading"><strong>分镜列表</strong><span>{panels.length}</span></div>
          <div className="panel-list-scroll">
            {visiblePanels.map((panel, index) => <button key={panel.panelId} className={panel.panelId === selectedPanel.panelId ? "active" : ""} onClick={() => setSelectedPanelId(panel.panelId)}><span className="panel-list-number">{String(index + 1).padStart(2, "0")}</span><span className="panel-list-thumb"><Image size={16} /></span><span><strong>{panel.title}</strong><small>{panel.sourceText || "等待分镜文案"}</small></span></button>)}
          </div>
        </aside>

        <main className="panel-detail-column">
          <div className="panel-detail-topbar"><div><strong>{selectedPanel.panelId}</strong><span>{selectedPanel.title}</span></div><div><button title="上一个 panel" onClick={() => movePanel(-1)} disabled={selectedIndex <= 0}><ChevronLeft size={16} /></button><button title="下一个 panel" onClick={() => movePanel(1)} disabled={selectedIndex >= panels.length - 1}><ChevronRight size={16} /></button><button title="更多"><MoreHorizontal size={16} /></button></div></div>
          {!isScriptTruthReady && <div className="panel-inline-warning"><CircleAlert size={15} />剧本真源尚未确认；当前可以查看工作台结构，生产写入会在确认后开放。</div>}
          {assetLoadError && <div className="panel-inline-warning"><CircleAlert size={15} />{assetLoadError}</div>}
          {assetData && (!assetData.snapshot.exists || assetData.snapshot.stale) && <div className="panel-inline-warning"><CircleAlert size={15} />{assetData.snapshot.stale ? "本集资产真源已经变化，请重新编译资产快照后再进入生成装配。" : "本集尚未编译正式资产快照。"}</div>}
          {contextLoadError && <div className="panel-inline-warning"><CircleAlert size={15} />{contextLoadError}</div>}
          {panelLoadError && <div className="panel-inline-warning"><CircleAlert size={15} />{panelLoadError}</div>}
          {panelNotice && <div className="episode-context-ready"><CheckCircle2 size={15} /><span>{panelNotice}</span></div>}
          {episodeContext && (!episodeContext.status.exists || episodeContext.status.stale) && (
            <div className="panel-inline-warning episode-context-warning">
              <CircleAlert size={15} />
              <span>{episodeContext.status.stale ? "本集生产上下文已过期。" : "本集尚未编译正式生产上下文。"}{episodeContext.status.blockers[0] ? ` ${episodeContext.status.blockers[0]}` : ""}</span>
              <button disabled={!episodeContext.status.canCompile || isCompilingContext} onClick={() => void handleCompileContext()}>
                <RefreshCcw size={14} />{isCompilingContext ? "编译中" : "编译本集上下文"}
              </button>
            </div>
          )}
          {episodeContext?.snapshot && !episodeContext.status.stale && (
            <div className="episode-context-ready"><CheckCircle2 size={15} /><span>本集正式上下文已就绪</span><small>{episodeContext.snapshot.storyContext.chapterId} · {(episodeContext.snapshot.storyContext.performanceGuidance?.length ?? 0) + episodeContext.snapshot.storyContext.characterConstraints.length + episodeContext.snapshot.storyContext.continuityConstraints.length + episodeContext.snapshot.storyContext.chapterContexts.length} 条全集约束</small></div>
          )}
          {panelData && (!panelData.status.exists || panelData.status.stale) && <div className="panel-inline-warning"><CircleAlert size={15} />{panelData.status.stale ? "分块规划或正式上下文已更新，请重编译 panel。" : panelData.status.blockers[0] || "请先确认每场分块规划，再编译 panel。"}</div>}
          {view === "edit" ? <PanelEditView panel={selectedPanel} episodeAssets={formalEpisodeAssets} onOpenStage={onOpenStage} onFieldChange={(updates) => updatePanelDraft(selectedPanel.panelId, updates)} onSave={() => void handleSavePanels()} onInfer={() => void handleGeneratePanelPrompts([selectedPanel.panelId])} isSaving={isSavingPanel} isInferring={isInferringPanel} /> : <PanelAssemblyView projectId={project.projectId} panel={selectedPanel} episodeAssets={formalEpisodeAssets} onOpenStage={onOpenStage} onUpload={(kind, file) => void handleUploadMedia(selectedPanel.panelId, kind, file)} onUpdateMedia={(mediaId, label, note) => void handleUpdateMedia(selectedPanel.panelId, mediaId, label, note)} onGenerateImage={() => void handleGenerateImage(selectedPanel.panelId)} onNotice={setPanelNotice} isUploading={isUploadingMedia} />}
        </main>
      </div>
      {isDialogueOpen && dialogueManifest && (
        <DialogueReviewDialog
          manifest={dialogueManifest}
          isWorking={isDialogueWorking}
          onChange={setDialogueManifest}
          onClose={() => setIsDialogueOpen(false)}
          onRecompile={() => void recompileDialogue()}
          onSave={() => void saveDialogue()}
          onUploadAudio={(lineId, file) => void uploadLineAudio(lineId, file)}
          onUploadDelivery={(kind, file) => void uploadDeliveryFile(kind, file)}
        />
      )}
      {isAgentReviewOpen && (
        <AgentReviewDialog
          capabilities={agentCapabilities}
          runs={agentRuns}
          selected={selectedAgentRun}
          episodeId={episode.episodeId}
          panelId={selectedPanel?.panelId ?? ""}
          isWorking={isAgentWorking}
          onClose={() => setIsAgentReviewOpen(false)}
          onRefresh={() => void refreshAgentRuns()}
          onSelect={(run) => void selectAgentRun(run)}
          onCreate={(stage, instruction) => void startAgentReview(stage, instruction)}
          onReview={(run, confirmed) => void setAgentRunReview(run, confirmed)}
        />
      )}
    </section>
  );

  function movePanel(offset: number) {
    const next = panels[selectedIndex + offset];
    if (next) setSelectedPanelId(next.panelId);
  }

  async function handleCompileContext() {
    setIsCompilingContext(true);
    setContextLoadError("");
    try {
      await compileEpisodeContext(project.projectId, episode.episodeId);
      setEpisodeContext(await loadEpisodeContext(project.projectId, episode.episodeId));
    } catch (error) {
      setContextLoadError(error instanceof Error ? error.message : "本集上下文编译失败");
    } finally {
      setIsCompilingContext(false);
    }
  }

  async function handleCompilePanels() {
    setIsCompilingPanels(true);
    setPanelLoadError("");
    try {
      await compileEpisodePanels(project.projectId, episode.episodeId);
      setPanelData(await loadEpisodePanels(project.projectId, episode.episodeId));
    } catch (error) {
      setPanelLoadError(error instanceof Error ? error.message : "panel 编译失败");
    } finally {
      setIsCompilingPanels(false);
    }
  }

  function updatePanelDraft(panelId: string, updates: Partial<EpisodePanel>) {
    setPanelData((current) => current?.document ? {
      ...current,
      document: { ...current.document, panels: current.document.panels.map((panel) => panel.panelId === panelId ? { ...panel, ...updates } : panel) },
    } : current);
  }

  async function handleSavePanels() {
    if (!panelData?.document) return;
    setIsSavingPanel(true);
    setPanelLoadError("");
    try {
      const document = await saveEpisodePanels(project.projectId, episode.episodeId, panelData.document.panels);
      setPanelData((current) => current ? { ...current, document } : current);
    } catch (error) {
      setPanelLoadError(error instanceof Error ? error.message : "panel 保存失败");
    } finally {
      setIsSavingPanel(false);
    }
  }

  async function handleGeneratePanelPrompts(panelIds: string[]) {
    if (!panelIds.length) return;
    setIsInferringPanel(true);
    setPanelLoadError("");
    try {
      const document = await generateEpisodePanelPrompts(project.projectId, episode.episodeId, panelIds);
      setPanelData((current) => current ? { ...current, document } : current);
    } catch (error) {
      setPanelLoadError(error instanceof Error ? error.message : "panel 提示词推理失败");
    } finally {
      setIsInferringPanel(false);
    }
  }

  async function handleCompileGenerationPackage() {
    setIsCompilingPackage(true);
    setPanelLoadError("");
    try {
      const result = await compileEpisodeGenerationPackages(project.projectId, episode.episodeId);
      setPanelNotice(`生成包已编译：${result.items.length} 个 panel。`);
    } catch (error) {
      setPanelLoadError(error instanceof Error ? error.message : "生成包编译失败");
    } finally {
      setIsCompilingPackage(false);
    }
  }

  async function handleUploadMedia(panelId: string, kind: "image" | "video" | "audio", file: File) {
    setIsUploadingMedia(true);
    setPanelLoadError("");
    try {
      const result = await uploadEpisodePanelMedia(project.projectId, episode.episodeId, panelId, kind, file);
      setPanelData((current) => current ? { ...current, document: result.document } : current);
      setPanelNotice(`${kind === "image" ? "图片" : kind === "video" ? "视频" : "音频"}已加入当前 panel 的历史记录。`);
    } catch (error) {
      setPanelLoadError(error instanceof Error ? error.message : "媒体上传失败");
    } finally {
      setIsUploadingMedia(false);
    }
  }

  async function handleUpdateMedia(panelId: string, mediaId: string, label: string, note: string) {
    setIsUploadingMedia(true);
    setPanelLoadError("");
    try {
      const result = await updateEpisodePanelMedia(project.projectId, episode.episodeId, panelId, mediaId, label, note);
      setPanelData((current) => current ? { ...current, document: result.document } : current);
      setPanelNotice("媒体版本名称和备注已保存。");
    } catch (error) {
      setPanelLoadError(error instanceof Error ? error.message : "媒体备注保存失败");
    } finally {
      setIsUploadingMedia(false);
    }
  }

  async function handleCompileDelivery() {
    setIsCompilingDelivery(true);
    setPanelLoadError("");
    try {
      const dialogue = await compileEpisodeDialogue(project.projectId, episode.episodeId);
      const manifest = await compileEpisodeEditManifest(project.projectId, episode.episodeId);
      setPanelNotice(`后期清单已编译：${manifest.videoTracks.length} 条视频轨，识别 ${dialogue.lines.length} 条待确认台词。`);
    } catch (error) {
      setPanelLoadError(error instanceof Error ? error.message : "后期清单编译失败");
    } finally {
      setIsCompilingDelivery(false);
    }
  }

  async function openDialogueReview() {
    setIsDialogueWorking(true);
    setPanelLoadError("");
    try {
      let manifest: DialogueManifest;
      try {
        manifest = await loadEpisodeDialogue(project.projectId, episode.episodeId);
      } catch {
        manifest = await compileEpisodeDialogue(project.projectId, episode.episodeId);
      }
      setDialogueManifest(manifest);
      setIsDialogueOpen(true);
    } catch (error) {
      setPanelLoadError(error instanceof Error ? error.message : "台词清单读取失败");
    } finally {
      setIsDialogueWorking(false);
    }
  }

  async function recompileDialogue() {
    setIsDialogueWorking(true);
    try {
      setDialogueManifest(await compileEpisodeDialogue(project.projectId, episode.episodeId));
      setPanelNotice("已按最新 panel 文案重新识别台词，并保留未变化台词的人工确认和音频映射。");
    } catch (error) {
      setPanelLoadError(error instanceof Error ? error.message : "台词重新识别失败");
    } finally {
      setIsDialogueWorking(false);
    }
  }

  async function saveDialogue() {
    if (!dialogueManifest) return;
    setIsDialogueWorking(true);
    try {
      setDialogueManifest(await saveEpisodeDialogue(project.projectId, episode.episodeId, dialogueManifest.lines));
      setPanelNotice("台词确认、音色身份和音频选择已保存。");
    } catch (error) {
      setPanelLoadError(error instanceof Error ? error.message : "台词清单保存失败");
    } finally {
      setIsDialogueWorking(false);
    }
  }

  async function uploadLineAudio(lineId: string, file: File) {
    setIsDialogueWorking(true);
    try {
      const result = await uploadDialogueAudio(project.projectId, episode.episodeId, lineId, file);
      setDialogueManifest(result.manifest);
      setPanelNotice("单句音频已导入并设为当前版本。");
    } catch (error) {
      setPanelLoadError(error instanceof Error ? error.message : "台词音频导入失败");
    } finally {
      setIsDialogueWorking(false);
    }
  }

  async function uploadDeliveryFile(kind: "bgm" | "external_audio" | "subtitle", file: File) {
    setIsDialogueWorking(true);
    try {
      await uploadEpisodeDeliveryMedia(project.projectId, episode.episodeId, kind, file);
      setPanelNotice(`${kind === "bgm" ? "BGM" : kind === "subtitle" ? "外部字幕" : "外部整轨音频"}已加入本集交付索引。`);
    } catch (error) {
      setPanelLoadError(error instanceof Error ? error.message : "交付媒体导入失败");
    } finally {
      setIsDialogueWorking(false);
    }
  }

  async function openAgentReview() {
    setIsAgentWorking(true);
    setPanelLoadError("");
    try {
      const [capabilities, runResult] = await Promise.all([loadAgentCapabilities(project.projectId), listAgentRuns(project.projectId)]);
      setAgentCapabilities(capabilities);
      setAgentRuns(runResult.runs);
      const latest = runResult.runs[0];
      setSelectedAgentRun(latest ? await loadAgentRun(project.projectId, latest.stage, latest.runId) : null);
      setIsAgentReviewOpen(true);
    } catch (error) {
      setPanelLoadError(error instanceof Error ? error.message : "Agent 运行记录读取失败");
    } finally {
      setIsAgentWorking(false);
    }
  }

  async function refreshAgentRuns() {
    setIsAgentWorking(true);
    try {
      const runResult = await listAgentRuns(project.projectId);
      setAgentRuns(runResult.runs);
      if (selectedAgentRun) {
        const current = runResult.runs.find((run) => run.runId === selectedAgentRun.runId);
        if (current) setSelectedAgentRun(await loadAgentRun(project.projectId, current.stage, current.runId));
      }
    } catch (error) {
      setPanelLoadError(error instanceof Error ? error.message : "Agent 运行记录刷新失败");
    } finally {
      setIsAgentWorking(false);
    }
  }

  async function selectAgentRun(run: AgentRunRecord) {
    setIsAgentWorking(true);
    try {
      setSelectedAgentRun(await loadAgentRun(project.projectId, run.stage, run.runId));
    } finally {
      setIsAgentWorking(false);
    }
  }

  async function startAgentReview(stage: AgentRunStage, instruction: string) {
    setIsAgentWorking(true);
    try {
      const created = await createAgentRun(project.projectId, { stage, episodeId: episode.episodeId, panelId: stage === "panel-review" ? selectedPanel.panelId : "", instruction });
      setAgentRuns((current) => [created, ...current]);
      setSelectedAgentRun(created);
      setPanelNotice("只读 Agent Run 已启动；完成后仍需人工审阅，不会自动修改正式产物。");
    } catch (error) {
      setPanelLoadError(error instanceof Error ? error.message : "Agent Run 启动失败");
    } finally {
      setIsAgentWorking(false);
    }
  }

  async function setAgentRunReview(run: AgentRunRecord, confirmed: boolean) {
    setIsAgentWorking(true);
    try {
      const reviewed = await reviewAgentRun(project.projectId, run.stage, run.runId, confirmed);
      setSelectedAgentRun((current) => current?.runId === reviewed.runId ? { ...current, ...reviewed } : current);
      setAgentRuns((current) => current.map((item) => item.runId === reviewed.runId ? { ...item, ...reviewed } : item));
    } catch (error) {
      setPanelLoadError(error instanceof Error ? error.message : "Agent Run 审阅状态保存失败");
    } finally {
      setIsAgentWorking(false);
    }
  }

  async function handleGenerateImage(panelId: string) {
    setIsUploadingMedia(true);
    setPanelLoadError("");
    try {
      const result = await generateEpisodePanelImage(project.projectId, episode.episodeId, panelId);
      setPanelData((current) => current ? { ...current, document: result.document } : current);
    } catch (error) {
      setPanelLoadError(error instanceof Error ? error.message : "故事板图片生成失败");
    } finally {
      setIsUploadingMedia(false);
    }
  }
}

function DialogueReviewDialog({
  manifest,
  isWorking,
  onChange,
  onClose,
  onRecompile,
  onSave,
  onUploadAudio,
  onUploadDelivery,
}: {
  manifest: DialogueManifest;
  isWorking: boolean;
  onChange: (manifest: DialogueManifest) => void;
  onClose: () => void;
  onRecompile: () => void;
  onSave: () => void;
  onUploadAudio: (lineId: string, file: File) => void;
  onUploadDelivery: (kind: "bgm" | "external_audio" | "subtitle", file: File) => void;
}) {
  function updateLine(lineId: string, updates: Partial<DialogueLine>) {
    onChange({ ...manifest, lines: manifest.lines.map((line) => line.lineId === lineId ? { ...line, ...updates } : line) });
  }

  return (
    <div className="modal-overlay dialogue-review-overlay" role="dialog" aria-modal="true" aria-label="台词与音频">
      <article className="modal-panel dialogue-review-dialog">
        <div className="modal-title-row">
          <div><strong>台词与音频</strong><span>{manifest.episodeId} · {manifest.lines.length} 条</span></div>
          <div><button onClick={onRecompile} disabled={isWorking}><RefreshCcw size={15} />重新识别</button><button onClick={onSave} disabled={isWorking}><Save size={15} />保存确认</button><button onClick={onClose} aria-label="关闭"><X size={16} /></button></div>
        </div>
        <div className="dialogue-delivery-imports">
          <span>本集可选交付文件</span>
          <label className="panel-file-button">导入 BGM<input type="file" accept="audio/*" disabled={isWorking} onChange={(event) => { const file = event.target.files?.[0]; if (file) onUploadDelivery("bgm", file); event.currentTarget.value = ""; }} /></label>
          <label className="panel-file-button">外部整轨音频<input type="file" accept="audio/*" disabled={isWorking} onChange={(event) => { const file = event.target.files?.[0]; if (file) onUploadDelivery("external_audio", file); event.currentTarget.value = ""; }} /></label>
          <label className="panel-file-button">外部字幕<input type="file" accept=".srt,.ass,.vtt" disabled={isWorking} onChange={(event) => { const file = event.target.files?.[0]; if (file) onUploadDelivery("subtitle", file); event.currentTarget.value = ""; }} /></label>
        </div>
        <div className="dialogue-line-list">
          {manifest.lines.length ? manifest.lines.map((line) => (
            <section className={`dialogue-line-card ${line.confirmed ? "confirmed" : ""}`} key={line.lineId}>
              <label className="dialogue-confirm"><input type="checkbox" checked={line.confirmed} onChange={(event) => updateLine(line.lineId, { confirmed: event.target.checked })} /><span>确认进入交付</span></label>
              <span className="dialogue-panel-id">{line.panelId}</span>
              <label>类型<input value={line.kind} onChange={(event) => updateLine(line.lineId, { kind: event.target.value })} /></label>
              <label>说话人<input value={line.speaker} onChange={(event) => updateLine(line.lineId, { speaker: event.target.value })} placeholder="旁白可留空" /></label>
              <label>音色身份<input value={line.voiceIdentity} onChange={(event) => updateLine(line.lineId, { voiceIdentity: event.target.value })} placeholder="例如：团团音色" /></label>
              <label className="dialogue-text-field">台词<textarea value={line.text} onChange={(event) => updateLine(line.lineId, { text: event.target.value })} /></label>
              <div className="dialogue-audio-row">
                <label>音频版本<select value={line.selectedAudioId} onChange={(event) => updateLine(line.lineId, { selectedAudioId: event.target.value })}><option value="">未选择</option>{line.audioVersions.map((audio) => <option value={audio.audioId} key={audio.audioId}>{audio.filename}</option>)}</select></label>
                <label className="panel-file-button"><Mic2 size={14} />导入单句音频<input type="file" accept="audio/*" disabled={isWorking} onChange={(event) => { const file = event.target.files?.[0]; if (file) onUploadAudio(line.lineId, file); event.currentTarget.value = ""; }} /></label>
                <label>备注<input value={line.note} onChange={(event) => updateLine(line.lineId, { note: event.target.value })} /></label>
              </div>
            </section>
          )) : <div className="empty-state">没有识别到明确标记的台词。</div>}
        </div>
      </article>
    </div>
  );
}

function AgentReviewDialog({ capabilities, runs, selected, episodeId, panelId, isWorking, onClose, onRefresh, onSelect, onCreate, onReview }: { capabilities: AgentRuntimeCapabilities | null; runs: AgentRunRecord[]; selected: AgentRunRecord | null; episodeId: string; panelId: string; isWorking: boolean; onClose: () => void; onRefresh: () => void; onSelect: (run: AgentRunRecord) => void; onCreate: (stage: AgentRunStage, instruction: string) => void; onReview: (run: AgentRunRecord, confirmed: boolean) => void }) {
  const [stage, setStage] = useState<AgentRunStage>("panel-review");
  const [instruction, setInstruction] = useState("");
  return (
    <div className="modal-overlay agent-review-overlay" role="dialog" aria-modal="true" aria-label="Agent 复核">
      <article className="modal-panel agent-review-dialog">
        <div className="modal-title-row"><div><strong>Agent 复核</strong><span>{capabilities ? `${capabilities.version || "本机 Codex CLI"}${capabilities.blockedReason ? ` · ${capabilities.blockedReason}` : " · 本机 Provider 配置已载入"}` : "正在检查本机 Codex CLI"}</span></div><div><button onClick={onRefresh} disabled={isWorking}><RefreshCcw size={15} />刷新</button><button onClick={onClose} aria-label="关闭"><X size={16} /></button></div></div>
        <section className="agent-run-create"><label>复核范围<select value={stage} onChange={(event) => setStage(event.target.value as AgentRunStage)}><option value="panel-review">当前 panel</option><option value="episode-review">当前整集</option><option value="delivery-review">后期交付</option></select></label><label className="wide">本次要求<input value={instruction} onChange={(event) => setInstruction(event.target.value)} placeholder="可留空；只作用于本次 Run" /></label><button className="primary-button" onClick={() => onCreate(stage, instruction)} disabled={isWorking || !capabilities?.runnable}>创建只读 Run</button><small>{stage === "panel-review" ? `${episodeId} · ${panelId}` : episodeId}；输出仅为建议，不自动写入正式真源。</small></section>
        <div className="agent-run-layout">
          <aside className="agent-run-list">{runs.map((run) => <button key={run.runId} className={selected?.runId === run.runId ? "active" : ""} onClick={() => onSelect(run)}><strong>{agentStageLabel(run.stage)}</strong><span>{agentRunStatusLabel(run.status)}</span><small>{new Date(run.createdAt).toLocaleString("zh-CN", { hour12: false })}</small></button>)}{!runs.length && <div className="empty-state">尚无 Agent Run。</div>}</aside>
          <main className="agent-run-detail">{selected ? <>
            <header>
              <div><strong>{selected.runId}</strong><span>{agentRunStatusLabel(selected.status)} · {selected.reviewStatus === "confirmed" ? "人工已阅" : "待人工审阅"}</span></div>
              {selected.status === "completed" && selected.validation?.status === "passed" && <button onClick={() => onReview(selected, selected.reviewStatus !== "confirmed")} disabled={isWorking}>{selected.reviewStatus === "confirmed" ? "撤回已阅" : "标记已阅"}</button>}
            </header>
            {selected.error && <div className="json-error">{selected.error}</div>}
            {selected.validation?.status === "failed" && <div className="json-error">结构校验未通过：{selected.validation.errors.join("；") || "输出不符合约定格式"}</div>}
            <section><h4>摘要</h4><p>{selected.rawOutput?.summary || "任务尚未返回结构化结果。"}</p></section>
            <section><h4>建议</h4>{selected.rawOutput?.suggestions?.length ? selected.rawOutput.suggestions.map((item, index) => <article key={`${item.target}-${index}`}><strong>{item.target}</strong><p>{item.proposal}</p><small>证据：{item.evidence}</small></article>) : <p>暂无建议。</p>}</section>
            <section><h4>风险</h4>{selected.rawOutput?.risks?.length ? <ul>{selected.rawOutput.risks.map((risk, index) => <li key={`${risk}-${index}`}>{risk}</li>)}</ul> : <p>暂无风险项。</p>}</section>
            <section><h4>运行事件</h4><pre>{selected.events.map((event) => `[${event.kind}] ${event.message}`).join("\n") || "暂无事件"}</pre></section>
          </> : <div className="empty-state">选择一个 Run 查看结果。</div>}</main>
        </div>
      </article>
    </div>
  );
}

function agentStageLabel(stage: AgentRunStage) {
  return {
    "series-screenplay": "全集剧本分析",
    "series-assets": "全集资产",
    "series-direction": "全集导演",
    "series-art": "全集美术",
    "series-continuity": "全集场记",
    "panel-review": "Panel 复核",
    "episode-review": "整集复核",
    "delivery-review": "交付复核",
  }[stage];
}

function agentRunStatusLabel(status: AgentRunRecord["status"]) {
  return { queued: "等待执行", running: "执行中", completed: "已完成", execution_failed: "执行失败", cancelled: "已取消" }[status];
}

function PanelEditView({ panel, episodeAssets, onOpenStage, onFieldChange, onSave, onInfer, isSaving, isInferring }: { panel: PanelModel; episodeAssets: EpisodeAssetProjection | null; onOpenStage: (stage: "storyboard" | "video" | "assets" | "script") => void; onFieldChange: (updates: Partial<EpisodePanel>) => void; onSave: () => void; onInfer: () => void; isSaving: boolean; isInferring: boolean }) {
  const assetCount = countEpisodeAssets(episodeAssets);
  return (
    <div className="panel-edit-view">
      <section className="panel-edit-grid">
        <div className="panel-preview-block"><div className="panel-card-title"><strong>分镜图片</strong><select defaultValue="一宫格"><option>一宫格</option><option>四宫格</option></select><button title="上移"><ChevronLeft size={15} /></button><button title="下移"><ChevronRight size={15} /></button></div><div className="panel-image-placeholder"><Image size={34} /><span>{panel.isPlaceholder ? "待生成分镜图" : "暂无选中图片"}</span></div><button className="panel-video-button" onClick={() => onOpenStage("video")}><Play size={15} />生成视频</button></div>
        <div className="panel-prompt-block"><div className="panel-card-title"><strong>Panel 文案</strong><button onClick={onInfer} disabled={isInferring || panel.isPlaceholder}><WandSparkles size={15} />{isInferring ? "推理中" : "统一推理"}</button><button onClick={onSave} disabled={isSaving || panel.isPlaceholder}><Save size={15} />{isSaving ? "保存中" : "保存"}</button></div><textarea value={panel.sourceText || ""} placeholder="等待剧本转换模板生成 panel 文案。" onChange={(event) => onFieldChange({ paperwork: event.target.value })} /><div className="panel-card-actions"><button><FileText size={15} />编辑</button><button onClick={() => onOpenStage("storyboard")}><Sparkles size={15} />分块来源</button><button><Boxes size={15} />详情</button><button><MoreHorizontal size={15} />插件</button></div></div>
        <div className="panel-structured-block"><div className="panel-card-title"><strong>结构字段</strong><button><Expand size={15} /></button></div><StructuredField label="分段" value={panel.title} /><StructuredField label="时间" value="待确认" /><StructuredField label="地点" value="待确认" /><StructuredField label="本集资产" value={episodeAssets ? `${assetCount} 个版本待 panel 匹配` : "待编译"} /><StructuredField label="画面动作" value="待补充" /><StructuredField label="台词" value="按文案识别" /></div>
      </section>
      <section className="panel-story-text-block">
        <div className="panel-card-title"><strong>同源故事板与提示词</strong><button onClick={onInfer} disabled={isInferring || panel.isPlaceholder}><WandSparkles size={15} />统一推理</button><button onClick={() => onOpenStage("assets")}><Boxes size={15} />管理本集资产</button></div>
        <PanelAssetBindingEditor panel={panel} projection={episodeAssets} onChange={onFieldChange} />
        <div className="panel-unified-prompt-grid"><label><span>故事板设计</span><textarea value={panel.storyboardText} onChange={(event) => onFieldChange({ storyboardText: event.target.value })} placeholder="由同一 panel 文案推理镜头、构图、表演与时间安排。" /></label><label><span>图片提示词</span><textarea value={panel.imagePrompt} onChange={(event) => onFieldChange({ imagePrompt: event.target.value })} placeholder="故事板图或关键帧提示词。" /></label><label><span>视频提示词</span><textarea value={panel.videoPrompt} onChange={(event) => onFieldChange({ videoPrompt: event.target.value })} placeholder="连续时间段视频提示词。" /></label></div>
      </section>
    </div>
  );
}

function PanelAssetBindingEditor({ panel, projection, onChange }: { panel: PanelModel; projection: EpisodeAssetProjection | null; onChange: (updates: Partial<EpisodePanel>) => void }) {
  if (!projection) return <div className="panel-asset-binding unavailable"><span>本集正式资产快照尚未编译，不能绑定 panel 资产。</span></div>;
  const rows = assetKindOptions.flatMap((kind) => projection.assets[kind.id].map((asset) => ({ ...asset, kindLabel: kind.label })));
  const sceneScope = panel.sourceSceneId || panel.sceneId;
  const autoRows = rows.filter((asset) => !asset.scopes.length || asset.scopes.includes(sceneScope));
  const activeRows = panel.assetRefMode === "manual" ? rows.filter((asset) => panel.assetRefs.some((ref) => panelAssetRefMatches(ref, asset.kind, asset.assetId, asset.versionId, asset.displayName))) : autoRows;
  const activeKeys = new Set(activeRows.map((asset) => episodeAssetKey(asset.kind, asset.assetId, asset.versionId)));

  function setManualAsset(kind: string, assetId: string, versionId: string, enabled: boolean) {
    const nextKeys = new Set(activeKeys);
    const key = episodeAssetKey(kind, assetId, versionId);
    if (enabled) nextKeys.add(key); else nextKeys.delete(key);
    const nextRefs = rows.filter((asset) => nextKeys.has(episodeAssetKey(asset.kind, asset.assetId, asset.versionId))).map((asset) => ({ kind: asset.kind, assetId: asset.assetId, versionId: asset.versionId, displayName: asset.displayName }));
    onChange({ assetRefMode: "manual", assetRefs: nextRefs });
  }

  return <details className="panel-asset-binding">
    <summary><span>当前 panel 正式资产</span><strong>{activeRows.length}</strong><em>{panel.assetRefMode === "manual" ? "人工指定" : `按 ${sceneScope || "本场"} 自动继承`}</em></summary>
    <div className="panel-asset-binding-toolbar"><span>勾选只影响当前 panel；保存 panel 后生效。</span>{panel.assetRefMode === "manual" && <button onClick={() => onChange({ assetRefMode: "auto", assetRefs: [] })}>恢复按场自动</button>}</div>
    <div className="panel-asset-binding-grid">{rows.map((asset) => {
      const key = episodeAssetKey(asset.kind, asset.assetId, asset.versionId);
      const checked = activeKeys.has(key);
      const inScene = !asset.scopes.length || asset.scopes.includes(sceneScope);
      return <label className={checked ? "active" : ""} key={key}><input type="checkbox" checked={checked} onChange={(event) => setManualAsset(asset.kind, asset.assetId, asset.versionId, event.target.checked)} />{asset.referenceImage ? <img src={toBackendAssetImageUrl(asset.referenceImage)} alt={asset.displayName} /> : <Boxes size={18} />}<span><strong>{asset.displayName}</strong><small>{asset.kindLabel} · {asset.versionName}{inScene ? " · 本场" : ""}</small></span></label>;
    })}</div>
    {!rows.length && <div className="empty-state compact">本集资产快照为空。</div>}
  </details>;
}

function episodeAssetKey(kind: string, assetId: string, versionId: string) {
  return `${kind}:${assetId}:${versionId}`;
}

function panelAssetRefMatches(ref: Record<string, string>, kind: string, assetId: string, versionId: string, displayName: string) {
  const refKind = String(ref.kind || "");
  const refAsset = String(ref.assetId || ref.asset_id || ref.id || ref.displayName || ref.display_name || "");
  const refVersion = String(ref.versionId || ref.version_id || "");
  return (!refKind || refKind === kind) && (refAsset === assetId || refAsset === versionId || refAsset === displayName) && (!refVersion || refVersion === versionId);
}

function PanelAssemblyView({ projectId, panel, episodeAssets, onOpenStage, onUpload, onUpdateMedia, onGenerateImage, onNotice, isUploading }: { projectId: string; panel: PanelModel; episodeAssets: EpisodeAssetProjection | null; onOpenStage: (stage: "storyboard" | "video" | "assets" | "script") => void; onUpload: (kind: "image" | "video" | "audio", file: File) => void; onUpdateMedia: (mediaId: string, label: string, note: string) => void; onGenerateImage: () => void; onNotice: (message: string) => void; isUploading: boolean }) {
  const [selectedImageId, setSelectedImageId] = useState("");
  const [selectedVideoId, setSelectedVideoId] = useState("");
  const [imageMenu, setImageMenu] = useState<{ x: number; y: number } | null>(null);
  const imageInputRef = useRef<HTMLInputElement>(null);
  const images = panel.media.images;
  const videos = panel.media.videos;
  const selectedImage = images.find((item) => item.mediaId === selectedImageId) ?? images[images.length - 1];
  const selectedVideo = videos.find((item) => item.mediaId === selectedVideoId) ?? videos[videos.length - 1];
  useEffect(() => { setSelectedImageId(""); setSelectedVideoId(""); setImageMenu(null); }, [panel.panelId]);
  useEffect(() => {
    if (!imageMenu) return;
    const close = () => setImageMenu(null);
    window.addEventListener("click", close);
    return () => window.removeEventListener("click", close);
  }, [imageMenu]);

  async function copySelectedImage() {
    if (!selectedImage) return;
    try {
      const response = await fetch(panelMediaUrl(projectId, selectedImage.path));
      if (!response.ok) throw new Error("图片读取失败");
      const blob = await response.blob();
      if (!navigator.clipboard?.write || typeof ClipboardItem === "undefined") throw new Error("当前浏览器不支持复制图片");
      const clipboardBlob = blob.type === "image/png" ? blob : await convertImageBlobToPng(blob);
      await navigator.clipboard.write([new ClipboardItem({ "image/png": clipboardBlob })]);
      onNotice("当前故事板图片已复制到剪贴板。");
    } catch (error) {
      onNotice(error instanceof Error ? error.message : "图片复制失败");
    } finally {
      setImageMenu(null);
    }
  }

  async function exportSelectedImage() {
    if (!selectedImage) return;
    try {
      const response = await fetch(panelMediaUrl(projectId, selectedImage.path));
      if (!response.ok) throw new Error("图片读取失败");
      const blobUrl = URL.createObjectURL(await response.blob());
      const anchor = document.createElement("a");
      anchor.href = blobUrl;
      anchor.download = selectedImage.filename || `${panel.panelId}.png`;
      anchor.click();
      URL.revokeObjectURL(blobUrl);
      onNotice("故事板图片已导出。");
    } catch (error) {
      onNotice(error instanceof Error ? error.message : "图片导出失败");
    } finally {
      setImageMenu(null);
    }
  }
  return (
    <div className="panel-assembly-view">
      <section className="panel-assembly-top">
        <div className="panel-assembly-preview"><div className="panel-card-title"><strong>分镜图片</strong><span>{images.length} 个版本 · 可粘贴</span></div>{selectedImage ? <div className="panel-media-preview" onContextMenu={(event) => { event.preventDefault(); setImageMenu({ x: event.clientX, y: event.clientY }); }}><img src={panelMediaUrl(projectId, selectedImage.path)} alt={selectedImage.label} /></div> : <div className="panel-image-placeholder large"><Image size={38} /><span>{panel.isPlaceholder ? "待生成分镜图" : "暂无图片，可直接粘贴或导入"}</span></div>}<div className="panel-media-tabs">{images.map((item) => <button key={item.mediaId} className={selectedImage?.mediaId === item.mediaId ? "active" : ""} onClick={() => setSelectedImageId(item.mediaId)}>{item.label}</button>)}</div>{selectedImage && <MediaMetaEditor item={selectedImage} disabled={isUploading} onSave={onUpdateMedia} />}{imageMenu && selectedImage && <div className="panel-media-context-menu" style={{ left: imageMenu.x, top: imageMenu.y }} onClick={(event) => event.stopPropagation()}><button onClick={() => void copySelectedImage()}>复制图片</button><button onClick={() => void exportSelectedImage()}>导出图片</button><button onClick={() => { setImageMenu(null); imageInputRef.current?.click(); }}>导入新版本</button></div>}<input ref={imageInputRef} className="panel-hidden-file-input" type="file" accept="image/*" onChange={(event) => { const file = event.target.files?.[0]; if (file) onUpload("image", file); event.currentTarget.value = ""; }} /></div>
        <div className="panel-asset-preview"><div className="panel-card-title"><strong>视频历史</strong><span>{videos.length} 个版本</span></div>{selectedVideo ? <div className="panel-video-placeholder"><video src={panelMediaUrl(projectId, selectedVideo.path)} controls /></div> : <div className="panel-video-placeholder"><Film size={34} /><span>暂无视频版本</span></div>}<div className="panel-media-tabs">{videos.map((item) => <button key={item.mediaId} className={selectedVideo?.mediaId === item.mediaId ? "active" : ""} onClick={() => setSelectedVideoId(item.mediaId)}>{item.label}</button>)}</div>{selectedVideo && <MediaMetaEditor item={selectedVideo} disabled={isUploading} onSave={onUpdateMedia} />}</div>
        <div className="panel-frame-slots"><div className="panel-card-title"><strong>首尾帧</strong><span>可选</span></div><div><FrameSlot label="首帧" /><FrameSlot label="尾帧" /></div></div>
        <div className="panel-reference-items"><div className="panel-card-title"><strong>本集候选资产</strong><button onClick={() => onOpenStage("assets")}><Boxes size={15} />管理</button></div><EpisodeAssetReferences projection={episodeAssets} compact /><div className="reference-thumb-grid"><ReferenceThumb label="语音" icon={<Mic2 size={17} />} /></div></div>
      </section>
      <section className="panel-assembly-generate"><strong>生成与版本</strong><label>批量<select defaultValue="1"><option>1</option><option>2</option><option>4</option></select></label><label>时长<select defaultValue={String(panel.estimatedSeconds || 5)}><option>5</option><option>8</option><option>10</option><option>15</option></select></label><button onClick={onGenerateImage} disabled={isUploading || panel.isPlaceholder || !panel.imagePrompt}><Sparkles size={15} />生成故事板图</button><label className="panel-file-button"><Image size={15} />导入图片<input type="file" accept="image/*" disabled={isUploading || panel.isPlaceholder} onChange={(event) => { const file = event.target.files?.[0]; if (file) onUpload("image", file); event.currentTarget.value = ""; }} /></label><label className="panel-file-button"><Film size={15} />导入视频<input type="file" accept="video/*" disabled={isUploading || panel.isPlaceholder} onChange={(event) => { const file = event.target.files?.[0]; if (file) onUpload("video", file); event.currentTarget.value = ""; }} /></label><label className="panel-file-button"><Mic2 size={15} />导入音频<input type="file" accept="audio/*" disabled={isUploading || panel.isPlaceholder} onChange={(event) => { const file = event.target.files?.[0]; if (file) onUpload("audio", file); event.currentTarget.value = ""; }} /></label><button className="primary-button" onClick={() => onOpenStage("video")}><Film size={16} />生成视频</button></section>
      <section className="panel-assembly-bottom"><div className="panel-assembly-prompt"><div className="panel-card-title"><strong>提示词</strong><button><Sparkles size={15} />编辑提示词</button></div><pre>{panel.videoPrompt || "当前 panel 尚未生成视频提示词。"}</pre></div><div className="panel-assembly-assets"><div className="panel-card-title"><strong>本集正式资产快照</strong><button onClick={() => onOpenStage("assets")}><Boxes size={15} />管理资产</button></div><EpisodeAssetReferences projection={episodeAssets} /></div></section>
    </div>
  );
}

function MediaMetaEditor({ item, disabled, onSave }: { item: PanelMediaItem; disabled: boolean; onSave: (mediaId: string, label: string, note: string) => void }) {
  const [label, setLabel] = useState(item.label);
  const [note, setNote] = useState(item.note);
  useEffect(() => { setLabel(item.label); setNote(item.note); }, [item.label, item.mediaId, item.note]);
  const changed = label.trim() !== item.label || note.trim() !== item.note;
  return <div className="panel-media-meta"><input value={label} onChange={(event) => setLabel(event.target.value)} placeholder="版本名称" /><input value={note} onChange={(event) => setNote(event.target.value)} placeholder="给后期的备注或标签" /><button onClick={() => onSave(item.mediaId, label, note)} disabled={disabled || !changed}>保存</button></div>;
}

async function convertImageBlobToPng(blob: Blob) {
  const bitmap = await createImageBitmap(blob);
  try {
    const canvas = document.createElement("canvas");
    canvas.width = bitmap.width;
    canvas.height = bitmap.height;
    const context = canvas.getContext("2d");
    if (!context) throw new Error("当前浏览器无法转换图片");
    context.drawImage(bitmap, 0, 0);
    return await new Promise<Blob>((resolve, reject) => canvas.toBlob((value) => value ? resolve(value) : reject(new Error("图片转换失败")), "image/png"));
  } finally {
    bitmap.close();
  }
}

function StructuredField({ label, value }: { label: string; value: string }) { return <div className="structured-field"><span>{label}</span><strong>{value}</strong><button><Play size={13} /></button></div>; }
function FrameSlot({ label }: { label: string }) { return <div className="frame-slot"><span>{label}</span><strong>＋</strong></div>; }
function ReferenceThumb({ label, icon }: { label: string; icon?: ReactNode }) { return <div className="reference-thumb">{icon ?? <Image size={17} />}<small>{label}</small></div>; }

function EpisodeAssetReferences({ projection, compact = false }: { projection: EpisodeAssetProjection | null; compact?: boolean }) {
  if (!projection) return <div className="episode-assets-unavailable">尚未编译本集资产</div>;
  const rows = assetKindOptions.flatMap((kind) => projection.assets[kind.id].map((asset) => ({ ...asset, kindLabel: kind.label })));
  if (!rows.length) return <div className="episode-assets-unavailable">本集正式快照没有资产</div>;
  const visible = compact ? rows.slice(0, 6) : rows;
  return <div className="episode-asset-reference-grid">{visible.map((asset) => <div className="reference-thumb" key={`${asset.kind}-${asset.assetId}-${asset.versionId}`} title={`${asset.kindLabel} · ${asset.displayName} · ${asset.versionName}`}>{asset.referenceImage ? <img src={toBackendAssetImageUrl(asset.referenceImage)} alt={asset.displayName} /> : <Boxes size={17} />}<small>{asset.displayName}</small><span>{asset.versionName}</span></div>)}{compact && rows.length > visible.length && <div className="reference-thumb more"><strong>+{rows.length - visible.length}</strong><small>更多资产</small></div>}</div>;
}

function countEpisodeAssets(projection: EpisodeAssetProjection | null) {
  if (!projection) return 0;
  return assetKindOptions.reduce((sum, kind) => sum + projection.assets[kind.id].length, 0);
}

function buildPanels(episode: EpisodeResult, workflow: StoryWorkflowState | null, panelData: EpisodePanelsSlice | null): PanelModel[] {
  if (panelData?.document?.panels.length) {
    return panelData.document.panels.map((panel) => ({ panelId: panel.panelId, title: `${panel.sourceSceneId || panel.sceneId} · ${panel.sourceBlockId}`, sourceText: panel.paperwork, storyboardText: panel.storyboardText, imagePrompt: panel.imagePrompt, videoPrompt: panel.videoPrompt, estimatedSeconds: panel.estimatedSeconds, sceneId: panel.sceneId, sourceSceneId: panel.sourceSceneId || panel.sceneId, assetRefMode: panel.assetRefMode || ((panel.assetRefs ?? []).length ? "manual" : "auto"), assetRefs: panel.assetRefs ?? [], media: panel.media }));
  }
  if (episode.shots.length) {
    return episode.shots.map((shot, index) => {
      const row = shot && typeof shot === "object" ? shot as Record<string, unknown> : {};
      return { panelId: String(row.panel_id ?? row.block_id ?? `P${String(index + 1).padStart(2, "0")}`), title: String(row.title ?? row.scene_id ?? `分段${String(index + 1).padStart(2, "0")}`), sourceText: String(row.paperwork ?? row.source_text ?? row.content ?? row.text ?? ""), storyboardText: String(row.storyboard_text ?? ""), imagePrompt: String(row.image_prompt ?? ""), videoPrompt: String(row.video_prompt ?? row.prompt ?? ""), sceneId: String(row.scene_id ?? ""), sourceSceneId: String(row.source_scene_id ?? row.scene_id ?? ""), assetRefMode: "auto", assetRefs: [], media: { images: [], videos: [], audio: [] } };
    });
  }
  const sceneCount = workflow?.episodes.find((item) => item.episodeId === episode.episodeId)?.scenes.length ?? 0;
  return [{ panelId: "PENDING", title: sceneCount ? `待编译 · ${sceneCount} 个场次` : "待编译 panel", sourceText: "", storyboardText: "", imagePrompt: "", videoPrompt: "", sceneId: "", sourceSceneId: "", assetRefMode: "auto", assetRefs: [], media: { images: [], videos: [], audio: [] }, isPlaceholder: true }];
}
