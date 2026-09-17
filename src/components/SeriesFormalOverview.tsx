import { AlertTriangle, BookOpen, Clapperboard, LoaderCircle, MessageSquareText, Palette, Pencil, Save, UserRound, X } from "lucide-react";
import { useEffect, useMemo, useState, type ReactNode } from "react";
import { loadSeriesFormalArtifact, saveSeriesProjectArtDirection, saveSeriesProjectDirection, saveSeriesScreenplayAnalysis, type SeriesAgentStage, type SeriesArtifactName } from "../lib/agentRuntimeApi";

type AnyRecord = Record<string, any>;
export type CoordinationView = "screenplay" | "direction" | "issues";
export interface FormalDiscussionTarget { fieldPath: string; label: string; }

const ARTIFACT_BY_STAGE: Record<Extract<SeriesAgentStage, "series-screenplay" | "series-direction" | "series-art">, SeriesArtifactName> = {
  "series-screenplay": "screenplay-analysis",
  "series-direction": "project-direction",
  "series-art": "project-art-direction",
};

export function SeriesFormalOverview({ projectId, stage, refreshToken = "", actions, onOpenDiscussion, flat = false }: { projectId: string; stage: Extract<SeriesAgentStage, "series-screenplay" | "series-direction" | "series-art">; refreshToken?: string; actions?: ReactNode; onOpenDiscussion?: (target?: FormalDiscussionTarget) => void; flat?: boolean }) {
  const [artifact, setArtifact] = useState<AnyRecord | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => {
    let disposed = false;
    setBusy(true);
    setError("");
    void loadSeriesFormalArtifact<AnyRecord>(projectId, ARTIFACT_BY_STAGE[stage]).then((value) => { if (!disposed) setArtifact(value); }).catch((loadError) => { if (!disposed) setError(messageOf(loadError, "正式产物读取失败")); }).finally(() => { if (!disposed) setBusy(false); });
    return () => { disposed = true; };
  }, [projectId, refreshToken, stage]);
  if (busy && !artifact) return <LoadingState />;
  if (!artifact) return <EmptyState error={error} />;
  if (stage === "series-screenplay") return <ScreenplayOverview projectId={projectId} artifact={artifact} editable flat={flat} actions={actions} onOpenDiscussion={onOpenDiscussion} onSaved={setArtifact} />;
  if (stage === "series-direction") return <DirectionOverview projectId={projectId} artifact={artifact} editable flat={flat} actions={actions} onOpenDiscussion={onOpenDiscussion} onSaved={setArtifact} />;
  return <ArtDirectionOverview projectId={projectId} artifact={artifact} editable actions={actions} onOpenDiscussion={onOpenDiscussion} onSaved={setArtifact} />;
}

export function SeriesCoordinationOverview({ projectId, view, refreshToken = "" }: { projectId: string; view: CoordinationView; refreshToken?: string }) {
  const [artifacts, setArtifacts] = useState<Record<string, AnyRecord | null>>({});
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    let disposed = false;
    setBusy(true);
    void Promise.all(Object.entries(ARTIFACT_BY_STAGE).map(async ([stage, name]) => {
      try { return [stage, await loadSeriesFormalArtifact<AnyRecord>(projectId, name)] as const; }
      catch { return [stage, null] as const; }
    })).then((rows) => { if (!disposed) setArtifacts(Object.fromEntries(rows)); }).finally(() => { if (!disposed) setBusy(false); });
    return () => { disposed = true; };
  }, [projectId, refreshToken]);
  if (busy && !Object.keys(artifacts).length) return <LoadingState />;
  if (view === "issues") return <UnifiedIssues artifacts={artifacts} />;
  const stage = view === "screenplay" ? "series-screenplay" : "series-direction";
  const artifact = artifacts[stage];
  if (!artifact) return <EmptyState error="该项正式结果尚未生成。可切换到对应页运行 Agent。" />;
  if (view === "screenplay") return <ScreenplayOverview projectId={projectId} artifact={artifact} />;
  return <DirectionOverview projectId={projectId} artifact={artifact} />;
}

