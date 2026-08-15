import { AlertTriangle, BookOpen, Clapperboard, LoaderCircle, Palette, UserRound } from "lucide-react";
import { useEffect, useMemo, useState, type ReactNode } from "react";
import { loadSeriesFormalArtifact, type SeriesAgentStage, type SeriesArtifactName } from "../lib/agentRuntimeApi";

type AnyRecord = Record<string, any>;
export type CoordinationView = "screenplay" | "direction" | "art" | "issues";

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
    void loadSeriesFormalArtifact<AnyRecord>(projectId, ARTIFACT_BY_STAGE[stage]).then((value) => { if (!disposed) setArtifact(value); }).catch((loadError) => { if (!disposed) setError(loadError instanceof Error ? loadError.message : "正式产物读取失败"); }).finally(() => { if (!disposed) setBusy(false); });
    return () => { disposed = true; };
  }, [projectId, refreshToken, stage]);
  if (busy && !artifact) return <LoadingState />;
  if (!artifact) return <EmptyState error={error} />;
  if (stage === "series-screenplay") return <ScreenplayOverview artifact={artifact} actions={actions} />;
  return <StyleOverview artifact={artifact} art={stage === "series-art"} actions={actions} />;
}

export function SeriesCoordinationOverview({ projectId, view, refreshToken = "" }: { projectId: string; view: CoordinationView; refreshToken?: string }) {
  const [artifacts, setArtifacts] = useState<Record<string, AnyRecord | null>>({});
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    let disposed = false;
    setBusy(true);
    const entries = Object.entries(ARTIFACT_BY_STAGE);
    void Promise.all(entries.map(async ([stage, name]) => {
      try { return [stage, await loadSeriesFormalArtifact<AnyRecord>(projectId, name)] as const; }
      catch { return [stage, null] as const; }
    })).then((rows) => { if (!disposed) setArtifacts(Object.fromEntries(rows)); }).finally(() => { if (!disposed) setBusy(false); });
    return () => { disposed = true; };
  }, [projectId, refreshToken]);

  if (busy && !Object.keys(artifacts).length) return <LoadingState />;
  if (view === "issues") return <UnifiedIssues artifacts={artifacts} />;
  const stage = view === "screenplay" ? "series-screenplay" : view === "direction" ? "series-direction" : "series-art";
  const artifact = artifacts[stage];
  if (!artifact) return <EmptyState error="该项正式结果尚未确认。可切换到对应页运行或审核 Agent。" />;
  return view === "screenplay" ? <ScreenplayOverview artifact={artifact} /> : <StyleOverview artifact={artifact} art={view === "art"} />;
}

function ScreenplayOverview({ artifact, actions }: { artifact: AnyRecord; actions?: ReactNode }) {
  const analysis = artifact.series_analysis ?? {};
  const chapters = artifact.chapters ?? [];
  const episodes = artifact.episode_summaries ?? [];
  const characters = analysis.characters ?? [];
  const [view, setView] = useState<"story" | "episodes" | "characters">("story");
  const [selectedId, setSelectedId] = useState("");
  const list = view === "episodes" ? episodes : view === "characters" ? characters : chapters;
  const selected = list.find((row: AnyRecord, index: number) => rowKey(row, index, view) === selectedId) ?? list[0];
  useEffect(() => { setSelectedId(""); }, [view]);
  return <div className="formal-overview screenplay-overview">
    <header className="formal-overview-tabs"><button className={view === "story" ? "active" : ""} onClick={() => setView("story")}><BookOpen size={14} />故事总览</button><button className={view === "episodes" ? "active" : ""} onClick={() => setView("episodes")}>分集梗概 <span>{episodes.length}</span></button><button className={view === "characters" ? "active" : ""} onClick={() => setView("characters")}><UserRound size={14} />主要人物 <span>{characters.length}</span></button>{actions && <div className="formal-overview-actions">{actions}</div>}</header>
    <div className="formal-overview-layout"><aside>{list.map((row: AnyRecord, index: number) => { const key = rowKey(row, index, view); return <button key={key} className={(selected && key === rowKey(selected, list.indexOf(selected), view)) ? "active" : ""} onClick={() => setSelectedId(key)}><strong>{rowTitle(row, index, view)}</strong><small>{rowMeta(row, view)}</small></button>; })}</aside><main>{view === "story" ? <StoryDetail analysis={analysis} chapter={selected} /> : view === "episodes" ? <TextDetail title={selected?.episode_id} subtitle={selected?.title} text={selected?.synopsis} /> : <CharacterDetail value={selected} />}</main></div>
  </div>;
}

