import { useEffect, useMemo, useRef, useState, type ClipboardEvent, type KeyboardEvent, type PointerEvent, type ReactNode } from "react";
import {
  AlertTriangle,
  Check,
  CheckCircle2,
  Edit3,
  Eye,
  FileText,
  ListChecks,
  Plus,
  RefreshCcw,
  Save,
  Settings2,
  SkipForward,
  Upload,
  X,
} from "lucide-react";
import {
  defaultEpisodeSplitRules,
  countEpisodeTemplateMatches,
  episodeTemplateToPattern,
  formatEpisodeSplitPreview,
  normalizeEpisodeSplitRules,
  splitScriptIntoEpisodes,
  type EpisodeSplitPreviewData,
  type EpisodeSplitRule,
} from "../lib/episodeSplit";
import type { ScriptAnalysis } from "../lib/storyboard";
import type { ScriptFormatCheckResult, ScriptFormatEpisodeResult } from "../lib/scriptCheckApi";
import type { ScriptImportResult } from "../lib/scriptImportApi";

type ScriptStage = "split" | "quality";

const splitStageKeyPrefix = "script-check-stage-v1:";

export function ScriptRuleConfigDialog({
  episodeSplitRules,
  onEpisodeSplitRulesChange,
  onClose,
  script = "",
}: {
  episodeSplitRules: EpisodeSplitRule[];
  onEpisodeSplitRulesChange: (rules: EpisodeSplitRule[]) => void;
  onClose: () => void;
  script?: string;
}) {
  const [dialogPosition, setDialogPosition] = useState({ x: 0, y: 0 });
  const [dragStart, setDragStart] = useState<{ pointerId: number; x: number; y: number; originX: number; originY: number } | null>(null);

  function updateEpisodeRule(ruleId: string, patch: Partial<EpisodeSplitRule>) {
    onEpisodeSplitRulesChange(episodeSplitRules.map((rule) => (rule.id === ruleId ? { ...rule, ...patch } : rule)));
  }

  function addEpisodeRule() {
    onEpisodeSplitRulesChange([
      ...episodeSplitRules,
      {
        id: `episode-custom-${Date.now()}`,
        name: "自定义分集规则",
        template: "第[]章第[]集",
        pattern: episodeTemplateToPattern("第[]章第[]集"),
        description: "用 [] 代表数字，程序自动识别阿拉伯数字和中文数字。",
        enabled: true,
      },
    ]);
  }

  function startDrag(event: PointerEvent<HTMLElement>) {
    if (event.button !== 0) return;
    if ((event.target as HTMLElement).closest("button,input,select,textarea")) return;
    event.currentTarget.setPointerCapture(event.pointerId);
    setDragStart({ pointerId: event.pointerId, x: event.clientX, y: event.clientY, originX: dialogPosition.x, originY: dialogPosition.y });
  }

  function moveDrag(event: PointerEvent<HTMLElement>) {
    if (!dragStart || dragStart.pointerId !== event.pointerId) return;
    setDialogPosition({
      x: dragStart.originX + event.clientX - dragStart.x,
      y: dragStart.originY + event.clientY - dragStart.y,
    });
  }

  function endDrag() {
    setDragStart(null);
  }

  return (
    <div className="modal-overlay script-rule-overlay" role="dialog" aria-modal="true" aria-label="校检规则配置">
      <article className="modal-panel script-rule-modal" style={{ transform: `translate(${dialogPosition.x}px, ${dialogPosition.y}px)` }}>
        <div className="drawer-header draggable-modal-header" onPointerDown={startDrag} onPointerMove={moveDrag} onPointerUp={endDrag} onPointerCancel={endDrag}>
          <div className="panel-title">
            <Edit3 size={18} />
            <span>分集标记配置</span>
          </div>
          <button onClick={onClose} title="关闭">
            <X size={18} />
          </button>
        </div>
        <div className="script-rule-scroll-area">
          <RulePanel title="分集标记样式" summary={`${episodeSplitRules.filter((rule) => rule.enabled).length} / ${episodeSplitRules.length} 启用`}>
            <div className="script-rule-template-help">直接填写剧本中看到的标记样式，用 <code>[]</code> 代表可变数字，例如 <code>第[]章第[]集</code>。</div>
            <div className="script-rule-list">
              {episodeSplitRules.map((rule, index) => (
                <article key={rule.id} className="script-rule-item episode-rule-config-card">
                  <RuleIndex index={index + 1} enabled={rule.enabled} />
                  <label className="rule-enabled" title="启用">
                    <input type="checkbox" checked={rule.enabled} onChange={(event) => updateEpisodeRule(rule.id, { enabled: event.target.checked })} />
                  </label>
                  <label title="规则名">
                    <input value={rule.name} onChange={(event) => updateEpisodeRule(rule.id, { name: event.target.value })} />
                  </label>
                  <label className="rule-description" title="分集标记样式">
                    <textarea
                      value={rule.template ?? ""}
                      placeholder="例如：第[]章第[]集"
                      onChange={(event) => {
                        const template = event.target.value;
                        updateEpisodeRule(rule.id, { template, pattern: episodeTemplateToPattern(template) });
                      }}
                      spellCheck={false}
                    />
                    <small>{rule.template ? `当前全文匹配 ${countEpisodeTemplateMatches(script, rule.template)} 处` : "请填写包含 [] 的分集标记。"}</small>
                  </label>
                </article>
              ))}
            </div>
          </RulePanel>
        </div>
        <div className="modal-actions">
          <button onClick={addEpisodeRule}>
            <Plus size={16} />
            添加样式
          </button>
          <button onClick={() => onEpisodeSplitRulesChange(defaultEpisodeSplitRules)}>
            <RefreshCcw size={16} />
            读取默认
          </button>
          <button className="primary-button" onClick={onClose}>
            <CheckCircle2 size={16} />
            完成
          </button>
        </div>
      </article>
    </div>
  );
}

