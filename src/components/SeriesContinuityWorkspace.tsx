import { AlertTriangle, ChevronRight, ListFilter, LoaderCircle, MapPin, Package, Search, UserRound } from "lucide-react";
import { useEffect, useMemo, useState, type ReactNode } from "react";
import { loadSeriesFormalArtifact } from "../lib/agentRuntimeApi";
import { loadSeriesAssetCatalog, type SeriesAssetCatalog } from "../lib/seriesAssetCatalogApi";

type StateValue = { intrinsic_state?: string; location?: string; holder_asset_id?: string | null };
type ContinuityEvent = { event_id: string; after_script_order: number; event_type: string; version_id?: string; state_delta?: StateValue };
type ContinuityBinding = { asset_id: string; start_version_id: string; start_state?: StateValue; events: ContinuityEvent[] };
type ContinuityScene = {
  scene_id: string;
  episode_id: string;
  scene_order: number;
  scene_title: string;
  script_unit_count: number;
  scene_setting: ContinuityBinding;
  characters: ContinuityBinding[];
  props: ContinuityBinding[];
};
type ContinuitySheet = { scenes: ContinuityScene[] };

export function SeriesContinuityWorkspace({ projectId, refreshToken = "", onSceneChange, toolbarActions }: { projectId: string; refreshToken?: string; onSceneChange?: (sceneId: string) => void; toolbarActions?: ReactNode }) {
  const [sheet, setSheet] = useState<ContinuitySheet | null>(null);
  const [catalog, setCatalog] = useState<SeriesAssetCatalog | null>(null);
  const [episodeId, setEpisodeId] = useState("ALL");
  const [query, setQuery] = useState("");
  const [sceneId, setSceneId] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    let disposed = false;
    setBusy(true);
    setError("");
    void Promise.all([
      loadSeriesFormalArtifact<ContinuitySheet>(projectId, "continuity-sheet"),
      loadSeriesAssetCatalog(projectId),
    ]).then(([nextSheet, nextCatalog]) => {
      if (disposed) return;
      setSheet(nextSheet);
      setCatalog(nextCatalog);
      setSceneId((current) => nextSheet.scenes.some((scene) => scene.scene_id === current) ? current : nextSheet.scenes[0]?.scene_id ?? "");
    }).catch((loadError) => {
      if (!disposed) setError(loadError instanceof Error ? loadError.message : "正式顺场表读取失败");
    }).finally(() => {
      if (!disposed) setBusy(false);
    });
    return () => { disposed = true; };
  }, [projectId, refreshToken]);

  const names = useMemo(() => buildNames(catalog), [catalog]);
  const episodes = useMemo(() => Array.from(new Set((sheet?.scenes ?? []).map((scene) => scene.episode_id))), [sheet]);
  const visibleScenes = useMemo(() => {
    const needle = query.trim().toLowerCase();
    return (sheet?.scenes ?? []).filter((scene) => {
      if (episodeId !== "ALL" && scene.episode_id !== episodeId) return false;
      if (!needle) return true;
      const refs = [scene.scene_id, scene.scene_title, nameOf(scene.scene_setting.asset_id, names), ...scene.characters.map((row) => nameOf(row.asset_id, names)), ...scene.props.map((row) => nameOf(row.asset_id, names))];
      return refs.some((value) => value.toLowerCase().includes(needle));
    });
  }, [episodeId, names, query, sheet]);
  const selected = (sheet?.scenes ?? []).find((scene) => scene.scene_id === sceneId) ?? visibleScenes[0] ?? null;
  const eventCount = selected ? [selected.scene_setting, ...selected.characters, ...selected.props].reduce((sum, row) => sum + row.events.length, 0) : 0;

  useEffect(() => {
    if (visibleScenes.length && !visibleScenes.some((scene) => scene.scene_id === selected?.scene_id)) setSceneId(visibleScenes[0].scene_id);
  }, [visibleScenes, selected?.scene_id]);

  useEffect(() => { onSceneChange?.(selected?.scene_id ?? ""); }, [selected?.scene_id, onSceneChange]);

  if (busy && !sheet) return <div className="series-catalog-empty"><LoaderCircle className="spin" size={24} /><strong>正在读取正式顺场表</strong></div>;
  if (!sheet) return <div className="series-catalog-empty"><AlertTriangle size={24} /><strong>正式顺场表不可用</strong><span>{error}</span></div>;

  return (
    <div className="continuity-workbench">
      <header className="continuity-toolbar">
        <label><ListFilter size={15} /><select value={episodeId} onChange={(event) => setEpisodeId(event.target.value)}><option value="ALL">全部集 · {episodes.length}</option>{episodes.map((id) => <option value={id} key={id}>{id}</option>)}</select></label>
        <label className="continuity-search"><Search size={15} /><input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="搜索场次、地点、人物或道具" /></label>
        <span>{visibleScenes.length} / {sheet.scenes.length} 场</span>
        {toolbarActions && <div className="series-workbench-toolbar-actions">{toolbarActions}</div>}
      </header>
      <div className="continuity-layout">
        <aside className="continuity-scene-list">
          {visibleScenes.map((scene) => {
            const changes = [scene.scene_setting, ...scene.characters, ...scene.props].reduce((sum, row) => sum + row.events.length, 0);
            return <button key={scene.scene_id} className={selected?.scene_id === scene.scene_id ? "active" : ""} onClick={() => setSceneId(scene.scene_id)}><span><strong>{scene.scene_id}</strong><small>{scene.scene_title}</small></span><em>{scene.characters.length}人 · {scene.props.length}物{changes ? ` · ${changes}变` : ""}</em><ChevronRight size={15} /></button>;
          })}
          {!visibleScenes.length && <p>没有符合条件的场次。</p>}
        </aside>
        {selected ? <main className="continuity-detail">
          <header className="continuity-scene-head"><div><span>{selected.scene_id}</span><h4>{selected.scene_title}</h4></div><div><span>{selected.script_unit_count} 个剧本单元</span><strong>{selected.characters.length + selected.props.length + 1} 个资产 · {eventCount} 次变化</strong></div></header>
          <section className="continuity-setting"><div className="continuity-section-title"><MapPin size={16} /><strong>主场景</strong></div><BindingRow binding={selected.scene_setting} names={names} kind="scene" /></section>
          <div className="continuity-binding-grid">
            <section><div className="continuity-section-title"><UserRound size={16} /><strong>人物装配</strong><span>{selected.characters.length}</span></div>{selected.characters.map((row) => <BindingRow key={row.asset_id} binding={row} names={names} kind="character" />)}{!selected.characters.length && <p>本场没有人物资产。</p>}</section>
            <section><div className="continuity-section-title"><Package size={16} /><strong>道具装配</strong><span>{selected.props.length}</span></div>{selected.props.map((row) => <BindingRow key={row.asset_id} binding={row} names={names} kind="prop" />)}{!selected.props.length && <p>本场没有道具资产。</p>}</section>
          </div>
          <section className="continuity-events"><div className="continuity-section-title"><ListFilter size={16} /><strong>场内变化时间线</strong><span>{eventCount}</span></div><EventTimeline scene={selected} names={names} /></section>
        </main> : <div className="series-catalog-empty"><Search size={24} /><strong>请选择场次</strong></div>}
      </div>
    </div>
  );
}