function StyleOverview({ artifact, art, actions }: { artifact: AnyRecord; art: boolean; actions?: ReactNode }) {
  const brief = art ? artifact.art_direction_brief : artifact.direction_brief;
  const selectedPackages = art
    ? Object.entries(artifact.style_selections ?? {}).map(([scope, value]) => ({ scope, ...(value as AnyRecord) }))
    : [{ scope: "direction", name: "导演与摄影风格包", ...(artifact.style_selection ?? {}) }];
  const definitions = new Map<string, AnyRecord>((artifact.custom_style_packages ?? []).map((item: AnyRecord) => [String(item.package_id), item]));
  const packages = selectedPackages.map((selection: AnyRecord) => ({ ...(definitions.get(selection.package_ref) ?? {}), ...selection, selected: true }));
  const extraPackages = (artifact.custom_style_packages ?? []).filter((item: AnyRecord) => !selectedPackages.some((selection: AnyRecord) => selection.package_ref === item.package_id));
  const [view, setView] = useState<"packages" | "brief">("packages");
  return <div className="formal-overview style-overview">
    <header className="formal-overview-tabs"><button className={view === "packages" ? "active" : ""} onClick={() => setView("packages")}>{art ? <Palette size={14} /> : <Clapperboard size={14} />}{art ? "当前美术风格包" : "当前导演风格包"} <span>{packages.length}</span></button><button className={view === "brief" ? "active" : ""} onClick={() => setView("brief")}>{art ? "美术阐述" : "导演阐述"}</button>{actions && <div className="formal-overview-actions">{actions}</div>}</header>
    <div className="style-overview-body">{view === "packages" && <><div className="style-package-grid primary">{packages.map((item: AnyRecord, index: number) => <StylePackage key={`${item.scope}-${item.package_ref}-${index}`} value={item} />)}</div>{extraPackages.length > 0 && <details className="style-package-extra"><summary>其他项目专用包（{extraPackages.length}）</summary><div className="style-package-grid">{extraPackages.map((item: AnyRecord, index: number) => <StylePackage key={item.package_id || index} value={item} />)}</div></details>}</>}{view === "brief" && <ReadableBrief text={brief} />}</div>
  </div>;
}

function UnifiedIssues({ artifacts }: { artifacts: Record<string, AnyRecord | null> }) {
  const groups = useMemo(() => groupIssues(artifacts), [artifacts]);
  if (!groups.length) return <div className="series-catalog-empty"><BookOpen size={22} /><strong>当前没有待处理问题</strong><span>三个正式结果中未发现需要集中处理的事项。</span></div>;
  return <div className="coordination-issues"><header><div><AlertTriangle size={17} /><span><strong>{groups.length} 个统一问题</strong><small>相同问题已合并，集中查看对剧情、导演和美术的影响</small></span></div></header><div>{groups.map((group, index) => <article className="coordination-issue" key={`${group.scope}-${index}`}><header><strong>{group.scope}</strong><span>{group.sources.map(sourceLabel).join(" · ")}</span></header><p>{group.description}</p><div>{group.items.map((item, itemIndex) => <section key={itemIndex}><strong>{sourceLabel(item.source)}</strong>{item.impact && <p>{item.impact}</p>}{item.review_question && <blockquote>{item.review_question}</blockquote>}</section>)}</div></article>)}</div></div>;
}