export function ScriptWorkspace({
  projectId,
  script,
  analysis,
  episodeSplitRules,
  onEpisodeFileUpload,
  onBatchEpisodeUpload,
  onConvertScriptFile,
  onRunScriptCheck,
  onAdoptScriptCheck,
  onSkipScriptCheck,
  onLoadScriptCheck,
  onSaveFormattedEpisode,
  onRetryFormattedEpisode,
  onPendingDecisionChange,
  onOpenRuleConfig,
  onEpisodeSplitRulesChange,
  onConfirmSplitScript,
}: {
  projectId: string;
  script: string;
  analysis: ScriptAnalysis;
  episodeSplitRules: EpisodeSplitRule[];
  onEpisodeFileUpload: (file: File | undefined, mode: "append" | "replace", episodeNumber: number) => Promise<void>;
  onBatchEpisodeUpload: (files: FileList | null) => Promise<void>;
  onConvertScriptFile: (file: File) => Promise<ScriptImportResult>;
  onRunScriptCheck: () => Promise<ScriptFormatCheckResult>;
  onAdoptScriptCheck: (episodes: Array<{ episodeId: string; script: string; llmError?: string }>, promptId: string) => Promise<ScriptFormatCheckResult>;
  onSkipScriptCheck: () => Promise<ScriptFormatCheckResult>;
  onLoadScriptCheck: () => Promise<ScriptFormatCheckResult | null>;
  onSaveFormattedEpisode: (episodeId: string, script: string) => Promise<ScriptFormatCheckResult>;
  onRetryFormattedEpisode: (episodeId: string) => Promise<ScriptFormatEpisodeResult>;
  onPendingDecisionChange: (pending: boolean) => void;
  onOpenRuleConfig: () => void;
  onEpisodeSplitRulesChange: (rules: EpisodeSplitRule[]) => void;
  onConfirmSplitScript: (nextScript: string) => Promise<void>;
}) {
  const storageSuffix = projectId || "local";
  const [stage, setStage] = useState<ScriptStage>(() => loadStage(storageSuffix));
  const [episodeImportMode, setEpisodeImportMode] = useState<"append" | "replace" | "batch">("append");
  const [episodeNumberDraft, setEpisodeNumberDraft] = useState(1);
  const [splitSource, setSplitSource] = useState(script);
  const [splitFileName, setSplitFileName] = useState(script ? "当前项目剧本" : "");
  const [selectedSplitIndex, setSelectedSplitIndex] = useState(0);
  const [formatCheckResult, setFormatCheckResult] = useState<ScriptFormatCheckResult | null>(null);
  const [qualityEpisodeId, setQualityEpisodeId] = useState("EP01");
  const [formattedDrafts, setFormattedDrafts] = useState<Record<string, string>>({});
  const [runningFormatAction, setRunningFormatAction] = useState<"adopt" | "check" | "retry" | "skip" | "">("");
  const [isLoadingFormatCheck, setIsLoadingFormatCheck] = useState(false);
  const [isSavingFormatDraft, setIsSavingFormatDraft] = useState(false);
  const [isConfirmingSplit, setIsConfirmingSplit] = useState(false);
  const [formatCheckError, setFormatCheckError] = useState("");
  const splitPreview = useMemo(() => splitScriptIntoEpisodes(splitSource, episodeSplitRules), [splitSource, episodeSplitRules]);
  const activeSplitEpisode = splitPreview.episodes[selectedSplitIndex] ?? splitPreview.episodes[0];

  useEffect(() => {
    setStage(loadStage(storageSuffix));
    setSplitSource(script);
    setSplitFileName(script ? "当前项目剧本" : "");
    setFormatCheckResult(null);
    setFormattedDrafts({});
    setFormatCheckError("");
    setIsLoadingFormatCheck(true);
    void onLoadScriptCheck()
      .then((result) => {
        applyFormatResult(result);
        if (!result) setStage("split");
      })
      .catch((error) => setFormatCheckError(error instanceof Error ? error.message : "读取校检稿失败。"))
      .finally(() => setIsLoadingFormatCheck(false));
  }, [storageSuffix, script]);

  useEffect(() => {
    window.localStorage.setItem(splitStageKeyPrefix + storageSuffix, stage);
  }, [stage, storageSuffix]);

  useEffect(() => {
    if (selectedSplitIndex >= splitPreview.episodes.length) {
      setSelectedSplitIndex(Math.max(0, splitPreview.episodes.length - 1));
    }
  }, [selectedSplitIndex, splitPreview.episodes.length]);

  useEffect(() => {
    onPendingDecisionChange(Boolean(runningFormatAction) || Boolean(formatCheckResult && !formatCheckResult.savedAt));
  }, [formatCheckResult, onPendingDecisionChange, runningFormatAction]);

  async function importWholeScript(file: File | undefined) {
    if (!file) return;
    setFormatCheckError("");
    try {
      const imported = await onConvertScriptFile(file);
      setSplitFileName(imported.filename);
      setSplitSource(imported.text);
      setSelectedSplitIndex(0);
      setStage("split");
    } catch (error) {
      setFormatCheckError(error instanceof Error ? error.message : "剧本文件转换失败。");
    }
  }

  async function confirmCurrentSplit(nextStep: "skip" | "check") {
    if (!splitPreview.episodes.length) return;
    setIsConfirmingSplit(true);
    try {
      await onConfirmSplitScript(formatEpisodeSplitPreview(splitPreview));
      setSplitFileName("当前项目剧本");
      setFormatCheckResult(null);
      setFormattedDrafts({});
      setFormatCheckError("");
      if (nextStep === "skip") {
        applyFormatResult(await onSkipScriptCheck());
      } else {
        setStage("quality");
        await runScriptCheck();
      }
    } catch (error) {
      setFormatCheckError(error instanceof Error ? error.message : "分集确认失败。");
    } finally {
      setIsConfirmingSplit(false);
    }
  }

  function updateSplitEpisodeText(index: number, value: string) {
    const nextEpisodes = splitPreview.episodes.map((episode, episodeIndex) => episodeIndex === index ? { ...episode, text: value } : episode);
    setSplitSource(formatEpisodeSplitPreview({ episodes: nextEpisodes, warnings: [] }));
  }

  async function runScriptCheck() {
    setStage("quality");
    setRunningFormatAction("check");
    setFormatCheckError("");
    try {
      applyFormatResult(await onRunScriptCheck());
    } catch (error) {
      setFormatCheckResult(null);
      setFormatCheckError(error instanceof Error ? error.message : "校检失败。");
    } finally {
      setRunningFormatAction("");
    }
  }

  async function skipScriptCheck() {
    setRunningFormatAction("skip");
    setFormatCheckError("");
    try {
      applyFormatResult(await onSkipScriptCheck());
    } catch (error) {
      setFormatCheckError(error instanceof Error ? error.message : "跳过校检失败。");
    } finally {
      setRunningFormatAction("");
    }
  }

  async function adoptScriptCheck() {
    if (!formatCheckResult) return;
    setRunningFormatAction("adopt");
    setFormatCheckError("");
    try {
      applyFormatResult(await onAdoptScriptCheck(
        formatCheckResult.episodes.map((episode) => ({
          episodeId: episode.episodeId,
          script: formattedDrafts[episode.episodeId] ?? episode.formattedScript,
          llmError: (formattedDrafts[episode.episodeId] ?? episode.formattedScript) === episode.formattedScript ? episode.llmError : "",
        })),
        formatCheckResult.promptId,
      ));
    } catch (error) {
      setFormatCheckError(error instanceof Error ? error.message : "采用校检稿失败。");
    } finally {
      setRunningFormatAction("");
    }
  }

  async function retryFormattedEpisode() {
    const episodeId = qualityEpisodeId || formatCheckResult?.episodes.find((episode) => episode.status === "fail")?.episodeId;
    if (!episodeId || !formatCheckResult) return;
    setRunningFormatAction("retry");
    setFormatCheckError("");
    try {
      const retriedEpisode = await onRetryFormattedEpisode(episodeId);
      setFormatCheckResult(mergeRetriedEpisode(formatCheckResult, retriedEpisode));
      setFormattedDrafts((current) => ({ ...current, [episodeId]: retriedEpisode.formattedScript }));
    } catch (error) {
      setFormatCheckError(error instanceof Error ? error.message : "单集重试失败。");
    } finally {
      setRunningFormatAction("");
    }
  }

  function applyFormatResult(result: ScriptFormatCheckResult | null) {
    setFormatCheckResult(result);
    setFormattedDrafts(Object.fromEntries((result?.episodes ?? []).map((episode) => [episode.episodeId, episode.formattedScript])));
    const firstEpisodeId = result?.episodes[0]?.episodeId;
    if (firstEpisodeId) setQualityEpisodeId((current) => result.episodes.some((episode) => episode.episodeId === current) ? current : firstEpisodeId);
  }

  async function saveFormattedEpisode() {
    const episodeId = qualityEpisodeId || formatCheckResult?.episodes[0]?.episodeId;
    if (!episodeId || !formatCheckResult) return;
    setIsSavingFormatDraft(true);
    setFormatCheckError("");
    try {
      applyFormatResult(await onSaveFormattedEpisode(episodeId, formattedDrafts[episodeId] ?? ""));
    } catch (error) {
      setFormatCheckError(error instanceof Error ? error.message : "手动保存校检稿失败。");
    } finally {
      setIsSavingFormatDraft(false);
    }
  }

  function openSplitStageFromProjectScript() {
    setSplitSource(script);
    setSplitFileName(script ? "当前项目剧本" : "");
    setSelectedSplitIndex(0);
    setStage("split");
  }

  return (
    <section className="page-stack script-check-page">
      <div className="script-check-header panel">
        <div className="script-check-title">
          <h2>剧本校检</h2>
          <span>全本 · {analysis.episodes.length} 集 · {stage === "split" ? "分集确认" : "正式校检"}</span>
        </div>
        <div className="script-check-actions">
          <button className="script-icon-action" onClick={onOpenRuleConfig} title="规则配置">
            <Settings2 size={16} />
          </button>
          <label className="file-button">
            <Upload size={16} />
            导入全集
            <input type="file" accept=".txt,.md,.docx,.doc" onChange={(event) => void importWholeScript(event.target.files?.[0])} />
          </label>
          <button onClick={openSplitStageFromProjectScript}>
            <Eye size={16} />
            分集确认
          </button>
        </div>
      </div>

      <StageStepper
        stage={stage}
        onStageChange={(nextStage) => {
          if (nextStage === "split" || formatCheckResult) setStage(nextStage);
        }}
        qualityEnabled={Boolean(formatCheckResult)}
      />

      {stage === "split" && formatCheckError && <div className="format-check-error">{formatCheckError}</div>}

      {stage === "split" ? (
        <SplitStageView
          fileName={splitFileName}
          sourceText={splitSource}
          preview={splitPreview}
          selectedIndex={selectedSplitIndex}
          episodeSplitRules={episodeSplitRules}
          episodeImportMode={episodeImportMode}
          episodeNumberDraft={episodeNumberDraft}
          onSelectIndex={setSelectedSplitIndex}
          onSourceTextChange={setSplitSource}
          onEpisodeTextChange={(value) => updateSplitEpisodeText(selectedSplitIndex, value)}
          onRulesChange={onEpisodeSplitRulesChange}
          onImportWhole={importWholeScript}
          onModeChange={setEpisodeImportMode}
          onEpisodeNumberChange={setEpisodeNumberDraft}
          onEpisodeFileUpload={onEpisodeFileUpload}
          onBatchEpisodeUpload={onBatchEpisodeUpload}
          onConfirm={(nextStep) => void confirmCurrentSplit(nextStep)}
          isConfirming={isConfirmingSplit}
          activeEpisode={activeSplitEpisode}
        />
      ) : (
        <FormatCheckWorkspace
          script={script}
          analysis={analysis}
          result={formatCheckResult}
          error={formatCheckError}
          isRunning={Boolean(runningFormatAction)}
          isLoading={isLoadingFormatCheck}
          isSaving={isSavingFormatDraft}
          selectedEpisodeId={qualityEpisodeId}
          formattedDrafts={formattedDrafts}
          onSelectEpisode={setQualityEpisodeId}
          onDraftChange={(episodeId, value) => setFormattedDrafts((current) => ({ ...current, [episodeId]: value }))}
          onSaveDraft={() => void saveFormattedEpisode()}
          onIgnoreResult={() => void skipScriptCheck()}
          onAdoptResult={() => void adoptScriptCheck()}
          onRetry={() => void runScriptCheck()}
          onRetryEpisode={() => void retryFormattedEpisode()}
        />
      )}
    </section>
  );
}

