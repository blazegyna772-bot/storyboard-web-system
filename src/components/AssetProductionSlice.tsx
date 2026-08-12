import { useEffect, useMemo, useState } from "react";
import type { ReactNode } from "react";
import { AlertTriangle, GitBranch, Layers3, ListChecks, Plus, RefreshCw, Save, Trash2 } from "lucide-react";
import { assetKindLabel, assetKindOptions } from "../lib/assetLabels";
import { toBackendAssetImageUrl, type AssetKind } from "../lib/assetApi";
import {
  compileEpisodeAssets,
  loadAssetProductionSlice,
  saveAssetProductionSlice,
  suggestEpisodeAssetUsage,
  type AssetCatalogItem,
  type AssetProductionSlice,
  type AssetStateEvent,
  type AssetUsageAssignment,
  type AssetUsageConflict,
} from "../lib/assetProductionApi";

type Draft = {
  kind: AssetKind;
  assetKey: string;
  sceneId: string;
  note: string;
};

type StateDraft = Draft & {
  intrinsicState: string;
  relationState: string;
  sourceQuote: string;
};

export function AssetProductionSliceView({
  projectId,
  onEvent,
}: {
  projectId: string;
  onEvent: (level: "success" | "warning" | "error", message: string, detail?: string) => void;
}) {
  const [data, setData] = useState<AssetProductionSlice | null>(null);
  const [selectedEpisodeId, setSelectedEpisodeId] = useState("");
  const [usageAssignments, setUsageAssignments] = useState<AssetUsageAssignment[]>([]);
  const [stateEvents, setStateEvents] = useState<AssetStateEvent[]>([]);
  const [usageConflicts, setUsageConflicts] = useState<AssetUsageConflict[]>([]);
  const [dirty, setDirty] = useState(false);
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [compiling, setCompiling] = useState(false);
  const [suggesting, setSuggesting] = useState(false);
  const [draft, setDraft] = useState<Draft>({ kind: "characters", assetKey: "", sceneId: "", note: "" });
  const [stateDraft, setStateDraft] = useState<StateDraft>({ kind: "characters", assetKey: "", sceneId: "", note: "", intrinsicState: "", relationState: "", sourceQuote: "" });

  useEffect(() => {
    void reload("");
  }, [projectId]);

  const selectedEpisode = data?.episodes.find((item) => item.episodeId === selectedEpisodeId) ?? data?.episodes[0];
  const selectedUsage = usageAssignments.filter((item) => item.episodeId === selectedEpisodeId);
  const selectedStates = stateEvents.filter((item) => item.episodeId === selectedEpisodeId);
  const displayedProjection = data?.snapshotProjection ?? data?.projection;
  const catalogByKind = useMemo(() => ({
    characters: data?.catalog.filter((item) => item.kind === "characters") ?? [],
    scenes: data?.catalog.filter((item) => item.kind === "scenes") ?? [],
    props: data?.catalog.filter((item) => item.kind === "props") ?? [],
  }), [data?.catalog]);

  async function reload(episodeId: string) {
    if (!projectId) return;
    setLoading(true);
    try {
      const next = await loadAssetProductionSlice(projectId, episodeId);
      setData(next);
      setSelectedEpisodeId(next.selectedEpisodeId);
      setUsageAssignments(next.usageAssignments);
      setStateEvents(next.stateEvents);
      setUsageConflicts([]);
      setDirty(false);
      const first = next.catalog[0];
      if (first) {
        const key = assetKey(first);
        setDraft((current) => ({ ...current, kind: first.kind, assetKey: key }));
        setStateDraft((current) => ({ ...current, kind: first.kind, assetKey: key }));
      }
    } catch (error) {
      onEvent("error", "资产生产数据读取失败", error instanceof Error ? error.message : "未知错误");
    } finally {
      setLoading(false);
    }
  }

  function selectEpisode(episodeId: string) {
    if (dirty && !window.confirm("当前资产分配或状态尚未保存。放弃修改并切换集？")) return;
    void reload(episodeId);
  }

  function changeDraftKind(kind: AssetKind, target: "usage" | "state") {
    const first = catalogByKind[kind][0];
    const nextKey = first ? assetKey(first) : "";
    if (target === "usage") setDraft((current) => ({ ...current, kind, assetKey: nextKey }));
    else setStateDraft((current) => ({ ...current, kind, assetKey: nextKey }));
  }

  function addUsage() {
    const asset = findAsset(data?.catalog ?? [], draft.assetKey);
    if (!asset || !selectedEpisodeId) {
      onEvent("warning", "请选择需要分配的正式资产版本");
      return;
    }
    const duplicate = usageAssignments.some((item) => item.episodeId === selectedEpisodeId && item.sceneId === draft.sceneId && item.kind === asset.kind && item.assetId === asset.assetId && item.versionId === asset.versionId);
    if (duplicate) {
      onEvent("warning", "这条资产分配已经存在");
      return;
    }
    setUsageAssignments((current) => [...current, {
      assignmentId: `AUS-${crypto.randomUUID().slice(0, 8).toUpperCase()}`,
      episodeId: selectedEpisodeId,
      sceneId: draft.sceneId,
      kind: asset.kind,
      assetId: asset.assetId,
      versionId: asset.versionId,
      source: "manual",
      note: draft.note.trim(),
    }]);
    setDraft((current) => ({ ...current, note: "" }));
    setDirty(true);
  }

  function addStateEvent() {
    const asset = findAsset(data?.catalog ?? [], stateDraft.assetKey);
    if (!asset || !selectedEpisodeId) {
      onEvent("warning", "请选择发生状态变化的正式资产版本");
      return;
    }
    if (!stateDraft.intrinsicState.trim() && !stateDraft.relationState.trim()) {
      onEvent("warning", "至少填写一种持续状态变化");
      return;
    }
    const sequence = nextStateSequence(stateEvents, selectedEpisodeId, stateDraft.sceneId);
    setStateEvents((current) => [...current, {
      eventId: `AST-${crypto.randomUUID().slice(0, 8).toUpperCase()}`,
      episodeId: selectedEpisodeId,
      sceneId: stateDraft.sceneId,
      kind: asset.kind,
      assetId: asset.assetId,
      versionId: asset.versionId,
      intrinsicState: stateDraft.intrinsicState.trim(),
      relationState: stateDraft.relationState.trim(),
      source: "manual",
      note: stateDraft.note.trim(),
      sequence,
      sourceQuote: stateDraft.sourceQuote.trim(),
    }]);
    setStateDraft((current) => ({ ...current, intrinsicState: "", relationState: "", note: "", sourceQuote: "" }));
    setDirty(true);
  }

  async function suggestUsage() {
    if (!data || !selectedEpisodeId || suggesting) return;
    if (!data.catalog.length) {
      onEvent("warning", "请先在全集资产库建立正式资产");
      return;
    }
    if (dirty) {
      onEvent("warning", "请先保存当前修改，再重新生成使用建议");
      return;
    }
    setSuggesting(true);
    try {
      const result = await suggestEpisodeAssetUsage(projectId, selectedEpisodeId);
      setUsageConflicts(result.conflicts);
      if (result.suggestions.length) {
        setUsageAssignments((current) => [...current, ...result.suggestions]);
        setDirty(true);
      }
      const conflictDetail = result.conflicts.slice(0, 6).map((item) => `${item.sceneId} ${item.displayName}：${item.candidateVersions.map((version) => version.versionName).join(" / ")}`).join("；");
      if (result.conflicts.length) {
        onEvent("warning", `已生成 ${result.suggestions.length} 条建议，另有 ${result.conflicts.length} 处版本需人工选择`, conflictDetail);
      } else if (result.suggestions.length) {
        onEvent("success", `已生成 ${result.suggestions.length} 条本集资产使用建议`, "建议尚未保存，可以删除错误项后再确认保存。");
      } else {
        onEvent("warning", "没有发现新的资产使用关系", "可能尚未建立资产别名，或现有关系已经覆盖本集。 ");
      }
    } catch (error) {
      onEvent("error", "资产使用建议生成失败", error instanceof Error ? error.message : "未知错误");
    } finally {
      setSuggesting(false);
    }
  }

  function resolveUsageConflict(conflict: AssetUsageConflict, versionId: string) {
    const asset = data?.catalog.find((item) => item.kind === conflict.kind && item.assetId === conflict.assetId && item.versionId === versionId);
    if (!asset) {
      onEvent("error", "无法找到需要分配的资产版本");
      return;
    }
    setUsageAssignments((current) => [...current, {
      assignmentId: `AUS-${crypto.randomUUID().slice(0, 8).toUpperCase()}`,
      episodeId: conflict.episodeId,
      sceneId: conflict.sceneId,
      kind: conflict.kind,
      assetId: conflict.assetId,
      versionId,
      source: "manual-review",
      note: `版本冲突人工选择：${asset.versionName}`,
    }]);
    setUsageConflicts((current) => current.filter((item) => !(item.sceneId === conflict.sceneId && item.kind === conflict.kind && item.assetId === conflict.assetId)));
    setDirty(true);
  }

  async function save() {
    if (!data || !selectedEpisodeId || saving) return;
    setSaving(true);
    try {
      const next = await saveAssetProductionSlice(projectId, selectedEpisodeId, usageAssignments, stateEvents);
      setData(next);
      setUsageAssignments(next.usageAssignments);
      setStateEvents(next.stateEvents);
      setDirty(false);
      onEvent("success", "资产使用和状态已保存", "本集快照需要重新编译后才会成为新的正式输入。");
    } catch (error) {
      onEvent("error", "资产生产数据保存失败", error instanceof Error ? error.message : "未知错误");
    } finally {
      setSaving(false);
    }
  }

  async function compile() {
    if (!selectedEpisodeId || compiling) return;
    if (dirty) {
      onEvent("warning", "请先保存资产分配和状态");
      return;
    }
    setCompiling(true);
    try {
      await compileEpisodeAssets(projectId, selectedEpisodeId);
      await reload(selectedEpisodeId);
      onEvent("success", `${selectedEpisodeId} 本集资产快照已编译`);
    } catch (error) {
      onEvent("error", "本集资产编译失败", error instanceof Error ? error.message : "未知错误");
    } finally {
      setCompiling(false);
    }
  }

  if (loading && !data) return <div className="empty-state">正在读取资产使用、状态和本集快照……</div>;
  if (!data) return <div className="empty-state">当前没有可用的资产生产数据。</div>;

  return (
    <section className="asset-production-stack">
      <div className="asset-production-toolbar">
        <label>
          <span>当前集</span>
          <select value={selectedEpisodeId} onChange={(event) => selectEpisode(event.target.value)}>
            {data.episodes.map((episode) => <option key={episode.episodeId} value={episode.episodeId}>{episode.episodeId} · {episode.title}</option>)}
          </select>
        </label>
        <span className={`asset-snapshot-status ${data.snapshot.stale ? "warning" : data.snapshot.exists ? "ready" : "empty"}`}>
          {data.snapshot.stale ? "本集快照待重编译" : data.snapshot.exists ? "本集快照已同步" : "尚未编译本集快照"}
        </span>
        <button onClick={() => void reload(selectedEpisodeId)} disabled={loading || dirty}><RefreshCw size={15} />刷新</button>
        <button onClick={() => void suggestUsage()} disabled={suggesting || loading || dirty}><ListChecks size={15} />{suggesting ? "分析中" : "生成使用建议"}</button>
        <button className="primary-button" onClick={() => void save()} disabled={!dirty || saving}><Save size={15} />{saving ? "保存中" : "保存分配与状态"}</button>
        <button className="primary-button" onClick={() => void compile()} disabled={compiling || dirty}><Layers3 size={15} />{compiling ? "编译中" : "编译本集资产"}</button>
      </div>

      <div className="asset-production-grid">
        <ProductionColumn title="本集资产使用" meta={`${selectedUsage.length} 条使用关系`}>
          <div className="asset-production-form">
            <KindSelect value={draft.kind} onChange={(kind) => changeDraftKind(kind, "usage")} />
            <AssetVersionSelect rows={catalogByKind[draft.kind]} value={draft.assetKey} onChange={(assetKeyValue) => setDraft((current) => ({ ...current, assetKey: assetKeyValue }))} />
            <SceneSelect scenes={selectedEpisode?.scenes ?? []} value={draft.sceneId} onChange={(sceneId) => setDraft((current) => ({ ...current, sceneId }))} />
            <input value={draft.note} onChange={(event) => setDraft((current) => ({ ...current, note: event.target.value }))} placeholder="分配说明（可选）" />
            <button className="primary-button" onClick={addUsage}><Plus size={15} />添加本集资产</button>
          </div>
          {usageConflicts.length > 0 && (
            <section className="asset-usage-conflicts">
              <header><AlertTriangle size={15} /><strong>{usageConflicts.length} 处版本需要人工选择</strong></header>
              {usageConflicts.map((conflict) => (
                <article key={`${conflict.sceneId}-${conflict.kind}-${conflict.assetId}`}>
                  <div><strong>{conflict.displayName}</strong><span>{conflict.sceneId}</span></div>
                  <p>{conflict.reason}</p>
                  <div className="asset-conflict-actions">
                    {conflict.candidateVersions.map((version) => (
                      <button key={version.versionId} onClick={() => resolveUsageConflict(conflict, version.versionId)}>{version.versionName}</button>
                    ))}
                  </div>
                </article>
              ))}
            </section>
          )}
          <div className="asset-production-list">
            {selectedUsage.length ? selectedUsage.map((row) => {
              const asset = findAsset(data.catalog, `${row.kind}|${row.assetId}|${row.versionId}`);
              return (
                <article key={row.assignmentId}>
                  <div><strong>{asset?.displayName || row.assetId}</strong><span>{asset?.versionName || row.versionId}</span></div>
                  <p>{assetKindLabel(row.kind)} · {row.sceneId || "全本集"}{row.note ? ` · ${row.note}` : ""}</p>
                  <button title="删除使用关系" onClick={() => { setUsageAssignments((current) => current.filter((item) => item.assignmentId !== row.assignmentId)); setDirty(true); }}><Trash2 size={14} /></button>
                </article>
              );
            }) : <EmptyLine text="当前集尚未分配资产。可从剧本生成建议，或手动添加。" />}
          </div>
        </ProductionColumn>

        <ProductionColumn title="持续状态变化" meta={`${selectedStates.length} 条稀疏事件`}>
          <div className="asset-production-form">
            <KindSelect value={stateDraft.kind} onChange={(kind) => changeDraftKind(kind, "state")} />
            <AssetVersionSelect rows={catalogByKind[stateDraft.kind]} value={stateDraft.assetKey} onChange={(assetKeyValue) => setStateDraft((current) => ({ ...current, assetKey: assetKeyValue }))} />
            <SceneSelect scenes={selectedEpisode?.scenes ?? []} value={stateDraft.sceneId} onChange={(sceneId) => setStateDraft((current) => ({ ...current, sceneId }))} />
            <input value={stateDraft.intrinsicState} onChange={(event) => setStateDraft((current) => ({ ...current, intrinsicState: event.target.value }))} placeholder="自身状态：伤势、破损、开合等" />
            <input value={stateDraft.relationState} onChange={(event) => setStateDraft((current) => ({ ...current, relationState: event.target.value }))} placeholder="关系状态：位置、朝向、持物等" />
            <input value={stateDraft.sourceQuote} onChange={(event) => setStateDraft((current) => ({ ...current, sourceQuote: event.target.value }))} placeholder="发生依据：剧本原句（可选）" />
            <input value={stateDraft.note} onChange={(event) => setStateDraft((current) => ({ ...current, note: event.target.value }))} placeholder="依据或备注（可选）" />
            <button className="primary-button" onClick={addStateEvent}><Plus size={15} />记录变化</button>
          </div>
          <div className="asset-production-list">
            {selectedStates.length ? selectedStates.map((row) => {
              const asset = findAsset(data.catalog, `${row.kind}|${row.assetId}|${row.versionId}`);
              return (
                <article key={row.eventId}>
                  <div><strong>{asset?.displayName || row.assetId}</strong><span>{row.sceneId || "本集起始"} · 场内序号 {row.sequence || 0}</span></div>
                  <p>{[row.intrinsicState, row.relationState].filter(Boolean).join("；")}</p>
                  {row.sourceQuote && <small>依据：{row.sourceQuote}</small>}
                  <button title="删除状态事件" onClick={() => { setStateEvents((current) => current.filter((item) => item.eventId !== row.eventId)); setDirty(true); }}><Trash2 size={14} /></button>
                </article>
              );
            }) : <EmptyLine text="没有持续状态变化时无需填写。" />}
          </div>
        </ProductionColumn>

        <ProductionColumn title="本集资产快照" meta={data.snapshot.path || "未落盘"}>
          {data.snapshot.stale && <div className="asset-production-warning"><AlertTriangle size={16} />上游资产、使用关系或状态已经改变，当前正式快照仍保留旧结果。</div>}
          <div className="episode-asset-projection">
            {assetKindOptions.map((kind) => {
              const rows = displayedProjection?.assets[kind.id] ?? [];
              return (
                <section key={kind.id}>
                  <header><strong>{kind.label}</strong><span>{rows.length}</span></header>
                  {rows.map((row) => (
                    <article key={`${row.assetId}-${row.versionId}`}>
                      <div className="episode-asset-thumb">
                        {row.referenceImage ? <img src={toBackendAssetImageUrl(row.referenceImage)} alt={row.displayName} /> : <GitBranch size={18} />}
                      </div>
                      <div>
                        <strong>{row.displayName}</strong>
                        <span>{row.versionName} · {row.scopes.join("、") || "全本集"}</span>
                        <p>{row.initialState.intrinsicState || row.initialState.relationState ? `进入状态：${[row.initialState.intrinsicState, row.initialState.relationState].filter(Boolean).join("；")}` : row.description || "暂无描述"}</p>
                      </div>
                    </article>
                  ))}
                  {!rows.length && <small>本集尚未分配{kind.label}资产。</small>}
                </section>
              );
            })}
          </div>
        </ProductionColumn>
      </div>
    </section>
  );
}