function ScreenplayOverview({ projectId, artifact, editable = false, flat = false, actions, onOpenDiscussion, onSaved }: { projectId: string; artifact: AnyRecord; editable?: boolean; flat?: boolean; actions?: ReactNode; onOpenDiscussion?: (target?: FormalDiscussionTarget) => void; onSaved?: (value: AnyRecord) => void }) {
  const [current, setCurrent] = useState<AnyRecord>(artifact);
  const [draft, setDraft] = useState<AnyRecord>(() => clone(artifact));
  const [view, setView] = useState<"story" | "episodes" | "characters">("story");
  const [selectedId, setSelectedId] = useState("");
  const [editing, setEditing] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => { setCurrent(artifact); setDraft(clone(artifact)); setEditing(false); }, [artifact]);
  const analysis = current.series_analysis ?? {};
  const arcs = current.story_arcs ?? [];
  const episodes = current.episode_summaries ?? [];
  const characters = analysis.characters ?? [];
  const list = view === "episodes" ? episodes : view === "characters" ? characters : arcs;
  const selectedIndex = Math.max(0, list.findIndex((row: AnyRecord, index: number) => rowKey(row, index, view) === selectedId));
  const selected = list[selectedIndex];
  useEffect(() => { setSelectedId(""); setEditing(false); setError(""); }, [view]);

  function beginEdit() { setDraft(clone(current)); setEditing(true); setError(""); }
  function cancelEdit() { setDraft(clone(current)); setEditing(false); setError(""); }
  async function save() {
    setSaving(true); setError("");
    try {
      const saved = await saveSeriesScreenplayAnalysis(projectId, draft);
      setCurrent(saved); setDraft(clone(saved)); setEditing(false); onSaved?.(saved);
    } catch (saveError) { setError(messageOf(saveError, "正式剧本分析保存失败")); }
    finally { setSaving(false); }
  }

  return <div className={`formal-overview screenplay-overview ${flat ? "flat-overview" : ""}`}>
    <header className="formal-overview-tabs">
      {!flat && <><button className={view === "story" ? "active" : ""} onClick={() => setView("story")}><BookOpen size={14} />故事总览</button>
      <button className={view === "episodes" ? "active" : ""} onClick={() => setView("episodes")}>分集梗概 <span>{episodes.length}</span></button>
      <button className={view === "characters" ? "active" : ""} onClick={() => setView("characters")}><UserRound size={14} />主要人物 <span>{characters.length}</span></button></>}
      {flat && <strong className="formal-overview-flat-label"><BookOpen size={14} />完整剧本分析</strong>}
      <div className="formal-overview-actions">
        {editable && (editing ? <><button title="取消修改" onClick={cancelEdit} disabled={saving}><X size={14} /></button><button className="primary-button" onClick={() => void save()} disabled={saving}>{saving ? <LoaderCircle className="spin" size={14} /> : <Save size={14} />}保存</button></> : <button onClick={beginEdit}><Pencil size={14} />编辑文字</button>)}
        {actions}
      </div>
    </header>
    <div className="formal-overview-layout">
      {flat ? <main className="formal-flat-main">{error && <div className="formal-edit-error"><AlertTriangle size={15} />{error}</div>}{editing ? <ScreenplayFlatEditor artifact={draft} onChange={setDraft} /> : <ScreenplayFlatDetail analysis={analysis} episodes={episodes} characters={characters} arcs={arcs} onDiscuss={onOpenDiscussion} />}</main> : <><aside>{list.map((row: AnyRecord, index: number) => { const key = rowKey(row, index, view); return <button key={key} className={selected && key === rowKey(selected, selectedIndex, view) ? "active" : ""} onClick={() => { setSelectedId(key); setEditing(false); setError(""); }}><strong>{rowTitle(row, index, view)}</strong><small>{rowMeta(row, view)}</small></button>; })}</aside>
      <main>{error && <div className="formal-edit-error"><AlertTriangle size={15} />{error}</div>}{editing ? <ScreenplayEditor artifact={draft} view={view} selectedIndex={selectedIndex} onChange={setDraft} /> : view === "story" ? <StoryDetail analysis={analysis} arc={selected} /> : view === "episodes" ? <TextDetail title={selected?.episode_id} subtitle={selected?.title} text={selected?.synopsis} /> : <CharacterDetail value={selected} />}</main></>}
    </div>
  </div>;
}