function FormatCheckWorkspace({
  script,
  analysis,
  result,
  error,
  isRunning,
  isLoading,
  isSaving,
  selectedEpisodeId,
  formattedDrafts,
  onSelectEpisode,
  onDraftChange,
  onSaveDraft,
  onIgnoreResult,
  onAdoptResult,
  onRetry,
  onRetryEpisode,
}: {
  script: string;
  analysis: ScriptAnalysis;
  result: ScriptFormatCheckResult | null;
  error: string;
  isRunning: boolean;
  isLoading: boolean;
  isSaving: boolean;
  selectedEpisodeId: string;
  formattedDrafts: Record<string, string>;
  onSelectEpisode: (episodeId: string) => void;
  onDraftChange: (episodeId: string, value: string) => void;
  onSaveDraft: () => void;
  onIgnoreResult: () => void;
  onAdoptResult: () => void;
  onRetry: () => void;
  onRetryEpisode: () => void;
}) {
  const sourceEpisodes = result?.episodes ?? analysis.episodes.map((episode) => ({
    episodeId: episode.episodeId,
    title: episode.title,
    status: "pending" as const,
    changed: false,
    validationIssues: [],
    llmError: "",
    originalScript: episode.sourceText,
    formattedScript: "",
    manuallyEdited: false,
  }));
  const selected = sourceEpisodes.find((episode) => episode.episodeId === selectedEpisodeId) ?? sourceEpisodes[0];
  const draft = selected && result ? formattedDrafts[selected.episodeId] ?? selected.formattedScript : "";
  const selectedIssues = selected?.validationIssues ?? [];
  const changedLines = selected && result ? buildChangedLineNumbers(selected.originalScript, draft) : { original: [], formatted: [] };
  const isCommitted = Boolean(result?.savedAt);
  const isPendingResult = Boolean(result && !isCommitted);
  const usesOriginalSource = Boolean(isCommitted && result?.sourceMode === "original");
  const checkSkipped = Boolean(isCommitted && result && !result.checkPerformed && result.sourceMode === "original");
  const manuallyEstablished = Boolean(isCommitted && result && !result.checkPerformed && result.sourceMode === "formatted");
  const hasUnsavedChanges = Boolean(selected && result && isCommitted && draft !== selected.formattedScript);
  const changedEpisodeCount = result?.episodes.filter((episode) => episode.changed).length ?? 0;
  const failedCheckCount = result?.episodes.filter((episode) => episode.status === "fail").length ?? 0;
  const statusLabel = isLoading
    ? "读取中"
    : isRunning
      ? "处理中"
      : isPendingResult
        ? result?.status === "pass" ? "检查通过，待确认" : "检查不通过，待确认"
      : checkSkipped
        ? "原稿已确认为正式剧本"
        : manuallyEstablished
          ? "已人工修改"
        : usesOriginalSource
          ? "已校验，沿用原稿"
          : result?.status === "pass"
            ? "通过"
            : result?.status === "fail"
              ? "不通过"
              : "尚未校检";
  const statusDetail = checkSkipped
    ? `${result?.episodes.length ?? 0} 集原始分集稿已直接确认为正式剧本，未调用 LLM，可进入全集剧本分析。`
    : manuallyEstablished
      ? "未调用 LLM；当前真源包含人工保存的修改。"
    : isPendingResult
      ? `LLM 已生成 ${result?.episodes.length ?? 0} 集完整格式稿，${changedEpisodeCount} 集有改动，${failedCheckCount} 集程序检查不通过。`
    : usesOriginalSource
      ? "后续使用原始分集稿。"
      : result
        ? `${result.episodes.length} 集校检稿已作为后续真源，${changedEpisodeCount} 集有改动。`
        : error
          ? "校检未完成，可重试或返回分集页选择跳过。"
          : "请先在分集确认页选择跳过校检或进入校检。";

  return (
    <section className="format-check-workspace">
      <div className="format-check-feedback">
        <div className="format-check-status-bar panel">
          <div>
            <strong className={checkSkipped || usesOriginalSource || result?.status === "pass" ? "pass" : result?.status === "fail" ? "fail" : ""}>
              {statusLabel}
            </strong>
            <span>{statusDetail}</span>
          </div>
          <div className="format-check-decision-actions">
            {isPendingResult && (
              <>
                <button onClick={onIgnoreResult} disabled={isRunning} title="忽略当前校检结果，复制原始分集稿为后续真源">
                  <SkipForward size={15} />
                  忽略结果，沿用分集稿
                </button>
                <button className="primary-button" onClick={onAdoptResult} disabled={isRunning} title="将当前页面中的全部校检稿写入后续真源">
                  <CheckCircle2 size={15} />
                  采用校检稿
                </button>
              </>
            )}
            {error && !result && !isRunning && (
              <button onClick={onRetry}>
                <RefreshCcw size={15} />
                重试校检
              </button>
            )}
            {result?.savedAt && <small>保存于 {formatSavedTime(result.savedAt)}</small>}
          </div>
        </div>
        {error && <div className="format-check-error">{error}</div>}
      </div>
      <div className="format-check-episode-grid">
        <aside className="panel format-check-episode-list" aria-label="校检分集导航">
          <div className="panel-title"><ListChecks size={18} /><span>分集</span><strong>{sourceEpisodes.length}</strong></div>
          <div className="split-episode-list">
            {sourceEpisodes.map((episode) => (
              <button
                key={episode.episodeId}
                className={episode.episodeId === selected?.episodeId ? "active" : ""}
                onClick={() => onSelectEpisode(episode.episodeId)}
                title={episode.llmError
                  ? `生成异常：${episode.llmError}`
                  : episode.validationIssues.length > 0
                    ? `检查不通过：${episode.validationIssues.join("；")}`
                    : undefined}
              >
                <strong>{episode.episodeId.replace(/^EP0?/, "第")}集</strong>
                <span>{episode.title}</span>
                <em className={`format-episode-status ${episode.status}`}>
                  {checkSkipped
                    ? "已跳过"
                    : isPendingResult
                      ? episode.llmError ? "生成异常" : episode.status === "pass" ? "检查通过" : "检查不通过"
                      : usesOriginalSource && episode.changed
                        ? "未采用"
                        : episode.status === "pass" ? "检查通过" : episode.manuallyEdited ? "已编辑" : "检查不通过"}
                </em>
              </button>
            ))}
          </div>
        </aside>
        <section className="panel format-script-column format-original-column">
          <div className="script-current-title">
            <div><span>原文</span><strong>{selected?.title ?? "未选择"}</strong></div>
            <div className="script-current-tags"><span>只读</span><span>{(selected?.originalScript.length ?? 0).toLocaleString()} 字</span></div>
          </div>
          <ScriptLineEditor value={selected?.originalScript ?? script} issueLines={changedLines.original} />
        </section>
        <section className="panel format-script-column format-draft-column">
          <div className="format-script-header">
            <div className="script-current-title">
              <div>
                <span>{isPendingResult ? "校检结果" : "后续真源"}</span>
                <strong>{result ? isPendingResult ? "待确认" : hasUnsavedChanges ? "有未保存修改" : usesOriginalSource ? "沿用分集稿" : "已落盘" : "等待执行"}</strong>
              </div>
              <div className="script-current-tags">
                {result && <span>{draft.length.toLocaleString()} 字</span>}
                {isCommitted && (
                  <button onClick={onSaveDraft} disabled={!hasUnsavedChanges || isSaving} title="保存当前集校检稿">
                    <Save size={15} />
                    {isSaving ? "保存中" : "手动保存"}
                  </button>
                )}
              </div>
            </div>
            {result && selected?.status === "fail" && (
              <div className={`format-check-issues${selected.llmError ? " generation-error" : ""}`} role="alert">
                <AlertTriangle size={16} />
                <div>
                  <strong>{selected.llmError ? "生成异常，当前集已保留原文" : "检查不通过"}</strong>
                  {selected.llmError ? (
                    <span>{selected.llmError}</span>
                  ) : selectedIssues.length > 0 ? (
                    <ul>{selectedIssues.map((issue) => <li key={issue}>{issue}</li>)}</ul>
                  ) : (
                    <span>程序未返回具体检查项。</span>
                  )}
                  <button className="format-check-retry-episode" onClick={onRetryEpisode} disabled={isRunning}>
                    <RefreshCcw size={14} />
                    {isRunning ? "处理中" : "重试本集"}
                  </button>
                </div>
              </div>
            )}
          </div>
          {result && selected ? (
            <ScriptLineEditor value={draft} onChange={(value) => onDraftChange(selected.episodeId, value)} issueLines={changedLines.formatted} />
          ) : (
            <div className="format-draft-placeholder"><FileText size={30} /><span>执行校检后在此生成校检稿。</span></div>
          )}
        </section>
      </div>
    </section>
  );
}

