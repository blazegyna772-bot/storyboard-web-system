import { useEffect, useMemo, useState } from "react";
import { AlertTriangle, CheckCircle2, Download, FileText, Film, FolderOutput, PackageCheck, RefreshCcw } from "lucide-react";
import {
  loadDeploymentPreview,
  type DeploymentEpisode,
  type DeploymentPreview,
} from "../lib/deploymentPreviewApi";
import { previewJianyingExport, runJianyingExport, type JianyingExportPreview, type JianyingExportResult } from "../lib/jianyingExportApi";

const assetLabels = { characters: "人物", scenes: "场景", props: "道具" } as const;

export function DeploymentPreviewView({ projectId }: { projectId: string }) {
  const [preview, setPreview] = useState<DeploymentPreview | null>(null);
  const [selectedEpisodeId, setSelectedEpisodeId] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [jianyingRoot, setJianyingRoot] = useState(() => localStorage.getItem("jianying-export-root") ?? "");
  const [jianyingName, setJianyingName] = useState("");
  const [jianyingPreview, setJianyingPreview] = useState<JianyingExportPreview | null>(null);
  const [jianyingResult, setJianyingResult] = useState<JianyingExportResult | null>(null);
  const [jianyingError, setJianyingError] = useState("");
  const [jianyingLoading, setJianyingLoading] = useState(false);

  async function refresh() {
    if (!projectId) return;
    setLoading(true);
    setError("");
    try {
      const next = await loadDeploymentPreview(projectId);
      setPreview(next);
      setSelectedEpisodeId((current) =>
        next.episodes.some((episode) => episode.episodeId === current)
          ? current
          : next.episodes[0]?.episodeId ?? "",
      );
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "逐集部署预览读取失败");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void refresh();
  }, [projectId]);

  const episode = useMemo(
    () => preview?.episodes.find((item) => item.episodeId === selectedEpisodeId) ?? preview?.episodes[0] ?? null,
    [preview, selectedEpisodeId],
  );

  useEffect(() => {
    if (!episode) return;
    setJianyingName(`${preview?.project.name || "动画项目"}-${episode.episodeId}`);
    setJianyingPreview(null);
    setJianyingResult(null);
    setJianyingError("");
  }, [episode?.episodeId, preview?.project.name]);

  function downloadPreview() {
    if (!preview) return;
    const blob = new Blob([JSON.stringify(preview, null, 2)], { type: "application/json;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = `${preview.project.name || "project"}-逐集部署预览.json`;
    anchor.click();
    URL.revokeObjectURL(url);
  }

  async function inspectJianyingExport() {
    if (!projectId || !episode) return;
    setJianyingError("");
    setJianyingLoading(true);
    try {
      localStorage.setItem("jianying-export-root", jianyingRoot);
      setJianyingPreview(await previewJianyingExport(projectId, { episodeId: episode.episodeId, outputRoot: jianyingRoot, draftName: jianyingName }));
    } catch (reason) {
      setJianyingError(reason instanceof Error ? reason.message : "剪映导出预览失败");
    } finally {
      setJianyingLoading(false);
    }
  }

  async function exportJianying() {
    if (!projectId || !episode || !jianyingPreview?.ready) return;
    setJianyingError("");
    setJianyingLoading(true);
    try {
      setJianyingResult(await runJianyingExport(projectId, { episodeId: episode.episodeId, outputRoot: jianyingRoot, draftName: jianyingName }));
      setJianyingPreview(null);
    } catch (reason) {
      setJianyingError(reason instanceof Error ? reason.message : "剪映草稿导出失败");
    } finally {
      setJianyingLoading(false);
    }
  }

  return (
    <section className="deployment-preview-page">
      <header className="page-header deployment-page-header">
        <div>
          <p className="eyebrow">全集工程 → 单集后期交付</p>
          <h1>交付与导出</h1>
          <p>检查正式生产产物，并显式导出剪映草稿或中立交付清单。</p>
        </div>
        <div className="page-header-actions">
          <button onClick={() => void refresh()} disabled={loading || !projectId}>
            <RefreshCcw size={16} />
            {loading ? "读取中" : "刷新预览"}
          </button>
          <button onClick={downloadPreview} disabled={!preview}>
            <Download size={16} />
            导出 JSON
          </button>
        </div>
      </header>

      {error && <div className="deployment-empty error"><AlertTriangle size={18} />{error}</div>}
      {!error && !preview && <div className="deployment-empty">正在读取逐集生产产物…</div>}
      {preview && preview.episodes.length === 0 && <div className="deployment-empty">当前项目没有已确认的分集剧本。</div>}
      {preview && episode && (
        <>
          <EpisodeRail episodes={preview.episodes} selectedId={episode.episodeId} onSelect={setSelectedEpisodeId} />
          <EpisodeOverview episode={episode} />
          <div className="deployment-grid">
            <StoryPlotCard episode={episode} />
            <ChapterCard episode={episode} />
          </div>
          <AssetCard episode={episode} />
          <PanelCard episode={episode} />
          <MultitrackCard episode={episode} />
          <JianyingExportCard root={jianyingRoot} name={jianyingName} preview={jianyingPreview} result={jianyingResult} loading={jianyingLoading} error={jianyingError} onRootChange={setJianyingRoot} onNameChange={setJianyingName} onPreview={() => void inspectJianyingExport()} onExport={() => void exportJianying()} />
        </>
      )}
    </section>
  );
}

function JianyingExportCard({ root, name, preview, result, loading, error, onRootChange, onNameChange, onPreview, onExport }: { root: string; name: string; preview: JianyingExportPreview | null; result: JianyingExportResult | null; loading: boolean; error: string; onRootChange: (value: string) => void; onNameChange: (value: string) => void; onPreview: () => void; onExport: () => void }) {
  return (
    <section className="panel deployment-section jianying-export-card">
      <div className="panel-title"><FolderOutput size={18} /><span>剪映多轨草稿</span><em>显式导出</em></div>
      <p className="deployment-muted">同一 panel 的全部历史视频共享时间起点并分布在不同轨道；不裁切、不变速、不静音。导出只创建新草稿，不覆盖已有剪映项目。</p>
      <div className="jianying-export-fields"><label>剪映草稿根目录<input value={root} onChange={(event) => onRootChange(event.target.value)} placeholder="例如：D:\\JianyingPro Drafts" /></label><label>新草稿名称<input value={name} onChange={(event) => onNameChange(event.target.value)} /></label></div>
      <div className="deployment-inline-actions"><button onClick={onPreview} disabled={loading || !root || !name}>{loading ? "检查中" : "预览导出"}</button><button className="primary-button" onClick={onExport} disabled={loading || !preview?.ready}>确认并生成草稿</button>{error && <span className="deployment-inline-error">{error}</span>}</div>
      {preview && <div className="jianying-export-preview"><div className="deployment-readiness"><Readiness ok={preview.ready} label={preview.ready ? "可以导出" : "存在阻断"} /><span>{preview.summary.videoTrackCount} 轨 · {preview.summary.videoSegmentCount} 个视频 · {preview.summary.voiceTrackCount} 条配音</span></div><p>目标：{preview.targetPath}</p>{preview.blockers.map((item) => <p className="blocker" key={item}><AlertTriangle size={15} />{item}</p>)}{preview.warnings.map((item) => <p className="warning" key={item}><AlertTriangle size={15} />{item}</p>)}</div>}
      {result && <div className="deployment-success"><CheckCircle2 size={15} /><span>剪映草稿已生成：{result.targetPath}；复制 {result.copiedMediaCount} 个媒体文件。</span></div>}
    </section>
  );
}

function EpisodeRail({ episodes, selectedId, onSelect }: { episodes: DeploymentEpisode[]; selectedId: string; onSelect: (id: string) => void }) {
  return (
    <div className="deployment-episode-rail" aria-label="逐集部署状态">
      {episodes.map((episode) => (
        <button key={episode.episodeId} className={episode.episodeId === selectedId ? "active" : ""} onClick={() => onSelect(episode.episodeId)}>
          <strong>{episode.episodeId}</strong>
          <span className={`deployment-status ${episode.status}`}>{statusLabel(episode.status)}</span>
        </button>
      ))}
    </div>
  );
}

function EpisodeOverview({ episode }: { episode: DeploymentEpisode }) {
  return (
    <section className="panel deployment-overview">
      <div>
        <p className="eyebrow">{episode.episodeId}</p>
        <h2>{episode.title}</h2>
        <p>{episode.source.characterCount.toLocaleString()} 字 · {episode.panels.length} 个正式 panel · {episode.chapters.length} 个生产章节</p>
      </div>
      <div className="deployment-readiness">
        <Readiness ok={episode.readiness.contextReady} label="全集上下文" />
        <Readiness ok={episode.readiness.chapterRangeReady} label="章节范围" />
        <Readiness ok={episode.readiness.assetBindingReady} label="资产绑定" />
        <Readiness ok={episode.readiness.completeVideoPromptCount === episode.panels.length && episode.panels.length > 0} label="视频提示词" />
      </div>
      {(episode.blockers.length > 0 || episode.warnings.length > 0) && (
        <div className="deployment-issues">
          {episode.blockers.map((item) => <p key={item.code} className="blocker"><AlertTriangle size={15} />{item.message}</p>)}
          {episode.warnings.map((item) => <p key={item.code} className="warning"><AlertTriangle size={15} />{item.message}</p>)}
        </div>
      )}
    </section>
  );
}

function StoryPlotCard({ episode }: { episode: DeploymentEpisode }) {
  return (
    <section className="panel deployment-context-card">
      <div className="panel-title"><FileText size={18} /><span>本集故事情节</span><em>{episode.storyPlot.confirmed ? "已确认" : "待确认"}</em></div>
      <pre>{episode.storyPlot.content || "尚未形成可编译内容。"}</pre>
      <small>来源：{episode.storyPlot.sources.join("、")}</small>
    </section>
  );
}

function ChapterCard({ episode }: { episode: DeploymentEpisode }) {
  return (
    <section className="panel deployment-context-card">
      <div className="panel-title"><PackageCheck size={18} /><span>章节情节</span><em>{episode.chapters.length} 章</em></div>
      {episode.chapters.length === 0 ? <div className="deployment-card-empty">需要先形成 panel，才能编译字字章节范围。</div> : episode.chapters.map((chapter) => (
        <article key={`${chapter.start}-${chapter.end}`} className="deployment-chapter">
          <header><strong>{chapter.title}</strong><span>panel {chapter.start}–{chapter.end}</span></header>
          <pre>{chapter.plot}</pre>
          <small>{chapter.confirmed ? "来自已确认的全集生产上下文。" : "当前为整集预览边界，尚未人工确认。"}</small>
        </article>
      ))}
    </section>
  );
}

function AssetCard({ episode }: { episode: DeploymentEpisode }) {
  return (
    <section className="panel deployment-section">
      <div className="panel-title"><PackageCheck size={18} /><span>本集资产</span></div>
      <div className="deployment-assets">
        {(Object.keys(assetLabels) as Array<keyof typeof assetLabels>).map((kind) => (
          <article key={kind}>
            <header><strong>{assetLabels[kind]}</strong><span>{episode.assets[kind].length}</span></header>
            {episode.assets[kind].length === 0 ? <p>尚未从 panel 引用中确定。</p> : episode.assets[kind].map((asset) => (
              <div key={asset.versionId || asset.assetId} className="deployment-asset-row">
                <strong>{asset.name}</strong>
                <span>{asset.versionName || asset.versionId}</span>
                <small>{asset.selectedImage ? "参考图已准备" : "缺少参考图"}</small>
              </div>
            ))}
          </article>
        ))}
      </div>
    </section>
  );
}

function PanelCard({ episode }: { episode: DeploymentEpisode }) {
  return (
    <section className="panel deployment-section">
      <div className="panel-title"><PackageCheck size={18} /><span>panel 编译预览</span><em>{episode.panels.length}</em></div>
      {episode.panels.length === 0 ? <div className="deployment-card-empty">当前集尚未形成分块规划。</div> : (
        <div className="deployment-panels">
          {episode.panels.map((panel) => (
            <article key={panel.panelKey}>
              <header>
                <strong>#{panel.panelIndex} · {panel.blockId}</strong>
                <span>{panel.sceneId} · {panel.durationSeconds ?? "-"} 秒</span>
              </header>
              <p>{panel.paperwork}</p>
              <div className="deployment-panel-flags">
                <span>{panel.assetRefs.length} 个资产引用</span>
                <span className={panel.imagePrompt ? "ready" : "missing"}>图片提示词：{panel.imagePrompt ? "已准备" : "交给字字或后续编译"}</span>
                <span className={panel.videoPrompt ? "ready" : "missing"}>视频提示词：{panel.videoPrompt ? "已准备" : "未完成"}</span>
              </div>
            </article>
          ))}
        </div>
      )}
    </section>
  );
}

function MultitrackCard({ episode }: { episode: DeploymentEpisode }) {
  const delivery = episode.delivery ?? {
    compiled: false,
    timelineDurationUs: 0,
    videoTrackCount: 0,
    videoSegmentCount: 0,
    videoTracks: [],
    voiceTrackCount: 0,
    bgmCount: 0,
    externalAudioCount: 0,
    externalSubtitleCount: 0,
    warnings: [],
  };
  return (
    <section className="panel deployment-section">
      <div className="panel-title"><Film size={18} /><span>后期多轨清单</span><em>{delivery.compiled ? `${delivery.videoTrackCount} 轨 · ${delivery.videoSegmentCount} 个视频` : "未编译"}</em></div>
      {!delivery.compiled ? <div className="deployment-card-empty">请先在单集工作台编译后期多轨清单。</div> : (
        <div className="deployment-panels">
          {delivery.videoTracks.map((track) => (
            <article key={track.trackIndex}>
              <header><strong>{track.name}</strong><span>{track.segments.length} 个视频</span></header>
              {track.segments.length === 0 ? <p>当前轨道暂无视频。</p> : track.segments.map((segment) => (
                <div className="deployment-asset-row" key={`${segment.panelId}-${segment.versionIndex}`}>
                  <strong>{segment.panelId} · 第 {segment.versionIndex} 版</strong>
                  <span>{segment.label || "未命名版本"} · 起点 {(segment.targetStartUs / 1_000_000).toFixed(1)} 秒</span>
                  {segment.note && <small>{segment.note}</small>}
                </div>
              ))}
            </article>
          ))}
        </div>
      )}
    </section>
  );
}

function Readiness({ ok, label }: { ok: boolean; label: string }) {
  return <span className={ok ? "ready" : "missing"}>{ok ? <CheckCircle2 size={14} /> : <AlertTriangle size={14} />}{label}</span>;
}

function statusLabel(status: DeploymentEpisode["status"]) {
  if (status === "ready") return "可部署";
  if (status === "review") return "待审阅";
  return "有阻断";
}