function BindingRow({ binding, names, kind }: { binding: ContinuityBinding; names: Map<string, string>; kind: "scene" | "character" | "prop" }) {
  const state = binding.start_state ?? {};
  const placement = [state.location && `位置：${state.location}`, state.holder_asset_id && `持有人：${nameOf(state.holder_asset_id, names)}`].filter(Boolean).join(" · ") || "未指定位置";
  return <article className="continuity-binding-row"><div className={`continuity-binding-icon ${kind}`}>{kind === "scene" ? <MapPin size={15} /> : kind === "character" ? <UserRound size={15} /> : <Package size={15} />}</div><div className="continuity-binding-main"><strong>{nameOf(binding.asset_id, names)}</strong><small>{binding.asset_id}</small></div><div className="continuity-version"><span>{nameOf(binding.start_version_id, names)}</span><small>{binding.start_version_id}</small></div><div className="continuity-state"><span>{state.intrinsic_state || "默认状态"}</span><small>{placement}</small></div>{binding.events.length > 0 && <em>{binding.events.length} 次变化</em>}</article>;
}

function EventTimeline({ scene, names }: { scene: ContinuityScene; names: Map<string, string> }) {
  const events = [scene.scene_setting, ...scene.characters, ...scene.props].flatMap((binding) => binding.events.map((event) => ({ binding, event }))).sort((a, b) => a.event.after_script_order - b.event.after_script_order);
  if (!events.length) return <p className="continuity-no-events">本场没有需要延续到下游的版本或状态变化。</p>;
  return <div className="continuity-event-list">{events.map(({ binding, event }) => <article key={event.event_id}><span>{event.after_script_order}</span><div><strong>{nameOf(binding.asset_id, names)}</strong><small>{event.event_type === "version_change" ? `切换版本：${nameOf(event.version_id || "", names)}` : describeState(event.state_delta, names)}</small></div><code>{event.event_id}</code></article>)}</div>;
}

function describeState(state: StateValue | undefined, names: Map<string, string>) {
  if (!state) return "状态发生变化";
  return [state.intrinsic_state, state.location && `位置：${state.location}`, state.holder_asset_id && `持有人：${nameOf(state.holder_asset_id, names)}`].filter(Boolean).join(" · ") || "状态发生变化";
}

function buildNames(catalog: SeriesAssetCatalog | null) {
  const map = new Map<string, string>();
  if (!catalog) return map;
  for (const kind of ["characters", "scenes", "props"] as const) for (const asset of catalog.assets[kind]) {
    map.set(asset.asset_id, asset.name);
    for (const version of asset.versions) map.set(version.version_id, version.name);
  }
  return map;
}

function nameOf(ref: string, names: Map<string, string>) { return names.get(ref) || ref || "未指定"; }