function mergeRetriedEpisode(result: ScriptFormatCheckResult, retriedEpisode: ScriptFormatEpisodeResult): ScriptFormatCheckResult {
  const episodes = result.episodes.map((episode) => episode.episodeId === retriedEpisode.episodeId ? retriedEpisode : episode);
  const failedEpisodes = episodes.filter((episode) => episode.status === "fail");
  return {
    ...result,
    status: failedEpisodes.length ? "fail" : "pass",
    validationIssues: failedEpisodes.map((episode) => `${episode.episodeId} 程序检查不通过`),
    sourceMode: "formatted",
    checkPerformed: true,
    originalScript: episodes.map((episode) => episode.originalScript).join("\n"),
    formattedScript: episodes.map((episode) => episode.formattedScript).join("\n"),
    savedAt: "",
    episodes,
  };
}

function formatSavedTime(value: string) {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString("zh-CN", { hour12: false });
}

function buildChangedLineNumbers(originalText: string, formattedText: string) {
  const original = originalText.split("\n");
  const formatted = formattedText.split("\n");
  if (original.length * formatted.length > 250_000) return buildChangedLineRange(original, formatted);
  const table = Array.from({ length: original.length + 1 }, () => new Uint16Array(formatted.length + 1));
  for (let left = original.length - 1; left >= 0; left -= 1) {
    for (let right = formatted.length - 1; right >= 0; right -= 1) {
      table[left][right] = original[left] === formatted[right]
        ? table[left + 1][right + 1] + 1
        : Math.max(table[left + 1][right], table[left][right + 1]);
    }
  }
  const originalChanged: number[] = [];
  const formattedChanged: number[] = [];
  let left = 0;
  let right = 0;
  while (left < original.length && right < formatted.length) {
    if (original[left] === formatted[right]) {
      left += 1;
      right += 1;
    } else if (table[left + 1][right] >= table[left][right + 1]) {
      originalChanged.push(left + 1);
      left += 1;
    } else {
      formattedChanged.push(right + 1);
      right += 1;
    }
  }
  while (left < original.length) originalChanged.push(++left);
  while (right < formatted.length) formattedChanged.push(++right);
  return { original: originalChanged, formatted: formattedChanged };
}