function StoryDetail({ analysis, chapter }: { analysis: AnyRecord; chapter: AnyRecord }) {
  const positioning = analysis.creative_positioning ?? {};
  return <div className="formal-detail"><Section title="故事概要"><p>{analysis.full_story_synopsis}</p></Section><div className="formal-two-column"><Section title="核心冲突"><p>{analysis.core_conflict}</p></Section><Section title="创作定位"><div className="formal-positioning"><TagList values={positioning.genre_tone_tags ?? []} />{positioning.target_audience && <p>{positioning.target_audience}</p>}{positioning.world_background && <p>{positioning.world_background}</p>}</div></Section></div>{(analysis.themes ?? []).length > 0 && <details className="formal-secondary"><summary>全剧主题</summary><TagList values={analysis.themes} /></details>}{chapter && <Section title={`${chapter.title || "剧情阶段"}`} meta={(chapter.episode_ids ?? []).join(" - ")}><p>{chapter.summary}</p></Section>}<Section title="世界规则"><div className="formal-rule-list">{(analysis.world_rules ?? []).map((row: AnyRecord, index: number) => <article key={index}><strong>{row.name}</strong><p>{row.description}</p><small>{row.story_impact}</small></article>)}</div></Section></div>;
}

function CharacterDetail({ value }: { value: AnyRecord }) {
  if (!value) return null;
  const identity = value.basic_identity ?? {};
  const identityRows = typeof identity === "string" ? [{ label: "身份", value: identity }] : [
    ["性别", identity.gender], ["表面年龄", identity.apparent_age], ["实际年龄", identity.actual_age], ["物种 / 特殊身份", identity.species_or_identity], ["职业 / 地位", identity.occupation_or_status],
  ].filter((row) => row[1]).map(([label, rowValue]) => ({ label, value: rowValue }));
  return <div className="formal-detail"><Section title={value.name} meta={(value.aliases ?? []).join("、")}><p>{value.profile}</p></Section><div className="formal-two-column"><Section title="基本身份"><div className="formal-identity-grid">{identityRows.map((row) => <div key={row.label}><span>{row.label}</span><strong>{String(row.value)}</strong></div>)}</div></Section><Section title="剧情定位"><p>{value.story_positioning}</p></Section></div><Section title="性格与行为倾向"><TagList values={value.personality_tags ?? []} /></Section><Section title="家族与阵营"><div className="formal-rule-list">{(value.affiliations ?? []).map((row: AnyRecord, index: number) => <article key={index}><strong>{row.name}</strong><p>{row.summary}</p></article>)}</div></Section></div>;
}