function ScreenplayEditor({ artifact, view, selectedIndex, onChange }: { artifact: AnyRecord; view: "story" | "episodes" | "characters"; selectedIndex: number; onChange: (value: AnyRecord) => void }) {
  function update(mutator: (value: AnyRecord) => void) { const next = clone(artifact); mutator(next); onChange(next); }
  if (view === "episodes") {
    const row = artifact.episode_summaries?.[selectedIndex];
    if (!row) return null;
    return <div className="formal-edit-form"><Field label="正式分集标题" value={row.title} onChange={(value) => update((next) => { next.episode_summaries[selectedIndex].title = value; })} /><Field label="分集梗概" multiline value={row.synopsis} onChange={(value) => update((next) => { next.episode_summaries[selectedIndex].synopsis = value; })} /></div>;
  }
  if (view === "characters") {
    const row = artifact.series_analysis?.characters?.[selectedIndex];
    if (!row) return null;
    return <div className="formal-edit-form"><Section title={row.name}><Field label="人物小传" multiline value={row.profile} onChange={(value) => update((next) => { next.series_analysis.characters[selectedIndex].profile = value; })} /></Section></div>;
  }
  const analysis = artifact.series_analysis;
  const arc = artifact.story_arcs?.[selectedIndex];
  return <div className="formal-edit-form">
    <Field label="全剧梗概" multiline value={analysis.full_story_synopsis} onChange={(value) => update((next) => { next.series_analysis.full_story_synopsis = value; })} />
    <div className="formal-two-column"><Field label="全剧主题" value={(analysis.themes ?? []).join("、")} onChange={(value) => update((next) => { next.series_analysis.themes = splitTags(value); })} /><Field label="故事类型标签" value={(analysis.genre_tags ?? []).join("、")} onChange={(value) => update((next) => { next.series_analysis.genre_tags = splitTags(value).slice(0, 4); })} /></div>
    <Field label="故事世界" multiline value={analysis.story_world} onChange={(value) => update((next) => { next.series_analysis.story_world = value; })} />
    {arc && <Section title={`${arc.arc_id} · 剧情篇章`} meta={(arc.episode_ids ?? []).join(" - ")}><Field label="篇章标题" value={arc.title} onChange={(value) => update((next) => { next.story_arcs[selectedIndex].title = value; })} /><Field label="篇章梗概" multiline value={arc.synopsis} onChange={(value) => update((next) => { next.story_arcs[selectedIndex].synopsis = value; })} /></Section>}
  </div>;
}