function buildChangedLineRange(original: string[], formatted: string[]) {
  let prefix = 0;
  while (prefix < original.length && prefix < formatted.length && original[prefix] === formatted[prefix]) prefix += 1;
  let originalEnd = original.length - 1;
  let formattedEnd = formatted.length - 1;
  while (originalEnd >= prefix && formattedEnd >= prefix && original[originalEnd] === formatted[formattedEnd]) {
    originalEnd -= 1;
    formattedEnd -= 1;
  }
  return {
    original: Array.from({ length: Math.max(0, originalEnd - prefix + 1) }, (_, index) => prefix + index + 1),
    formatted: Array.from({ length: Math.max(0, formattedEnd - prefix + 1) }, (_, index) => prefix + index + 1),
  };
}

function StageStepper({
  stage,
  onStageChange,
  qualityEnabled,
}: {
  stage: ScriptStage;
  onStageChange: (stage: ScriptStage) => void;
  qualityEnabled: boolean;
}) {
  return (
    <div className="script-stepper">
      <button className={`script-step ${stage === "split" ? "current" : "completed"}`} onClick={() => onStageChange("split")}>
        <div className="script-step-inner">
          <strong>{stage === "split" ? "1" : <Check size={17} />}</strong>
          <div>
            <span>导入与分集确认</span>
            <small>{stage === "split" ? "识别全集并确认分集边界" : "已完成分集识别与确认"}</small>
          </div>
        </div>
      </button>
      <button
        className={`script-step ${stage === "quality" ? "current" : ""} ${!qualityEnabled && stage !== "quality" ? "disabled" : ""}`}
        onClick={() => onStageChange("quality")}
        disabled={!qualityEnabled && stage !== "quality"}
      >
        <div className="script-step-inner">
          <strong>2</strong>
          <div>
            <span>正式校检</span>
            <small>逐集对照，校检稿可人工修正</small>
          </div>
        </div>
      </button>
    </div>
  );
}

