import { AlertTriangle, BookOpen, Clapperboard, LoaderCircle, Palette, Pencil, Plus, Save, Trash2, UserRound, X } from "lucide-react";
import { useEffect, useMemo, useState, type ReactNode } from "react";
import { loadSeriesFormalArtifact, saveSeriesProjectArtDirection, saveSeriesProjectDirection, saveSeriesScreenplayAnalysis, type SeriesAgentStage, type SeriesArtifactName } from "../lib/agentRuntimeApi";

type AnyRecord = Record<string, any>;
export type CoordinationView = "screenplay" | "direction" | "issues";

const ARTIFACT_BY_STAGE: Record<Extract<SeriesAgentStage, "series-screenplay" | "series-direction" | "series-art">, SeriesArtifactName> = {
  "series-screenplay": "screenplay-analysis",
  "series-direction": "project-direction",
  "series-art": "project-art-direction",
};

export function SeriesFormalOverview({ projectId, stage, refreshToken = "", actions }: { projectId: string; stage: Extract<SeriesAgentStage, "series-screenplay" | "series-direction" | "series-art">; refreshToken?: string; actions?: ReactNode }) {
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
  if (stage === "series-screenplay") return <ScreenplayOverview projectId={projectId} artifact={artifact} editable actions={actions} onSaved={setArtifact} />;
  if (stage === "series-direction") return <DirectionOverview projectId={projectId} artifact={artifact} editable actions={actions} onSaved={setArtifact} />;
  return <ArtDirectionOverview projectId={projectId} artifact={artifact} editable actions={actions} onSaved={setArtifact} />;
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

function ScreenplayOverview({ projectId, artifact, editable = false, actions, onSaved }: { projectId: string; artifact: AnyRecord; editable?: boolean; actions?: ReactNode; onSaved?: (value: AnyRecord) => void }) {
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

  return <div className="formal-overview screenplay-overview">
    <header className="formal-overview-tabs">
      <button className={view === "story" ? "active" : ""} onClick={() => setView("story")}><BookOpen size={14} />故事总览</button>
      <button className={view === "episodes" ? "active" : ""} onClick={() => setView("episodes")}>分集梗概 <span>{episodes.length}</span></button>
      <button className={view === "characters" ? "active" : ""} onClick={() => setView("characters")}><UserRound size={14} />主要人物 <span>{characters.length}</span></button>
      <div className="formal-overview-actions">
        {editable && (editing ? <><button title="取消修改" onClick={cancelEdit} disabled={saving}><X size={14} /></button><button className="primary-button" onClick={() => void save()} disabled={saving}>{saving ? <LoaderCircle className="spin" size={14} /> : <Save size={14} />}保存</button></> : <button onClick={beginEdit}><Pencil size={14} />编辑文字</button>)}
        {actions}
      </div>
    </header>
    <div className="formal-overview-layout">
      <aside>{list.map((row: AnyRecord, index: number) => { const key = rowKey(row, index, view); return <button key={key} className={selected && key === rowKey(selected, selectedIndex, view) ? "active" : ""} onClick={() => { setSelectedId(key); setEditing(false); setError(""); }}><strong>{rowTitle(row, index, view)}</strong><small>{rowMeta(row, view)}</small></button>; })}</aside>
      <main>{error && <div className="formal-edit-error"><AlertTriangle size={15} />{error}</div>}{editing ? <ScreenplayEditor artifact={draft} view={view} selectedIndex={selectedIndex} onChange={setDraft} /> : view === "story" ? <StoryDetail analysis={analysis} arc={selected} /> : view === "episodes" ? <TextDetail title={selected?.episode_id} subtitle={selected?.title} text={selected?.synopsis} /> : <CharacterDetail value={selected} />}</main>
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

function StoryDetail({ analysis, arc }: { analysis: AnyRecord; arc: AnyRecord }) {
  return <div className="formal-detail"><Section title="全剧梗概"><p>{analysis.full_story_synopsis}</p></Section><div className="formal-two-column"><Section title="全剧主题"><TagList values={analysis.themes ?? []} /></Section><Section title="故事类型"><TagList values={analysis.genre_tags ?? []} /></Section></div>{analysis.story_world && <Section title="故事世界"><p>{analysis.story_world}</p></Section>}{arc && <Section title={arc.title || "剧情篇章"} meta={(arc.episode_ids ?? []).join(" - ")}><p>{arc.synopsis}</p></Section>}</div>;
}

function CharacterDetail({ value }: { value: AnyRecord }) { return value ? <div className="formal-detail"><Section title={value.name}><p>{value.profile}</p></Section></div> : null; }
function TextDetail({ title, subtitle, text }: { title?: string; subtitle?: string; text?: string }) { return <div className="formal-detail"><Section title={[title, subtitle].filter(Boolean).join(" · ")}><p>{text}</p></Section></div>; }

function DirectionOverview({ projectId, artifact, editable = false, actions, onSaved }: { projectId: string; artifact: AnyRecord; editable?: boolean; actions?: ReactNode; onSaved?: (value: AnyRecord) => void }) {
  const normalized = () => ({
    schema_version: "series-project-direction/v2",
    direction_brief: String(artifact.direction_brief ?? ""),
    performance_guidance: clone(artifact.performance_guidance ?? []),
  });
  const [current, setCurrent] = useState<AnyRecord>(normalized);
  const [draft, setDraft] = useState<AnyRecord>(normalized);
  const [view, setView] = useState<"brief" | "performance">("brief");
  const [editing, setEditing] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => {
    const value = { schema_version: "series-project-direction/v2", direction_brief: String(artifact.direction_brief ?? ""), performance_guidance: clone(artifact.performance_guidance ?? []) };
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
  const rows = current.performance_guidance ?? [];
  return <div className="formal-overview style-overview">
    <header className="formal-overview-tabs">
      <button className={view === "brief" ? "active" : ""} onClick={() => setView("brief")}><Clapperboard size={14} />导演阐述</button>
      <button className={view === "performance" ? "active" : ""} onClick={() => setView("performance")}><UserRound size={14} />阶段表演指导 <span>{rows.length}</span></button>
      <div className="formal-overview-actions">
        {editable && (editing ? <><button title="取消修改" onClick={cancelEdit} disabled={saving}><X size={14} /></button><button className="primary-button" onClick={() => void save()} disabled={saving}>{saving ? <LoaderCircle className="spin" size={14} /> : <Save size={14} />}保存</button></> : <button onClick={beginEdit}><Pencil size={14} />编辑文字</button>)}
        {actions}
      </div>
    </header>
    <div className="style-overview-body">
      {error && <div className="formal-edit-error"><AlertTriangle size={15} />{error}</div>}
      {editing ? <DirectionEditor artifact={draft} view={view} onChange={setDraft} /> : view === "brief" ? <ReadableBrief text={current.direction_brief} /> : <PerformanceGuidance rows={rows} />}
    </div>
  </div>;
}

function DirectionEditor({ artifact, view, onChange }: { artifact: AnyRecord; view: "brief" | "performance"; onChange: (value: AnyRecord) => void }) {
  function update(mutator: (value: AnyRecord) => void) { const next = clone(artifact); mutator(next); onChange(next); }
  if (view === "brief") return <div className="formal-edit-form"><Field label="项目导演总指导" multiline value={artifact.direction_brief} onChange={(value) => update((next) => { next.direction_brief = value; })} /></div>;
  const rows = artifact.performance_guidance ?? [];
  return <div className="formal-edit-form">
    {rows.map((row: AnyRecord, index: number) => <Section key={index} title={`阶段表演指导 ${index + 1}`}>
      <div className="formal-two-column"><Field label="人物" value={(row.characters ?? []).join("、")} onChange={(value) => update((next) => { next.performance_guidance[index].characters = splitTags(value); })} /><Field label="适用分集" value={(row.episode_ids ?? []).join("、")} onChange={(value) => update((next) => { next.performance_guidance[index].episode_ids = splitTags(value).map((item) => item.toUpperCase()); })} /></div>
      <Field label="表演指导" multiline value={row.guidance} onChange={(value) => update((next) => { next.performance_guidance[index].guidance = value; })} />
      <button title="删除这条指导" onClick={() => update((next) => { next.performance_guidance.splice(index, 1); })}><Trash2 size={14} />删除</button>
    </Section>)}
    <button onClick={() => update((next) => { next.performance_guidance.push({ characters: [], episode_ids: [], guidance: "" }); })}><Plus size={14} />增加阶段指导</button>
  </div>;
}

function PerformanceGuidance({ rows }: { rows: AnyRecord[] }) {
  if (!rows.length) return <div className="series-catalog-empty"><UserRound size={22} /><strong>当前没有单独的阶段表演指导</strong></div>;
  return <div className="formal-detail">{rows.map((row, index) => <Section key={index} title={(row.characters ?? []).join("、") || `指导 ${index + 1}`} meta={(row.episode_ids ?? []).join("、")}><p>{row.guidance}</p></Section>)}</div>;
}

function ArtDirectionOverview({ projectId, artifact, editable = false, actions, onSaved }: { projectId: string; artifact: AnyRecord; editable?: boolean; actions?: ReactNode; onSaved?: (value: AnyRecord) => void }) {
  const normalized = () => ({ schema_version: "series-project-art-direction/v2", art_direction_brief: String(artifact.art_direction_brief ?? "") });
  const [current, setCurrent] = useState<AnyRecord>(normalized);
  const [draft, setDraft] = useState<AnyRecord>(normalized);
  const [editing, setEditing] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => {
    const value = { schema_version: "series-project-art-direction/v2", art_direction_brief: String(artifact.art_direction_brief ?? "") };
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
      <button className="active"><Palette size={14} />项目美术方案</button>
      <div className="formal-overview-actions">
        {editable && (editing ? <><button title="取消修改" onClick={() => { setDraft(clone(current)); setEditing(false); setError(""); }} disabled={saving}><X size={14} /></button><button className="primary-button" onClick={() => void save()} disabled={saving || !String(draft.art_direction_brief ?? "").trim()}>{saving ? <LoaderCircle className="spin" size={14} /> : <Save size={14} />}保存</button></> : <button onClick={() => { setDraft(clone(current)); setEditing(true); setError(""); }}><Pencil size={14} />编辑文字</button>)}
        {actions}
      </div>
    </header>
    <div className="style-overview-body">
      {error && <div className="formal-edit-error"><AlertTriangle size={15} />{error}</div>}
      {editing ? <div className="formal-edit-form"><Field label="项目美术方案" multiline value={draft.art_direction_brief} onChange={(value) => setDraft({ ...draft, art_direction_brief: value })} /></div> : <ReadableBrief text={current.art_direction_brief} />}
    </div>
  </div>;
}

function UnifiedIssues({ artifacts }: { artifacts: Record<string, AnyRecord | null> }) {
  const groups = useMemo(() => groupIssues(artifacts), [artifacts]);
  if (!groups.length) return <div className="series-catalog-empty"><BookOpen size={22} /><strong>当前没有待处理问题</strong><span>导演和美术正式结果中没有需要集中处理的事项。</span></div>;
  return <div className="coordination-issues"><header><div><AlertTriangle size={17} /><span><strong>{groups.length} 个统一问题</strong><small>按正式结果中的相同范围和描述合并</small></span></div></header><div>{groups.map((group, index) => <article className="coordination-issue" key={`${group.scope}-${index}`}><header><strong>{group.scope}</strong><span>{group.sources.map(sourceLabel).join(" · ")}</span></header><p>{group.description}</p><div>{group.items.map((item, itemIndex) => <section key={itemIndex}><strong>{sourceLabel(item.source)}</strong>{item.impact && <p>{item.impact}</p>}{item.review_question && <blockquote>{item.review_question}</blockquote>}</section>)}</div></article>)}</div></div>;
}

function Field({ label, value, multiline = false, onChange }: { label: string; value?: string; multiline?: boolean; onChange: (value: string) => void }) { return <label className="formal-edit-field"><span>{label}</span>{multiline ? <textarea value={value ?? ""} onChange={(event) => onChange(event.target.value)} /> : <input value={value ?? ""} onChange={(event) => onChange(event.target.value)} />}</label>; }
function ReadableBrief({ text }: { text?: string }) { const blocks = useMemo(() => String(text || "").split(/\n+|(?=【[^】]+】)/).map((row) => row.trim()).filter(Boolean), [text]); return <div className="readable-brief">{blocks.map((block, index) => { const match = block.match(/^【([^】]+)】\s*/); return <section key={index}>{match && <h4>{match[1]}</h4>}<p>{block.replace(/^【[^】]+】\s*/, "")}</p></section>; })}</div>; }
function Section({ title, meta, children }: { title: string; meta?: string; children: ReactNode }) { return <section className="formal-section"><header><strong>{title}</strong>{meta && <span>{meta}</span>}</header>{children}</section>; }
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