function ScreenplayFlatDetail({ analysis, episodes, characters, arcs, onDiscuss }: { analysis: AnyRecord; episodes: AnyRecord[]; characters: AnyRecord[]; arcs: AnyRecord[]; onDiscuss?: (target: FormalDiscussionTarget) => void }) {
  return <div className="formal-detail screenplay-flat-detail">
    <div className="screenplay-overview-top">
      <Section title="全剧梗概" discussion={{ fieldPath: "series_analysis.full_story_synopsis", label: "全剧梗概" }} onDiscuss={onDiscuss}><p>{analysis.full_story_synopsis}</p></Section>
      <div className="screenplay-overview-facts">
        <Section title="全剧主题" discussion={{ fieldPath: "series_analysis.themes", label: "全剧主题" }} onDiscuss={onDiscuss}><TagList values={analysis.themes ?? []} /></Section>
        <Section title="故事类型" discussion={{ fieldPath: "series_analysis.genre_tags", label: "故事类型" }} onDiscuss={onDiscuss}><TagList values={analysis.genre_tags ?? []} /></Section>
        {analysis.story_world && <Section title="故事世界" discussion={{ fieldPath: "series_analysis.story_world", label: "故事世界" }} onDiscuss={onDiscuss}><p>{analysis.story_world}</p></Section>}
      </div>
    </div>
    <Section title="分集梗概" meta={`${episodes.length} 集`}><div className="formal-flat-item-grid">{episodes.map((row, index) => <div className="formal-flat-item" key={row.episode_id || index}><header><strong>{[row.episode_id, row.title].filter(Boolean).join(" · ") || `第 ${index + 1} 集`}</strong>{onDiscuss && <DiscussButton label={`${row.episode_id || `第 ${index + 1} 集`}分集梗概`} fieldPath={`episode_summaries.${row.episode_id || index}.synopsis`} onDiscuss={onDiscuss} />}</header><p>{row.synopsis}</p></div>)}</div></Section>
    <Section title="主要人物" meta={`${characters.length} 人`}><div className="formal-flat-item-grid">{characters.map((row, index) => <div className="formal-flat-item" key={row.name || index}><header><strong>{row.name || `人物 ${index + 1}`}</strong>{onDiscuss && <DiscussButton label={`${row.name || `人物 ${index + 1}`}人物小传`} fieldPath={`series_analysis.characters.${row.name || index}.profile`} onDiscuss={onDiscuss} />}</header><p>{row.profile}</p></div>)}</div></Section>
    <Section title="剧情篇章" meta={`${arcs.length} 个篇章`}><div className="formal-flat-item-grid">{arcs.map((row, index) => <div className="formal-flat-item" key={row.arc_id || index}><header><strong>{[row.arc_id, row.title].filter(Boolean).join(" · ") || `篇章 ${index + 1}`}</strong><span>{(row.episode_ids ?? []).join(" - ")}</span>{onDiscuss && <DiscussButton label={`${row.arc_id || `篇章 ${index + 1}`}剧情篇章`} fieldPath={`story_arcs.${row.arc_id || index}.synopsis`} onDiscuss={onDiscuss} />}</header><p>{row.synopsis}</p></div>)}</div></Section>
  </div>;
}

function ScreenplayFlatEditor({ artifact, onChange }: { artifact: AnyRecord; onChange: (value: AnyRecord) => void }) {
  function update(mutator: (value: AnyRecord) => void) { const next = clone(artifact); mutator(next); onChange(next); }
  const analysis = artifact.series_analysis ?? {};
  return <div className="formal-edit-form formal-flat-editor">
    <Field label="全剧梗概" multiline value={analysis.full_story_synopsis} onChange={(value) => update((next) => { next.series_analysis.full_story_synopsis = value; })} />
    <div className="formal-two-column"><Field label="全剧主题" value={(analysis.themes ?? []).join("、")} onChange={(value) => update((next) => { next.series_analysis.themes = splitTags(value); })} /><Field label="故事类型标签" value={(analysis.genre_tags ?? []).join("、")} onChange={(value) => update((next) => { next.series_analysis.genre_tags = splitTags(value).slice(0, 4); })} /></div>
    <Field label="故事世界" multiline value={analysis.story_world} onChange={(value) => update((next) => { next.series_analysis.story_world = value; })} />
    <Section title="分集梗概">{(artifact.episode_summaries ?? []).map((row: AnyRecord, index: number) => <div className="formal-flat-item" key={row.episode_id || index}><Field label={`${row.episode_id || `第 ${index + 1} 集`}标题`} value={row.title} onChange={(value) => update((next) => { next.episode_summaries[index].title = value; })} /><Field label="分集梗概" multiline value={row.synopsis} onChange={(value) => update((next) => { next.episode_summaries[index].synopsis = value; })} /></div>)}</Section>
    <Section title="主要人物">{(analysis.characters ?? []).map((row: AnyRecord, index: number) => <div className="formal-flat-item" key={row.name || index}><Field label={row.name || `人物 ${index + 1}`} multiline value={row.profile} onChange={(value) => update((next) => { next.series_analysis.characters[index].profile = value; })} /></div>)}</Section>
    <Section title="剧情篇章">{(artifact.story_arcs ?? []).map((row: AnyRecord, index: number) => <div className="formal-flat-item" key={row.arc_id || index}><Field label="篇章标题" value={row.title} onChange={(value) => update((next) => { next.story_arcs[index].title = value; })} /><Field label="篇章梗概" multiline value={row.synopsis} onChange={(value) => update((next) => { next.story_arcs[index].synopsis = value; })} /></div>)}</Section>
  </div>;
}