function SplitStageView({
  fileName,
  sourceText,
  preview,
  selectedIndex,
  activeEpisode,
  episodeSplitRules,
  episodeImportMode,
  episodeNumberDraft,
  onSelectIndex,
  onSourceTextChange,
  onEpisodeTextChange,
  onRulesChange,
  onImportWhole,
  onModeChange,
  onEpisodeNumberChange,
  onEpisodeFileUpload,
  onBatchEpisodeUpload,
  onConfirm,
  isConfirming,
}: {
  fileName: string;
  sourceText: string;
  preview: EpisodeSplitPreviewData;
  selectedIndex: number;
  activeEpisode: EpisodeSplitPreviewData["episodes"][number] | undefined;
  episodeSplitRules: EpisodeSplitRule[];
  episodeImportMode: "append" | "replace" | "batch";
  episodeNumberDraft: number;
  onSelectIndex: (index: number) => void;
  onSourceTextChange: (value: string) => void;
  onEpisodeTextChange: (value: string) => void;
  onRulesChange: (rules: EpisodeSplitRule[]) => void;
  onImportWhole: (file: File | undefined) => Promise<void>;
  onModeChange: (mode: "append" | "replace" | "batch") => void;
  onEpisodeNumberChange: (value: number) => void;
  onEpisodeFileUpload: (file: File | undefined, mode: "append" | "replace", episodeNumber: number) => Promise<void>;
  onBatchEpisodeUpload: (files: FileList | null) => Promise<void>;
  onConfirm: (nextStep: "skip" | "check") => void;
  isConfirming: boolean;
}) {
  const enabledRuleCount = episodeSplitRules.filter((rule) => rule.enabled).length;
  return (
    <>
      <section className="split-file-strip panel">
        <div className="script-file-summary">
          <FileText size={34} />
          <div>
            <strong>{fileName || "未导入全集剧本"}</strong>
            <span>{sourceText ? `${sourceText.length.toLocaleString()} 字` : "可导入 .txt / .md / .docx，或直接粘贴文本"}</span>
          </div>
        </div>
        <Metric icon={<ListChecks size={18} />} label="已识别" value={preview.episodes.length} />
        <Metric icon={<AlertTriangle size={18} />} label="异常" value={preview.warnings.length} />
        <Metric icon={<Settings2 size={18} />} label="启用规则" value={enabledRuleCount} />
        <label className="file-button">
          <Upload size={16} />
          重新导入
          <input type="file" accept=".txt,.md,.docx,.doc" onChange={(event) => void onImportWhole(event.target.files?.[0])} />
        </label>
        <div className="split-confirm-actions">
          <button className="primary-button" onClick={() => onConfirm("skip")} disabled={!preview.episodes.length || isConfirming} title="不调用 LLM，将当前分集原稿直接确认为正式剧本">
            <SkipForward size={16} />
            {isConfirming ? "处理中" : "跳过 LLM 校验并确认原稿"}
          </button>
          <button onClick={() => onConfirm("check")} disabled={!preview.episodes.length || isConfirming} title="确认分集后进入校验页并自动调用 LLM">
            <CheckCircle2 size={16} />
            {isConfirming ? "处理中" : "使用 LLM 校验"}
          </button>
        </div>
      </section>
      <div className="split-workbench-grid">
        <section className="panel split-list-panel">
          <div className="panel-title">
            <ListChecks size={18} />
            <span>分集列表</span>
            <strong>共 {preview.episodes.length} 集</strong>
          </div>
          <div className="split-episode-list">
            {preview.episodes.map((episode, index) => (
              <button key={`${episode.episodeNumber}-${index}`} className={index === selectedIndex ? "active" : ""} onClick={() => onSelectIndex(index)}>
                <strong>第{episode.episodeNumber}集</strong>
                <span>{episode.title}</span>
                <em>{episode.text.length.toLocaleString()} 字</em>
              </button>
            ))}
            {!preview.episodes.length && <div className="empty-state">暂无分集结果。</div>}
          </div>
        </section>
        <section className="panel split-preview-panel">
          <div className="script-current-title">
            <div>
              <span>当前集预览</span>
              <strong>{activeEpisode?.title ?? "未选择"}</strong>
            </div>
            <div className="script-current-tags">
              <span>{activeEpisode ? `第${activeEpisode.episodeNumber}集` : "无"}</span>
              <span>{(activeEpisode?.text.length ?? 0).toLocaleString()} 字</span>
            </div>
          </div>
          <SplitTextPreview value={activeEpisode?.text || sourceText} onChange={activeEpisode ? onEpisodeTextChange : onSourceTextChange} />
        </section>
        <section className="panel split-inspection-panel">
          <div className="panel-title">
            <AlertTriangle size={18} />
            <span>分集检查与处理</span>
            <strong>{preview.warnings.length}</strong>
          </div>
          <div className="split-warning-card">
            {preview.warnings.length ? (
              preview.warnings.map((warning) => <p key={warning}>{warning}</p>)
            ) : (
              <p className="success-copy">当前分集未发现稳定规则异常。</p>
            )}
          </div>
          <RuleQuickList rules={episodeSplitRules} onChange={onRulesChange} />
          <div className="single-episode-import">
            <select value={episodeImportMode} onChange={(event) => onModeChange(event.target.value as "append" | "replace" | "batch")}>
              <option value="append">追加一集</option>
              <option value="replace">替换某集</option>
              <option value="batch">批量导入</option>
            </select>
            {episodeImportMode === "replace" && (
              <input type="number" min="1" value={episodeNumberDraft} onChange={(event) => onEpisodeNumberChange(Number(event.target.value) || 1)} />
            )}
            <label className="file-button">
              <Upload size={16} />
              选择文件
              <input
                type="file"
                accept=".txt,.md,.docx,.doc"
                multiple={episodeImportMode === "batch"}
                onChange={(event) => {
                  episodeImportMode === "batch"
                    ? void onBatchEpisodeUpload(event.target.files)
                    : void onEpisodeFileUpload(event.target.files?.[0], episodeImportMode, episodeNumberDraft);
                }}
              />
            </label>
          </div>
        </section>
      </div>
    </>
  );
}

