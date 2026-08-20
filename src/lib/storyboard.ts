export type VisualStandard = "" | "live_action" | "3d_guoman" | "2d_animation";

export const VISUAL_STANDARD_OPTIONS: Array<{ value: Exclude<VisualStandard, "">; label: string }> = [
  { value: "live_action", label: "写实影视" },
  { value: "3d_guoman", label: "3D 国漫" },
  { value: "2d_animation", label: "二维动画" },
];

export function visualStandardLabel(value: VisualStandard | string) {
  return VISUAL_STANDARD_OPTIONS.find((item) => item.value === value)?.label ?? "未设置";
}

export interface AnalysisOptions {
  genreProfile: string;
  directorProfile: string;
  targetShotSeconds: number;
  aspectRatio: string;
  contentType: string;
  contentLanguage: string;
  scriptPreparationMode: "production_ready" | "production_enrichment" | "structural_rewrite";
  visualStandard: VisualStandard;
  [key: string]: unknown;
}

export interface ScriptAnalysis {
  totalCharacters: number;
  options: AnalysisOptions;
  episodes: EpisodeResult[];
  warnings: string[];
}

export interface EpisodeResult {
  episodeId: string;
  title: string;
  logline: string;
  sourceText: string;
  characterCount: number;
  assets: unknown[];
  shots: unknown[];
  prompts: unknown[];
}

interface EpisodeChunk {
  episodeId: string;
  title: string;
  text: string;
}

export function buildScriptIndex(script: string, options: AnalysisOptions): ScriptAnalysis {
  const normalizedScript = script.trim();
  const episodes = splitEpisodes(normalizedScript).map(buildEpisodeIndex);

  return {
    totalCharacters: normalizedScript.length,
    options,
    episodes: episodes.length ? episodes : [buildEpisodeIndex({ episodeId: "EP01", title: "EP01", text: "" })],
    warnings: buildWarnings(normalizedScript),
  };
}

function splitEpisodes(script: string): EpisodeChunk[] {
  if (!script) return [{ episodeId: "EP01", title: "EP01", text: "" }];

  const matches = [...script.matchAll(/^第\s*([一二三四五六七八九十百\d]+)\s*集[^\n]*$/gm)];
  if (!matches.length) {
    return [{ episodeId: "EP01", title: "未确认分集", text: script }];
  }

  return matches.map((match, index) => {
    const start = match.index ?? 0;
    const end = matches[index + 1]?.index ?? script.length;
    const number = parseEpisodeNumber(match[1]) || index + 1;
    return {
      episodeId: toEpisodeId(number),
      title: match[0].trim(),
      text: script.slice(start, end).trim(),
    };
  });
}

function buildEpisodeIndex(episode: EpisodeChunk): EpisodeResult {
  return {
    episodeId: episode.episodeId,
    title: episode.title,
    logline: "",
    sourceText: episode.text,
    characterCount: episode.text.length,
    assets: [],
    shots: [],
    prompts: [],
  };
}

function buildWarnings(script: string) {
  const warnings: string[] = [];
  if (!script.trim()) warnings.push("尚未输入剧本。");
  if (script.length > 50000) warnings.push("输入超过 50000 字，建议接入后端任务队列和分段模型生成。");
  return warnings;
}

function parseEpisodeNumber(value: string) {
  if (/^\d+$/.test(value)) return Number(value);
  const digits: Record<string, number> = {
    一: 1,
    二: 2,
    三: 3,
    四: 4,
    五: 5,
    六: 6,
    七: 7,
    八: 8,
    九: 9,
    十: 10,
  };
  if (value === "十") return 10;
  if (value.startsWith("十")) return 10 + (digits[value.at(1) ?? ""] ?? 0);
  if (value.endsWith("十")) return (digits[value.at(0) ?? ""] ?? 1) * 10;
  if (value.includes("十")) {
    const [tens, ones] = value.split("十");
    return (digits[tens] ?? 1) * 10 + (digits[ones] ?? 0);
  }
  return digits[value] ?? 0;
}

function toEpisodeId(number: number) {
  return `EP${String(number).padStart(2, "0")}`;
}

export function formatJson(value: unknown) {
  return JSON.stringify(value, null, 2);
}