function StoryDetail({ analysis, arc }: { analysis: AnyRecord; arc: AnyRecord }) {
  return <div className="formal-detail"><Section title="全剧梗概"><p>{analysis.full_story_synopsis}</p></Section><div className="formal-two-column"><Section title="全剧主题"><TagList values={analysis.themes ?? []} /></Section><Section title="故事类型"><TagList values={analysis.genre_tags ?? []} /></Section></div>{analysis.story_world && <Section title="故事世界"><p>{analysis.story_world}</p></Section>}{arc && <Section title={arc.title || "剧情篇章"} meta={(arc.episode_ids ?? []).join(" - ")}><p>{arc.synopsis}</p></Section>}</div>;
}

function CharacterDetail({ value }: { value: AnyRecord }) { return value ? <div className="formal-detail"><Section title={value.name}><p>{value.profile}</p></Section></div> : null; }
function TextDetail({ title, subtitle, text }: { title?: string; subtitle?: string; text?: string }) { return <div className="formal-detail"><Section title={[title, subtitle].filter(Boolean).join(" · ")}><p>{text}</p></Section></div>; }

function DirectionOverview({ projectId, artifact, editable = false, flat = false, actions, onOpenDiscussion, onSaved }: { projectId: string; artifact: AnyRecord; editable?: boolean; flat?: boolean; actions?: ReactNode; onOpenDiscussion?: (target?: FormalDiscussionTarget) => void; onSaved?: (value: AnyRecord) => void }) {
  const normalized = () => ({
    schema_version: "series-project-direction/v3",
    direction_brief: String(artifact.direction_brief ?? ""),
    arc_guidance: clone(artifact.arc_guidance ?? []),
  });
  const [current, setCurrent] = useState<AnyRecord>(normalized);
  const [draft, setDraft] = useState<AnyRecord>(normalized);
  const [view, setView] = useState<"brief" | "arcs">("brief");
  const [editing, setEditing] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => {
    const value = { schema_version: "series-project-direction/v3", direction_brief: String(artifact.direction_brief ?? ""), arc_guidance: clone(artifact.arc_guidance ?? []) };
    setCurrent(value); setDraft(clone(value)); setEditing(false); setError("");
  }, [artifact]);
  function beginEdit() { setDraft(clone(current)); setEditing(true); setError(""); }
  function cancelEdit() { setDraft(clone(current)); setEditing(false); setError(""); }
  async function save() {
    setSaving(true); setError("");
    try {
      const saved = await saveSeriesProjectDirection(projectId, draft);
      setCurrent(saved); setDraft(clone(saved)); setEditing(false); onSaved?.(saved);
    } catch (saveError) { setError(messageOf(saveError, "正式导演指导保存失败")); }
    finally { setSaving(false); }
  }
  const rows = current.arc_guidance ?? [];
  return <div className={`formal-overview style-overview ${flat ? "flat-overview" : ""}`}>
    <header className="formal-overview-tabs">
      {!flat && <><button className={view === "brief" ? "active" : ""} onClick={() => setView("brief")}><Clapperboard size={14} />导演阐述</button>
      <button className={view === "arcs" ? "active" : ""} onClick={() => setView("arcs")}><BookOpen size={14} />篇章导演指导 <span>{rows.length}</span></button></>}
      {flat && <strong className="formal-overview-flat-label"><Clapperboard size={14} />完整导演指导</strong>}
      <div className="formal-overview-actions">
        {editable && (editing ? <><button title="取消修改" onClick={cancelEdit} disabled={saving}><X size={14} /></button><button className="primary-button" onClick={() => void save()} disabled={saving}>{saving ? <LoaderCircle className="spin" size={14} /> : <Save size={14} />}保存</button></> : <button onClick={beginEdit}><Pencil size={14} />编辑文字</button>)}
        {actions}
      </div>
    </header>
    <div className="style-overview-body">
      {error && <div className="formal-edit-error"><AlertTriangle size={15} />{error}</div>}
      {editing ? flat ? <DirectionFlatEditor artifact={draft} onChange={setDraft} /> : <DirectionEditor artifact={draft} view={view} onChange={setDraft} /> : flat ? <div className="formal-detail formal-flat-detail"><Section title="全集导演表达"><ReadableBrief text={current.direction_brief} onDiscuss={onOpenDiscussion} fieldPath="direction_brief" baseLabel="全集导演表达" /></Section><Section title="篇章导演指导" meta={`${rows.length} 条`}><ArcGuidance rows={rows} onDiscuss={onOpenDiscussion} /></Section></div> : view === "brief" ? <ReadableBrief text={current.direction_brief} /> : <ArcGuidance rows={rows} />}
    </div>
  </div>;
}