function ScriptSourceEditor({
  value,
  onChange,
  activeLine,
  issueLines,
}: {
  value: string;
  onChange: (value: string) => void;
  activeLine: number | null;
  issueLines: number[];
}) {
  return <ScriptLineEditor value={value} onChange={onChange} activeLine={activeLine} issueLines={issueLines} />;
}

function SplitTextPreview({ value, onChange }: { value: string; onChange?: (value: string) => void }) {
  return <ScriptLineEditor value={value} onChange={onChange} />;
}

function ScriptLineEditor({
  value,
  onChange,
  activeLine,
  issueLines = [],
}: {
  value: string;
  onChange?: (value: string) => void;
  activeLine?: number | null;
  issueLines?: number[];
}) {
  const lines = useMemo(() => value.split("\n"), [value]);
  const issueLineSet = useMemo(() => new Set(issueLines), [issueLines]);
  const rowRefs = useRef<Record<number, HTMLDivElement | null>>({});
  const inputRefs = useRef<Record<number, HTMLTextAreaElement | null>>({});

  useEffect(() => {
    if (!activeLine) return;
    rowRefs.current[activeLine]?.scrollIntoView({ block: "center", behavior: "smooth" });
  }, [activeLine]);

  if (lines.length > 500) {
    return (
      <textarea
        className="script-large-textarea"
        aria-label="剧本编辑区"
        value={value}
        readOnly={!onChange}
        spellCheck={false}
        onChange={(event) => onChange?.(event.target.value)}
      />
    );
  }

  function commitLines(nextLines: string[]) {
    onChange?.(nextLines.join("\n"));
  }

  function focusLine(lineNumber: number, cursorPosition?: number) {
    window.setTimeout(() => {
      const input = inputRefs.current[lineNumber];
      if (!input) return;
      input.focus();
      const position = cursorPosition ?? input.value.length;
      input.setSelectionRange(position, position);
    });
  }

  function updateLine(index: number, nextValue: string) {
    const nextParts = nextValue.split("\n");
    const nextLines = [...lines];
    nextLines.splice(index, 1, ...nextParts);
    commitLines(nextLines);
  }

  function splitLine(index: number, cursorPosition: number) {
    const currentLine = lines[index] ?? "";
    const nextLines = [...lines];
    nextLines.splice(index, 1, currentLine.slice(0, cursorPosition), currentLine.slice(cursorPosition));
    commitLines(nextLines);
    focusLine(index + 2, 0);
  }

  function mergeWithPrevious(index: number) {
    if (index <= 0) return;
    const previousLine = lines[index - 1] ?? "";
    const currentLine = lines[index] ?? "";
    const nextLines = [...lines];
    nextLines.splice(index - 1, 2, `${previousLine}${currentLine}`);
    commitLines(nextLines);
    focusLine(index, previousLine.length);
  }

  function pasteIntoLine(index: number, pastedText: string, selectionStart: number, selectionEnd: number) {
    const currentLine = lines[index] ?? "";
    const parts = pastedText.replace(/\r\n?/g, "\n").split("\n");
    if (parts.length === 1) {
      updateLine(index, `${currentLine.slice(0, selectionStart)}${pastedText}${currentLine.slice(selectionEnd)}`);
      focusLine(index + 1, selectionStart + pastedText.length);
      return;
    }

    const replacement = [...parts];
    replacement[0] = `${currentLine.slice(0, selectionStart)}${replacement[0]}`;
    replacement[replacement.length - 1] = `${replacement[replacement.length - 1]}${currentLine.slice(selectionEnd)}`;
    const nextLines = [...lines];
    nextLines.splice(index, 1, ...replacement);
    commitLines(nextLines);
    focusLine(index + replacement.length, parts[parts.length - 1].length);
  }

  return (
    <div className="script-line-editor" role="region" aria-label="剧本编辑区">
      {lines.map((line, index) => {
        const lineNumber = index + 1;
        return (
          <div
            key={`${lineNumber}-${lines.length}`}
            ref={(node) => {
              rowRefs.current[lineNumber] = node;
            }}
            className={[
              "script-line-row",
              issueLineSet.has(lineNumber) ? "has-issue" : "",
              activeLine === lineNumber ? "active" : "",
              onChange ? "" : "readonly",
            ].filter(Boolean).join(" ")}
          >
            <span className="script-line-number">{lineNumber}</span>
            <ScriptLineInput
              value={line}
              readOnly={!onChange}
              inputRef={(node) => {
                inputRefs.current[lineNumber] = node;
              }}
              onChange={(nextValue) => updateLine(index, nextValue)}
              onEnter={(cursorPosition) => splitLine(index, cursorPosition)}
              onMergePrevious={() => mergeWithPrevious(index)}
              onPaste={(text, selectionStart, selectionEnd) => pasteIntoLine(index, text, selectionStart, selectionEnd)}
            />
          </div>
        );
      })}
    </div>
  );
}

