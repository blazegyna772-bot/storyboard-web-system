import { AlertTriangle, BookOpen, Clapperboard, LoaderCircle, Palette, UserRound } from "lucide-react";
import { useEffect, useMemo, useState, type ReactNode } from "react";
import { loadSeriesFormalArtifact, type SeriesAgentStage, type SeriesArtifactName } from "../lib/agentRuntimeApi";

type AnyRecord = Record<string, any>;

export function SeriesFormalOverview({ projectId, stage, refreshToken = "" }: { projectId: string; stage: Extract<SeriesAgentStage, "series-screenplay" | "series-direction" | "series-art">; refreshToken?: string }) {
  const [artifact, setArtifact] = useState<AnyRecord | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => {
    let disposed = false;
    setBusy(true);
    const name: SeriesArtifactName = stage === "series-screenplay" ? "screenplay-analysis" : stage === "series-direction" ? "project-direction" : "project-art-direction";
    void loadSeriesFormalArtifact<AnyRecord>(projectId, name).then((value) => { if (!disposed) setArtifact(value); }).catch((loadError) => { if (!disposed) setError(loadError instanceof Error ? loadError.message : "正式产物读取失败"); }).finally(() => { if (!disposed) setBusy(false); });
    return () => { disposed = true; };
  }, [projectId, refreshToken, stage]);
  if (busy && !artifact) return <div className="series-catalog-empty"><LoaderCircle className="spin" size={22} /><strong>正在读取正式产物</strong></div>;
  if (!artifact) return <div className="series-catalog-empty"><AlertTriangle size={22} /><strong>正式产物不可用</strong><span>{error}</span></div>;
  if (stage === "series-screenplay") return <ScreenplayOverview artifact={artifact} />;
  return <StyleOverview artifact={artifact} art={stage === "series-art"} />;
}

function ScreenplayOverview({ artifact }: { artifact: AnyRecord }) {
  const analysis = artifact.series_analysis ?? {};
  const chapters = artifact.chapters ?? [];
  const episodes = artifact.episode_summaries ?? [];
  const characters = analysis.characters ?? [];
  const [view, setView] = useState<"story" | "episodes" | "characters" | "issues">("story");
  const [selectedId, setSelectedId] = useState("");
  const list = view === "episodes" ? episodes : view === "characters" ? characters : view === "issues" ? artifact.issues ?? [] : chapters;
  const selected = list.find((row: AnyRecord, index: number) => rowKey(row, index, view) === selectedId) ?? list[0];
  useEffect(() => { setSelectedId(""); }, [view]);
  return <div className="formal-overview">
    <header className="formal-overview-tabs"><button className={view === "story" ? "active" : ""} onClick={() => setView("story")}><BookOpen size={14} />故事总览</button><button className={view === "episodes" ? "active" : ""} onClick={() => setView("episodes")}>分集梗概 <span>{episodes.length}</span></button><button className={view === "characters" ? "active" : ""} onClick={() => setView("characters")}><UserRound size={14} />人物 <span>{characters.length}</span></button><button className={view === "issues" ? "active" : ""} onClick={() => setView("issues")}><AlertTriangle size={14} />待核问题 <span>{(artifact.issues ?? []).length}</span></button></header>
    <div className="formal-overview-layout"><aside>{list.map((row: AnyRecord, index: number) => { const key = rowKey(row, index, view); return <button key={key} className={(selected && key === rowKey(selected, list.indexOf(selected), view)) ? "active" : ""} onClick={() => setSelectedId(key)}><strong>{rowTitle(row, index, view)}</strong><small>{rowMeta(row, view)}</small></button>; })}</aside><main>{view === "story" ? <StoryDetail analysis={analysis} chapter={selected} /> : view === "episodes" ? <TextDetail title={selected?.episode_id} subtitle={selected?.title} text={selected?.synopsis} /> : view === "characters" ? <CharacterDetail value={selected} /> : <IssueDetail value={selected} />}</main></div>
  </div>;
}

function StyleOverview({ artifact, art }: { artifact: AnyRecord; art: boolean }) {
  const brief = art ? artifact.art_direction_brief : artifact.direction_brief;
  const packages = art ? artifact.custom_style_packages ?? [] : [{ name: artifact.style_selection?.package_ref || "导演与摄影风格包", package_id: artifact.style_selection?.package_ref, design_rules: artifact.style_selection?.project_adjustment }];
  const selections = art ? Object.entries(artifact.style_selections ?? {}).map(([scope, value]) => ({ scope, ...(value as AnyRecord) })) : [];
  const issues = artifact.issues ?? [];
  const [view, setView] = useState<"brief" | "packages" | "issues">("brief");
  return <div className="formal-overview style-overview"><header className="formal-overview-tabs"><button className={view === "brief" ? "active" : ""} onClick={() => setView("brief")}>{art ? <Palette size={14} /> : <Clapperboard size={14} />}{art ? "美术总指导" : "导演总指导"}</button><button className={view === "packages" ? "active" : ""} onClick={() => setView("packages")}>风格包 <span>{packages.length + selections.length}</span></button><button className={view === "issues" ? "active" : ""} onClick={() => setView("issues")}><AlertTriangle size={14} />待核问题 <span>{issues.length}</span></button></header><div className="style-overview-body">{view === "brief" && <ReadableBrief text={brief} />}{view === "packages" && <div className="style-package-grid">{packages.map((item: AnyRecord, index: number) => <StylePackage key={item.package_id || index} value={item} />)}{selections.map((item: AnyRecord, index: number) => <StylePackage key={`${item.scope}-${index}`} value={item} />)}</div>}{view === "issues" && <div className="formal-issue-grid">{issues.map((item: AnyRecord, index: number) => <IssueDetail key={index} value={item} />)}</div>}</div></div>;
}