function DirectionFlatEditor({ artifact, onChange }: { artifact: AnyRecord; onChange: (value: AnyRecord) => void }) {
  function update(mutator: (value: AnyRecord) => void) { const next = clone(artifact); mutator(next); onChange(next); }
  return <div className="formal-edit-form formal-flat-editor"><Field label="全集导演表达" multiline value={artifact.direction_brief} onChange={(value) => update((next) => { next.direction_brief = value; })} />{(artifact.arc_guidance ?? []).map((row: AnyRecord, index: number) => <Section key={row.arc_id || index} title={`${row.arc_id || `ARC${String(index + 1).padStart(2, "0")} · 篇章导演指导`} `}><Field label="篇章导演指导" multiline value={row.guidance} onChange={(value) => update((next) => { next.arc_guidance[index].guidance = value; })} /></Section>)}</div>;
}

function DirectionEditor({ artifact, view, onChange }: { artifact: AnyRecord; view: "brief" | "arcs"; onChange: (value: AnyRecord) => void }) {
  function update(mutator: (value: AnyRecord) => void) { const next = clone(artifact); mutator(next); onChange(next); }
  if (view === "brief") return <div className="formal-edit-form"><Field label="项目导演总指导" multiline value={artifact.direction_brief} onChange={(value) => update((next) => { next.direction_brief = value; })} /></div>;
  const rows = artifact.arc_guidance ?? [];
  return <div className="formal-edit-form">
    {rows.map((row: AnyRecord, index: number) => <Section key={row.arc_id || index} title={`${row.arc_id || `ARC${String(index + 1).padStart(2, "0")}`} · 篇章导演指导`}>
      <Field label="导演指导" multiline value={row.guidance} onChange={(value) => update((next) => { next.arc_guidance[index].guidance = value; })} />
    </Section>)}
  </div>;
}

function ArcGuidance({ rows, onDiscuss }: { rows: AnyRecord[]; onDiscuss?: (target: FormalDiscussionTarget) => void }) {
  if (!rows.length) return <div className="series-catalog-empty"><BookOpen size={22} /><strong>当前没有篇章导演指导</strong></div>;
  return <div className="formal-detail">{rows.map((row, index) => { const arcId = row.arc_id || `ARC${String(index + 1).padStart(2, "0")}`; return <Section key={arcId} title={`${arcId} · 篇章导演指导`} discussion={{ fieldPath: `arc_guidance.${arcId}.guidance`, label: `${arcId}篇章导演指导` }} onDiscuss={onDiscuss}><p>{row.guidance}</p></Section>; })}</div>;
}