function ScriptLineInput({
  value,
  readOnly,
  inputRef,
  onChange,
  onEnter,
  onMergePrevious,
  onPaste,
}: {
  value: string;
  readOnly: boolean;
  inputRef: (node: HTMLTextAreaElement | null) => void;
  onChange: (value: string) => void;
  onEnter: (cursorPosition: number) => void;
  onMergePrevious: () => void;
  onPaste: (text: string, selectionStart: number, selectionEnd: number) => void;
}) {
  const localRef = useRef<HTMLTextAreaElement | null>(null);

  useEffect(() => {
    const input = localRef.current;
    if (!input) return;
    input.style.height = "0px";
    input.style.height = `${input.scrollHeight}px`;
  }, [value]);

  function setRefs(node: HTMLTextAreaElement | null) {
    localRef.current = node;
    inputRef(node);
  }

  function handleKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (readOnly) return;
    if (event.key === "Enter" && !event.shiftKey && !event.metaKey && !event.ctrlKey && !event.altKey) {
      event.preventDefault();
      onEnter(event.currentTarget.selectionStart);
      return;
    }
    if (event.key === "Backspace" && event.currentTarget.selectionStart === 0 && event.currentTarget.selectionEnd === 0) {
      event.preventDefault();
      onMergePrevious();
    }
  }

  function handlePaste(event: ClipboardEvent<HTMLTextAreaElement>) {
    if (readOnly) return;
    const pastedText = event.clipboardData.getData("text/plain");
    if (!pastedText.includes("\n") && !pastedText.includes("\r")) return;
    event.preventDefault();
    onPaste(pastedText, event.currentTarget.selectionStart, event.currentTarget.selectionEnd);
  }

  return (
    <textarea
      ref={setRefs}
      value={value}
      readOnly={readOnly}
      rows={1}
      spellCheck={false}
      onChange={(event) => onChange(event.target.value)}
      onKeyDown={handleKeyDown}
      onPaste={handlePaste}
    />
  );
}

function RuleQuickList({ rules, onChange }: { rules: EpisodeSplitRule[]; onChange: (rules: EpisodeSplitRule[]) => void }) {
  return (
    <div className="split-rule-quick-list">
      {rules.map((rule, index) => (
        <label key={rule.id}>
          <input
            type="checkbox"
            checked={rule.enabled}
            onChange={(event) => onChange(rules.map((item) => item.id === rule.id ? { ...item, enabled: event.target.checked } : item))}
          />
          <strong>{index + 1}</strong>
          <span>{rule.name}</span>
        </label>
      ))}
    </div>
  );
}

function RulePanel({ title, summary, children }: { title: string; summary: string; children: ReactNode }) {
  return (
    <section className="rule-config-panel">
      <div className="panel-title">
        <Settings2 size={18} />
        <span>{title}</span>
        <strong>{summary}</strong>
      </div>
      {children}
    </section>
  );
}

function RuleIndex({ index, enabled }: { index: number; enabled: boolean }) {
  return <span className={enabled ? "rule-index enabled" : "rule-index"}>{index}</span>;
}

function Metric({ icon, label, value }: { icon: ReactNode; label: string; value: number }) {
  return (
    <div className="metric">
      {icon}
      <span>{label}</span>
      <strong>{value.toLocaleString()}</strong>
    </div>
  );
}

function loadStage(projectId: string): ScriptStage {
  return window.localStorage.getItem(splitStageKeyPrefix + projectId) === "quality" ? "quality" : "split";
}