function ProductionColumn({ title, meta, children }: { title: string; meta: string; children: ReactNode }) {
  return <section className="asset-production-column"><header><strong>{title}</strong><span>{meta}</span></header>{children}</section>;
}

function KindSelect({ value, onChange }: { value: AssetKind; onChange: (kind: AssetKind) => void }) {
  return <select value={value} onChange={(event) => onChange(event.target.value as AssetKind)}>{assetKindOptions.map((kind) => <option key={kind.id} value={kind.id}>{kind.label}</option>)}</select>;
}

function AssetVersionSelect({ rows, value, onChange }: { rows: AssetCatalogItem[]; value: string; onChange: (value: string) => void }) {
  return <select value={value} onChange={(event) => onChange(event.target.value)}><option value="">选择资产版本</option>{rows.map((row) => <option key={assetKey(row)} value={assetKey(row)}>{row.displayName} · {row.versionName}</option>)}</select>;
}

function SceneSelect({ scenes, value, onChange }: { scenes: Array<{ sceneId: string; title: string }>; value: string; onChange: (value: string) => void }) {
  return <select value={value} onChange={(event) => onChange(event.target.value)}><option value="">全本集 / 集首</option>{scenes.map((scene) => <option key={scene.sceneId} value={scene.sceneId}>{scene.sceneId} · {scene.title}</option>)}</select>;
}

function EmptyLine({ text }: { text: string }) {
  return <div className="asset-production-empty">{text}</div>;
}

function assetKey(asset: AssetCatalogItem) {
  return `${asset.kind}|${asset.assetId}|${asset.versionId}`;
}

function findAsset(rows: AssetCatalogItem[], key: string) {
  return rows.find((row) => assetKey(row) === key);
}

function nextStateSequence(rows: AssetStateEvent[], episodeId: string, sceneId: string) {
  const sequences = rows.filter((row) => row.episodeId === episodeId && row.sceneId === sceneId).map((row) => row.sequence || 0);
  return (sequences.length ? Math.max(...sequences) : 0) + 10;
}