function ArtDirectionOverview({ projectId, artifact, editable = false, actions, onOpenDiscussion, onSaved }: { projectId: string; artifact: AnyRecord; editable?: boolean; actions?: ReactNode; onOpenDiscussion?: (target?: FormalDiscussionTarget) => void; onSaved?: (value: AnyRecord) => void }) {
  const normalized = () => ({ schema_version: "series-project-art-direction/v3", art_direction_brief: String(artifact.art_direction_brief ?? "") });
  const [current, setCurrent] = useState<AnyRecord>(normalized);
  const [draft, setDraft] = useState<AnyRecord>(normalized);
  const [editing, setEditing] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => {
    const value = { schema_version: "series-project-art-direction/v3", art_direction_brief: String(artifact.art_direction_brief ?? "") };
    setCurrent(value); setDraft(clone(value)); setEditing(false); setError("");
  }, [artifact]);
  async function save() {
    setSaving(true); setError("");
    try {
      const saved = await saveSeriesProjectArtDirection(projectId, draft);
      setCurrent(saved); setDraft(clone(saved)); setEditing(false); onSaved?.(saved);
    } catch (saveError) { setError(messageOf(saveError, "正式项目美术方案保存失败")); }
    finally { setSaving(false); }
  }
  return <div className="formal-overview style-overview">
    <header className="formal-overview-tabs">
      <button className="active"><Palette size={14} />项目美术总指导</button>
      <div className="formal-overview-actions">
        {editable && (editing ? <><button title="取消修改" onClick={() => { setDraft(clone(current)); setEditing(false); setError(""); }} disabled={saving}><X size={14} /></button><button className="primary-button" onClick={() => void save()} disabled={saving || !String(draft.art_direction_brief ?? "").trim()}>{saving ? <LoaderCircle className="spin" size={14} /> : <Save size={14} />}保存</button></> : <button onClick={() => { setDraft(clone(current)); setEditing(true); setError(""); }}><Pencil size={14} />编辑文字</button>)}
        {actions}
      </div>
    </header>
    <div className="style-overview-body">
      {error && <div className="formal-edit-error"><AlertTriangle size={15} />{error}</div>}
      {editing ? <div className="formal-edit-form"><Field label="项目美术总指导" multiline value={draft.art_direction_brief} onChange={(value) => setDraft({ ...draft, art_direction_brief: value })} /></div> : <ReadableBrief text={current.art_direction_brief} onDiscuss={onOpenDiscussion} fieldPath="art_direction_brief" baseLabel="项目美术总指导" />}
    </div>
  </div>;
}

function UnifiedIssues({ artifacts }: { artifacts: Record<string, AnyRecord | null> }) {
  const groups = useMemo(() => groupIssues(artifacts), [artifacts]);
  if (!groups.length) return <div className="series-catalog-empty"><BookOpen size={22} /><strong>当前没有待处理问题</strong><span>导演和美术正式结果中没有需要集中处理的事项。</span></div>;
  return <div className="coordination-issues"><header><div><AlertTriangle size={17} /><span><strong>{groups.length} 个统一问题</strong><small>按正式结果中的相同范围和描述合并</small></span></div></header><div>{groups.map((group, index) => <article className="coordination-issue" key={`${group.scope}-${index}`}><header><strong>{group.scope}</strong><span>{group.sources.map(sourceLabel).join(" · ")}</span></header><p>{group.description}</p><div>{group.items.map((item, itemIndex) => <section key={itemIndex}><strong>{sourceLabel(item.source)}</strong>{item.impact && <p>{item.impact}</p>}{item.review_question && <blockquote>{item.review_question}</blockquote>}</section>)}</div></article>)}</div></div>;
}