function TextDetail({ title, subtitle, text }: { title?: string; subtitle?: string; text?: string }) { return <div className="formal-detail"><Section title={[title, subtitle].filter(Boolean).join(" · ")}><p>{text}</p></Section></div>; }
function ReadableBrief({ text }: { text?: string }) { const blocks = useMemo(() => String(text || "").split(/\n+|(?=【[^】]+】)/).map((row) => row.trim()).filter(Boolean), [text]); return <div className="readable-brief">{blocks.map((block, index) => { const match = block.match(/^【([^】]+)】\s*/); return <section key={index}>{match && <h4>{match[1]}</h4>}<p>{block.replace(/^【[^】]+】\s*/, "")}</p></section>; })}</div>; }
function StylePackage({ value }: { value: AnyRecord }) { return <article className="style-package selected"><header><div><span>{scopeLabel(value.scope)}</span><strong>{value.name || value.package_ref || "当前风格包"}</strong></div><code>{value.package_ref || value.package_id}</code></header>{value.project_keywords && <div className="style-keywords"><span>项目命中标签</span><p>{value.project_keywords}</p></div>}{value.project_adjustment && <p>{value.project_adjustment}</p>}{value.design_rules && <details><summary>执行规则</summary><p>{value.design_rules}</p></details>}{(value.prompt_prefix || value.avoid) && <details><summary>模型装配内容</summary>{value.prompt_prefix && <pre>{value.prompt_prefix}</pre>}{value.avoid && <small>避免：{value.avoid}</small>}</details>}</article>; }
function Section({ title, meta, children }: { title: string; meta?: string; children: ReactNode }) { return <section className="formal-section"><header><strong>{title}</strong>{meta && <span>{meta}</span>}</header>{children}</section>; }
function TagList({ values }: { values: unknown[] }) { return <div className="formal-tags">{values.map((value, index) => <span key={index}>{String(value)}</span>)}</div>; }
function LoadingState() { return <div className="series-catalog-empty"><LoaderCircle className="spin" size={22} /><strong>正在读取正式产物</strong></div>; }
function EmptyState({ error }: { error: string }) { return <div className="series-catalog-empty"><AlertTriangle size={22} /><strong>正式产物不可用</strong><span>{error}</span></div>; }
function rowKey(row: AnyRecord, index: number, view: string) { return String(row.chapter_id || row.episode_id || row.name || `${view}-${index}`); }
function rowTitle(row: AnyRecord, index: number, view: string) { return row.title || row.name || row.episode_id || `${view === "episodes" ? "分集" : "条目"} ${index + 1}`; }
function rowMeta(row: AnyRecord, view: string) { if (view === "story") return (row.episode_ids ?? []).join(" - "); if (view === "episodes") return row.episode_id; if (view === "characters") { const identity = row.basic_identity; return typeof identity === "string" ? identity : identity?.occupation_or_status || row.story_positioning || (row.personality_tags ?? []).join(" · "); } return ""; }
function scopeLabel(scope: string) { return ({ direction: "导演与摄影", character_asset: "人物资产", scene_asset: "场景资产", prop_asset: "道具资产", storyboard_visual: "故事板画面" } as Record<string, string>)[scope] || scope || "风格包"; }
function sourceLabel(source: string) { return ({ "series-screenplay": "剧本分析", "series-direction": "导演定调", "series-art": "美术定调" } as Record<string, string>)[source] || source; }

function groupIssues(artifacts: Record<string, AnyRecord | null>) {
  const rows = Object.entries(artifacts).flatMap(([source, artifact]) => (artifact?.issues ?? []).map((item: AnyRecord) => ({ ...item, source })));
  const groups = new Map<string, { scope: string; description: string; sources: string[]; items: AnyRecord[] }>();
  rows.forEach((item) => {
    const sourceSignature = (item.source_locations ?? []).map((row: AnyRecord) => `${row.episode_id || ""}:${row.scene_id || ""}`).sort().join("|");
    const issueText = `${item.scope}${item.description}`;
    const semanticKey = issueText.includes("爷爷") && issueText.includes("死亡") ? "grandfather-death"
      : issueText.includes("EP19") && issueText.includes("在场人物") ? "ep19-cast"
        : issueText.includes("EP20") && (issueText.includes("终局") || issueText.includes("结局")) ? "ep20-coverage"
          : issueText.includes("EP02") && issueText.includes("内外景") ? "ep02-location-type"
            : "";
    const concepts = ["死亡", "在场人物", "终局", "内外景", "身份", "状态", "连续性"].filter((word) => issueText.includes(word)).join("-");
    const key = semanticKey || (sourceSignature && concepts ? `${sourceSignature}:${concepts}` : String(item.scope || item.description).replace(/[\s，。；：、/·-]/g, "").slice(0, 36));
    const current = groups.get(key) ?? { scope: item.scope || "待核问题", description: item.description || "", sources: [] as string[], items: [] as AnyRecord[] };
    if (!current.sources.includes(item.source)) current.sources.push(item.source);
    current.items.push(item);
    groups.set(key, current);
  });
  return [...groups.values()];
}
