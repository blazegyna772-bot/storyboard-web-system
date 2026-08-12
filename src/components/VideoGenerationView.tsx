import { useEffect, useMemo, useState } from "react";
import { Film, Image, Play, RefreshCcw, Save, Sparkles, Upload } from "lucide-react";
import { loadAssetProductionSlice, type EpisodeAssetProjection } from "../lib/assetProductionApi";
import {
  generateEpisodePanelImage,
  generateEpisodePanelPrompts,
  loadEpisodePanels,
  panelMediaUrl,
  saveEpisodePanels,
  uploadEpisodePanelMedia,
  type EpisodePanel,
  type EpisodePanelsSlice,
} from "../lib/episodePanelsApi";
import type { StoryWorkflowState } from "../lib/storyWorkflowApi";
import { attachPanelVideoTaskResult, createPanelVideoTask, listVideoProviders, loadPanelVideoTasks, refreshPanelVideoTask, retryPanelVideoTask, type PanelVideoTask, type PanelVideoTaskDocument } from "../lib/videoGenerationApi";
import { AssetLibrarySection, AssetThumbGrid, type VideoAssetThumb } from "./VideoAssetLibrary";

export function VideoGenerationView({
  projectId,
  state,
  selectedEpisodeId,
  onSelectEpisode,
  selectedSceneId,
  onSelectScene,
}: {
  projectId: string;
  state: StoryWorkflowState | null;
  selectedEpisodeId: string;
  onSelectEpisode: (episodeId: string) => void;
  selectedSceneId: string;
  onSelectScene: (sceneId: string) => void;
}) {
  const [panelSlice, setPanelSlice] = useState<EpisodePanelsSlice | null>(null);
  const [episodeAssets, setEpisodeAssets] = useState<EpisodeAssetProjection | null>(null);
  const [selectedPanelId, setSelectedPanelId] = useState("");
  const [promptDraft, setPromptDraft] = useState("");
  const [durationSeconds, setDurationSeconds] = useState(5);
  const [batchSize, setBatchSize] = useState(1);
  const [selectedVideoIndex, setSelectedVideoIndex] = useState(0);
  const [isLoading, setIsLoading] = useState(false);
  const [workingLabel, setWorkingLabel] = useState("");
  const [message, setMessage] = useState("");
  const [videoTasks, setVideoTasks] = useState<PanelVideoTaskDocument | null>(null);
  const [videoProviders, setVideoProviders] = useState<Array<{ id: string; name: string }>>([]);
  const [selectedProvider, setSelectedProvider] = useState("manual");

  const episodes = state?.episodes ?? [];
  const document = panelSlice?.document ?? null;
  const sceneIds = useMemo(() => {
    const ids = new Set((document?.panels ?? []).map((panel) => panel.sceneId).filter(Boolean));
    if (!ids.size) {
      const episode = episodes.find((item) => item.episodeId === selectedEpisodeId);
      for (const scene of episode?.scenes ?? []) ids.add(scene.sceneId);
    }
    return [...ids];
  }, [document, episodes, selectedEpisodeId]);
  const visiblePanels = useMemo(
    () => (document?.panels ?? []).filter((panel) => !selectedSceneId || panel.sceneId === selectedSceneId),
    [document, selectedSceneId],
  );
  const selectedPanel = visiblePanels.find((panel) => panel.panelId === selectedPanelId) ?? visiblePanels[0] ?? null;
  const videos = selectedPanel?.media.videos ?? [];
  const selectedVideo = videos[selectedVideoIndex] ?? videos[0] ?? null;
  const allAssetThumbs = useMemo(() => buildEpisodeAssetThumbs(episodeAssets), [episodeAssets]);
  const anchoredAssetThumbs = useMemo(
    () => filterPanelAssets(selectedPanel, allAssetThumbs),
    [selectedPanel, allAssetThumbs],
  );
  const selectedPanelTasks = useMemo(
    () => (videoTasks?.tasks ?? []).filter((task) => task.panelId === selectedPanel?.panelId).sort((left, right) => right.createdAt.localeCompare(left.createdAt)),
    [videoTasks, selectedPanel?.panelId],
  );
  const latestVideoTask = selectedPanelTasks[0] ?? null;

  async function refresh() {
    if (!projectId || !selectedEpisodeId) return;
    setIsLoading(true);
    try {
      const [panels, assets, tasks, providers] = await Promise.all([
        loadEpisodePanels(projectId, selectedEpisodeId),
        loadAssetProductionSlice(projectId, selectedEpisodeId),
        loadPanelVideoTasks(projectId, selectedEpisodeId),
        listVideoProviders(projectId),
      ]);
      setPanelSlice(panels);
      setEpisodeAssets(assets.snapshotProjection);
      setVideoTasks(tasks);
      setVideoProviders(providers.providers);
      if (!providers.providers.some((provider) => provider.id === selectedProvider)) setSelectedProvider(providers.providers[0]?.id ?? "manual");
      setMessage("");
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "读取本集生产数据失败");
    } finally {
      setIsLoading(false);
    }
  }

  useEffect(() => {
    void refresh();
  }, [projectId, selectedEpisodeId]);

  useEffect(() => {
    if (!sceneIds.length) return;
    if (!sceneIds.includes(selectedSceneId)) onSelectScene(sceneIds[0]);
  }, [sceneIds, selectedSceneId, onSelectScene]);

  useEffect(() => {
    if (!visiblePanels.length) {
      setSelectedPanelId("");
      return;
    }
    if (!visiblePanels.some((panel) => panel.panelId === selectedPanelId)) {
      setSelectedPanelId(visiblePanels[0].panelId);
    }
  }, [visiblePanels, selectedPanelId]);

  useEffect(() => {
    setPromptDraft(selectedPanel?.videoPrompt ?? "");
    setDurationSeconds(selectedPanel?.estimatedSeconds || 5);
    setSelectedVideoIndex(0);
  }, [selectedPanel?.panelId, selectedPanel?.videoPrompt, selectedPanel?.estimatedSeconds]);

  function handleEpisodeChange(episodeId: string) {
    onSelectEpisode(episodeId);
    const firstScene = episodes.find((episode) => episode.episodeId === episodeId)?.scenes[0]?.sceneId;
    if (firstScene) onSelectScene(firstScene);
  }

  async function savePrompt() {
    if (!document || !selectedPanel) return;
    setWorkingLabel("保存提示词");
    try {
      const panels = document.panels.map((panel) => panel.panelId === selectedPanel.panelId
        ? { ...panel, videoPrompt: promptDraft, estimatedSeconds: durationSeconds }
        : panel);
      const updated = await saveEpisodePanels(projectId, selectedEpisodeId, panels);
      setPanelSlice((current) => current ? { ...current, document: updated } : current);
      setMessage("当前 panel 的视频提示词和时长已保存。");
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "保存失败");
    } finally {
      setWorkingLabel("");
    }
  }

  async function inferPrompt() {
    if (!selectedPanel) return;
    setWorkingLabel("统一推理");
    try {
      const updated = await generateEpisodePanelPrompts(projectId, selectedEpisodeId, [selectedPanel.panelId]);
      setPanelSlice((current) => current ? { ...current, document: updated } : current);
      setMessage("故事板、图片提示词和视频提示词已由同一次推理更新。");
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "统一推理失败");
    } finally {
      setWorkingLabel("");
    }
  }

  async function generateStoryboardImages() {
    if (!selectedPanel) return;
    setWorkingLabel("生成故事板图");
    try {
      let latest = document;
      for (let index = 0; index < batchSize; index += 1) {
        const result = await generateEpisodePanelImage(projectId, selectedEpisodeId, selectedPanel.panelId);
        latest = result.document;
      }
      if (latest) setPanelSlice((current) => current ? { ...current, document: latest } : current);
      setMessage(`已生成并归档 ${batchSize} 轮故事板图。`);
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "故事板图生成失败");
    } finally {
      setWorkingLabel("");
    }
  }

  async function importVideo(file: File) {
    if (!selectedPanel) return;
    setWorkingLabel("导入视频");
    try {
      const result = await uploadEpisodePanelMedia(projectId, selectedEpisodeId, selectedPanel.panelId, "video", file);
      setPanelSlice((current) => current ? { ...current, document: result.document } : current);
      if (latestVideoTask?.status === "awaiting_external") {
        const attached = await attachPanelVideoTaskResult(projectId, selectedEpisodeId, latestVideoTask.taskId, result.item.mediaId);
        setVideoTasks(attached.document);
        setMessage("外部视频已追加到历史版本，并完成当前视频任务。");
      } else {
        setMessage("视频已追加到当前 panel 的历史版本中。");
      }
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "视频导入失败");
    } finally {
      setWorkingLabel("");
    }
  }

  async function createVideoTask() {
    if (!selectedPanel) return;
    setWorkingLabel("提交视频任务");
    try {
      const result = await createPanelVideoTask(projectId, selectedEpisodeId, selectedPanel.panelId, durationSeconds, selectedProvider);
      setVideoTasks(result.document);
      setMessage(result.task.message || "视频任务已创建。");
      if (result.task.status === "completed") await refresh();
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "视频任务创建失败");
    } finally {
      setWorkingLabel("");
    }
  }

  async function refreshVideoTask(task: PanelVideoTask) {
    setWorkingLabel("刷新视频任务");
    try {
      const result = await refreshPanelVideoTask(projectId, selectedEpisodeId, task.taskId);
      setVideoTasks(result.document);
      setMessage(result.task.error || result.task.message);
      if (result.task.status === "completed") await refresh();
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "刷新任务失败");
    } finally {
      setWorkingLabel("");
    }
  }

  async function retryVideoTask(task: PanelVideoTask) {
    setWorkingLabel("重试视频任务");
    try {
      const result = await retryPanelVideoTask(projectId, selectedEpisodeId, task.taskId);
      setVideoTasks(result.document);
      setMessage(result.task.error || result.task.message);
      if (result.task.status === "completed") await refresh();
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "重试任务失败");
    } finally {
      setWorkingLabel("");
    }
  }

  return (
    <section className="page-stack video-workspace-page">
      <div className="video-selection-bar">
        <div className="video-select-controls">
          <strong>视频生成</strong>
          <label className="video-episode-select">
            集
            <select value={selectedEpisodeId} onChange={(event) => handleEpisodeChange(event.target.value)}>
              {(episodes.length ? episodes : [{ episodeId: selectedEpisodeId || "EP01", title: "EP01", scenes: [] }]).map((episode) => (
                <option value={episode.episodeId} key={episode.episodeId}>{episode.episodeId}</option>
              ))}
            </select>
          </label>
          <div className="video-scene-tabs">
            {sceneIds.map((sceneId) => (
              <button key={sceneId} className={sceneId === selectedSceneId ? "active" : ""} onClick={() => onSelectScene(sceneId)}>{sceneId}</button>
            ))}
          </div>
        </div>
        <div className="video-select-actions">
          <span>{document ? `正式 panel · ${document.panels.length}` : "尚未编译正式 panel"}</span>
          <button onClick={() => void refresh()} disabled={isLoading || Boolean(workingLabel)}><RefreshCcw size={16} />刷新</button>
        </div>
      </div>

      {message && <div className={message.includes("失败") || message.includes("未") ? "json-error" : "status-note"}>{message}</div>}

      <div className="video-production-layout">
        <aside className="video-group-list">
          <div className="video-group-list-title"><strong>Panel</strong><span>{visiblePanels.length}</span></div>
          {visiblePanels.length ? visiblePanels.map((panel) => (
            <button key={panel.panelId} className={selectedPanel?.panelId === panel.panelId ? "active" : ""} onClick={() => setSelectedPanelId(panel.panelId)}>
              <strong>{panel.panelId}</strong>
              <span>{panel.estimatedSeconds}秒</span>
              <small>{panel.paperwork}</small>
              <em className={`story-node-status ${panel.videoPrompt ? "done" : "idle"}`}>{panel.videoPrompt ? "提示词已就绪" : "待推理"}</em>
            </button>
          )) : <div className="empty-state compact">{isLoading ? "读取 panel…" : "本场暂无正式 panel。请先在单集工作台编译。"}</div>}
        </aside>

        <section className="video-group-detail">
          {selectedPanel ? (
            <>
              <div className="video-main-grid">
                <section className="video-stage-panel">
                  <div className="video-panel-title"><strong>历史视频</strong><span>{videos.length ? `${selectedVideoIndex + 1}/${videos.length}` : "0/0"}</span></div>
                  <div className="video-preview-box">
                    {selectedVideo ? <video src={panelMediaUrl(projectId, selectedVideo.path)} controls /> : <span>当前 panel 暂无视频</span>}
                  </div>
                  <div className="video-version-tabs">
                    {videos.length ? videos.map((item, index) => (
                      <button key={item.mediaId} className={index === selectedVideoIndex ? "active" : ""} onClick={() => setSelectedVideoIndex(index)}>{item.label}</button>
                    )) : <button disabled>暂无版本</button>}
                  </div>
                </section>

                <section className="video-stage-panel">
                  <div className="video-panel-title"><strong>当前 panel 参考资产</strong><span>{anchoredAssetThumbs.length}</span></div>
                  <AssetThumbGrid assets={anchoredAssetThumbs} emptyText="当前 panel 尚未绑定正式资产。" />
                </section>
              </div>

              <div className="video-work-bottom">
                <section className="video-left-stack">
                  <div className="video-generate-controls">
                    <div className="video-panel-title"><strong>生成装配</strong><span>{workingLabel || selectedPanel.panelId}</span></div>
                    <div className="video-generate-toolbar">
                      <div className="video-toolbar-left">
                        <button onClick={() => void inferPrompt()} disabled={Boolean(workingLabel)}><Sparkles size={15} />统一推理</button>
                        <button onClick={() => void generateStoryboardImages()} disabled={Boolean(workingLabel) || !selectedPanel.imagePrompt}><Image size={15} />生成故事板图</button>
                      </div>
                      <div className="video-toolbar-right">
                        <label>图片轮数<select value={batchSize} onChange={(event) => setBatchSize(Number(event.target.value) || 1)}><option>1</option><option>2</option><option>4</option></select></label>
                        <label>时长<select value={durationSeconds} onChange={(event) => setDurationSeconds(Number(event.target.value) || 5)}>{[5, 8, 10, 15].map((seconds) => <option value={seconds} key={seconds}>{seconds}</option>)}</select></label>
                        <label>视频方式<select value={selectedProvider} onChange={(event) => setSelectedProvider(event.target.value)}>{videoProviders.map((provider) => <option value={provider.id} key={provider.id}>{provider.name}</option>)}</select></label>
                        <label className="panel-file-button"><Upload size={15} />导入历史视频<input type="file" accept="video/*" disabled={Boolean(workingLabel)} onChange={(event) => { const file = event.target.files?.[0]; if (file) void importVideo(file); event.currentTarget.value = ""; }} /></label>
                        <button className="primary-button" onClick={() => void createVideoTask()} disabled={Boolean(workingLabel) || !selectedPanel.videoPrompt}><Play size={15} />{selectedProvider === "manual" ? "创建外部任务" : "生成视频"}</button>
                      </div>
                    </div>
                    {latestVideoTask && <div className={`video-task-strip ${latestVideoTask.status}`}><span>最近任务：{videoTaskStatusLabel(latestVideoTask.status)} · 第 {latestVideoTask.attempt} 次</span><small>{latestVideoTask.error || latestVideoTask.message}</small>{["submitted", "processing"].includes(latestVideoTask.status) && <button onClick={() => void refreshVideoTask(latestVideoTask)} disabled={Boolean(workingLabel)}>刷新状态</button>}{latestVideoTask.status === "failed" && <button onClick={() => void retryVideoTask(latestVideoTask)} disabled={Boolean(workingLabel)}>重试</button>}{latestVideoTask.status === "awaiting_external" && <em>生成完成后用“导入历史视频”归档</em>}</div>}
                  </div>

                  <div className="video-group-editor">
                    <div className="video-group-editor-title"><strong>视频提示词</strong><div><button onClick={() => void savePrompt()} disabled={Boolean(workingLabel)}><Save size={15} />保存</button></div></div>
                    <textarea value={promptDraft} onChange={(event) => setPromptDraft(event.target.value)} spellCheck={false} placeholder="由正式 panel 文案、本集上下文和资产约束生成。" />
                    <details className="video-panel-source"><summary>查看同源剧本块与故事板设计</summary><strong>剧本块</strong><p>{selectedPanel.paperwork}</p><strong>故事板设计</strong><p>{selectedPanel.storyboardText || "尚未生成"}</p><strong>图片提示词</strong><p>{selectedPanel.imagePrompt || "尚未生成"}</p></details>
                  </div>
                </section>

                <section className="video-asset-library">
                  <div className="video-panel-title"><strong>本集正式资产快照</strong><span>{allAssetThumbs.length}</span></div>
                  <div>
                    <AssetLibrarySection title="角色" assets={allAssetThumbs.filter((asset) => asset.kind === "characters")} />
                    <AssetLibrarySection title="场景" assets={allAssetThumbs.filter((asset) => asset.kind === "scenes")} />
                    <AssetLibrarySection title="道具" assets={allAssetThumbs.filter((asset) => asset.kind === "props")} />
                  </div>
                </section>
              </div>
            </>
          ) : <div className="empty-state"><Film size={28} />请先在单集工作台编译正式 panel。</div>}
        </section>
      </div>
    </section>
  );
}

function videoTaskStatusLabel(status: PanelVideoTask["status"]) {
  return {
    submitting: "正在提交",
    submitted: "已提交",
    processing: "生成中",
    awaiting_external: "等待外部结果",
    completed: "已完成",
    failed: "失败",
  }[status];
}

function buildEpisodeAssetThumbs(projection: EpisodeAssetProjection | null): VideoAssetThumb[] {
  if (!projection) return [];
  return (["characters", "scenes", "props"] as const).flatMap((kind) =>
    projection.assets[kind].map((asset) => ({
      kind,
      id: asset.assetId,
      name: asset.displayName || asset.name || asset.assetId,
      imageUrl: asset.referenceImage,
    })),
  );
}

function filterPanelAssets(panel: EpisodePanel | null, assets: VideoAssetThumb[]) {
  if (!panel) return [];
  const refs = new Set<string>();
  for (const ref of panel.assetRefs ?? []) {
    for (const key of ["assetId", "asset_id", "id", "name", "displayName", "display_name"]) {
      const value = String(ref[key] ?? "").trim();
      if (value) refs.add(value);
    }
  }
  return assets.filter((asset) => refs.has(asset.id) || refs.has(asset.name));
}