function Field({ label, value, multiline = false, onChange }: { label: string; value?: string; multiline?: boolean; onChange: (value: string) => void }) { return <label className="formal-edit-field"><span>{label}</span>{multiline ? <textarea value={value ?? ""} onChange={(event) => onChange(event.target.value)} /> : <input value={value ?? ""} onChange={(event) => onChange(event.target.value)} />}</label>; }
function ReadableBrief({ text, onDiscuss, fieldPath = "", baseLabel = "" }: { text?: string; onDiscuss?: (target: FormalDiscussionTarget) => void; fieldPath?: string; baseLabel?: string }) {
  const blocks = useMemo(() => {
    const rows = String(text || "").split(/\n+/).map((row) => row.trim()).filter(Boolean);
    const grouped: Array<{ title?: string; body: string[] }> = [];
    for (const row of rows) {
      const match = row.match(/^【([^】]+)】\s*(.*)$/);
      if (match) {
        grouped.push({ title: match[1], body: match[2] ? [match[2]] : [] });
      } else if (grouped.length && grouped[grouped.length - 1].title) {
        grouped[grouped.length - 1].body.push(row);
      } else {
        grouped.push({ body: [row] });
      }
    }
    return grouped;
  }, [text]);
  return <div className="readable-brief">{blocks.map((block, index) => {
    const label = block.title || (blocks.length === 1 && baseLabel ? baseLabel : `第 ${index + 1} 段`);
    return <section key={`${block.title || "paragraph"}-${index}`}>
      {(block.title || onDiscuss) && <header>{block.title && <h4>{block.title}</h4>}{onDiscuss && <DiscussButton label={label} fieldPath={`${fieldPath}${block.title ? `#${block.title}` : blocks.length > 1 ? `#${index + 1}` : ""}`} onDiscuss={onDiscuss} />}</header>}
      <p>{block.body.join("\n")}</p>
    </section>;
  })}</div>;
}
function Section({ title, meta, children, discussion, onDiscuss }: { title: string; meta?: string; children: ReactNode; discussion?: FormalDiscussionTarget; onDiscuss?: (target: FormalDiscussionTarget) => void }) { return <section className="formal-section"><header><strong>{title}</strong>{meta && <span>{meta}</span>}{discussion && onDiscuss && <DiscussButton label={discussion.label} fieldPath={discussion.fieldPath} onDiscuss={onDiscuss} />}</header>{children}</section>; }
function DiscussButton({ label, fieldPath, onDiscuss }: FormalDiscussionTarget & { onDiscuss: (target: FormalDiscussionTarget) => void }) { return <button className="formal-discuss-button" title={`引用到 Agent：${label}`} aria-label={`引用到 Agent：${label}`} onClick={() => onDiscuss({ label, fieldPath })}><MessageSquareText size={14} /></button>; }
function TagList({ values }: { values: unknown[] }) { return <div className="formal-tags">{values.map((value, index) => <span key={index}>{String(value)}</span>)}</div>; }
function LoadingState() { return <div className="series-catalog-empty"><LoaderCircle className="spin" size={22} /><strong>正在读取正式产物</strong></div>; }
function EmptyState({ error }: { error: string }) { return <div className="series-catalog-empty"><AlertTriangle size={22} /><strong>正式产物不可用</strong><span>{error}</span></div>; }
function rowKey(row: AnyRecord, index: number, view: string) { return String(row.arc_id || row.episode_id || row.name || `${view}-${index}`); }
function rowTitle(row: AnyRecord, index: number, view: string) { return row.title || row.name || row.episode_id || `${view === "episodes" ? "分集" : "条目"} ${index + 1}`; }
function rowMeta(row: AnyRecord, view: string) { if (view === "story") return (row.episode_ids ?? []).join(" - "); if (view === "episodes") return row.episode_id; return "人物小传"; }
function sourceLabel(source: string) { return ({ "series-direction": "导演定调", "series-art": "美术定调" } as Record<string, string>)[source] || source; }
function splitTags(value: string) { return [...new Set(value.split(/[，,、\n]/).map((item) => item.trim()).filter(Boolean))]; }
function clone<T>(value: T): T { return JSON.parse(JSON.stringify(value)); }
function messageOf(error: unknown, fallback: string) { return error instanceof Error ? error.message : fallback; }

function groupIssues(artifacts: Record<string, AnyRecord | null>) {
  const rows = Object.entries(artifacts).filter(([source]) => source !== "series-screenplay").flatMap(([source, artifact]) => (artifact?.issues ?? []).map((item: AnyRecord) => ({ ...item, source })));
  const groups = new Map<string, { scope: string; description: string; sources: string[]; items: AnyRecord[] }>();
  rows.forEach((item) => {
    const key = `${String(item.scope || "").trim()}\n${String(item.description || "").trim()}`;
    const current = groups.get(key) ?? { scope: item.scope || "待处理问题", description: item.description || "", sources: [] as string[], items: [] as AnyRecord[] };
    if (!current.sources.includes(item.source)) current.sources.push(item.source);
    current.items.push(item);
    groups.set(key, current);
  });
  return [...groups.values()];
}