function StoryDetail({ analysis, chapter }: { analysis: AnyRecord; chapter: AnyRecord }) { return <div className="formal-detail"><Section title="故事概要"><p>{analysis.full_story_synopsis}</p></Section><div className="formal-two-column"><Section title="核心冲突"><p>{analysis.core_conflict}</p></Section><Section title="题材标签"><TagList values={analysis.themes ?? analysis.creative_positioning?.genre_tone_tags ?? []} /></Section></div>{chapter && <Section title={`${chapter.chapter_id} · ${chapter.title}`} meta={(chapter.episode_ids ?? []).join(" - ")}><p>{chapter.summary}</p></Section>}<Section title="世界规则"><div className="formal-rule-list">{(analysis.world_rules ?? []).map((row: AnyRecord, index: number) => <article key={index}><strong>{row.name}</strong><p>{row.description}</p><small>{row.story_impact}</small></article>)}</div></Section></div>; }
function CharacterDetail({ value }: { value: AnyRecord }) { if (!value) return null; return <div className="formal-detail"><Section title={value.name} meta={(value.aliases ?? []).join("、")}><p>{value.profile}</p></Section><div className="formal-two-column"><Section title="基本身份"><p>{value.basic_identity}</p></Section><Section title="剧情定位"><p>{value.story_positioning}</p></Section></div><Section title="表演与性格关键词"><TagList values={value.personality_tags ?? []} /></Section><Section title="家族与阵营"><div className="formal-rule-list">{(value.affiliations ?? []).map((row: AnyRecord, index: number) => <article key={index}><strong>{row.name}</strong><p>{row.summary}</p></article>)}</div></Section></div>; }
function IssueDetail({ value }: { value: AnyRecord }) { if (!value) return null; return <article className="formal-issue"><header><AlertTriangle size={15} /><strong>{value.scope || "待核问题"}</strong><span>{value.issue_type}</span></header><p>{value.description}</p>{value.impact && <small>影响：{value.impact}</small>}{value.review_question && <blockquote>{value.review_question}</blockquote>}</article>; }
function TextDetail({ title, subtitle, text }: { title?: string; subtitle?: string; text?: string }) { return <div className="formal-detail"><Section title={[title, subtitle].filter(Boolean).join(" · ")}><p>{text}</p></Section></div>; }
function ReadableBrief({ text }: { text?: string }) { const blocks = useMemo(() => String(text || "").split(/\n+|(?=【[^】]+】)/).map((row) => row.trim()).filter(Boolean), [text]); return <div className="readable-brief">{blocks.map((block, index) => { const match = block.match(/^【([^】]+)】\s*/); return <section key={index}>{match && <h4>{match[1]}</h4>}<p>{block.replace(/^【[^】]+】\s*/, "")}</p></section>; })}</div>; }
function StylePackage({ value }: { value: AnyRecord }) { return <article className="style-package"><header><strong>{value.name || scopeLabel(value.scope)}</strong><code>{value.package_id || value.package_ref || value.scope}</code></header><p>{value.design_rules || value.project_adjustment || value.description || "使用所选风格包的默认规则。"}</p>{value.prompt_prefix && <div><span>提示词前缀</span><pre>{value.prompt_prefix}</pre></div>}{value.avoid && <small>避免：{value.avoid}</small>}</article>; }
function Section({ title, meta, children }: { title: string; meta?: string; children: ReactNode }) { return <section className="formal-section"><header><strong>{title}</strong>{meta && <span>{meta}</span>}</header>{children}</section>; }
function TagList({ values }: { values: unknown[] }) { return <div className="formal-tags">{values.map((value, index) => <span key={index}>{String(value)}</span>)}</div>; }
function rowKey(row: AnyRecord, index: number, view: string) { return String(row.chapter_id || row.episode_id || row.name || row.scope || `${view}-${index}`); }
function rowTitle(row: AnyRecord, index: number, view: string) { return row.title || row.name || row.scope || row.episode_id || `${view === "issues" ? "问题" : "条目"} ${index + 1}`; }
function rowMeta(row: AnyRecord, view: string) { if (view === "story") return (row.episode_ids ?? []).join(" - "); if (view === "episodes") return row.episode_id; if (view === "characters") return row.basic_identity || (row.personality_tags ?? []).join(" · "); return row.issue_type || "需要核验"; }
function scopeLabel(scope: string) { return ({ character_asset: "人物资产风格", scene_asset: "场景资产风格", prop_asset: "道具资产风格", storyboard_visual: "故事板画面风格" } as Record<string, string>)[scope] || scope || "风格包"; }
