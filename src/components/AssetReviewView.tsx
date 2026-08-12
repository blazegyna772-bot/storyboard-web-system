import { useEffect, useRef, useState } from "react";
import type { CSSProperties, MouseEvent } from "react";
import { Database, Eye, GitBranch, Image, Plus, Save, Sparkles, Trash2, Upload, X } from "lucide-react";
import { assetKindLabel, assetKindOptions } from "../lib/assetLabels";
import {
  deleteProjectAssetCandidateImage,
  generateProjectAssetImage,
  generateProjectCharacterPrompts,
  normalizeAssetReviewBundle,
  selectProjectAssetImage,
  toBackendAssetImageUrl,
  uploadProjectAssetImage,
  type AssetKind,
  type AssetExtractMode,
  type AssetReviewBundle,
  type AssetTrueSourceItem,
} from "../lib/assetApi";
import type { DevLogLevel } from "./DevLogPanel";
import { AssetProductionSliceView } from "./AssetProductionSlice";

export function AssetReviewView({
  projectId,
  bundle,
  isDirty,
  runningExtractKinds,
  onChange,
  onSave,
  onExtractChapterAssets,
  onImageEvent,
  onTaskRefresh,
}: {
  projectId: string;
  bundle: AssetReviewBundle;
  isDirty: boolean;
  runningExtractKinds: AssetKind[];
  onChange: (bundle: AssetReviewBundle) => void;
  onSave: (bundle: AssetReviewBundle) => void;
  onExtractChapterAssets: (kind: AssetKind, mode: AssetExtractMode) => void;
  onImageEvent: (level: DevLogLevel, message: string, detail?: string) => void;
  onTaskRefresh: () => void;
}) {
  const [activeKind, setActiveKind] = useState<AssetKind>("characters");
  const [workspaceMode, setWorkspaceMode] = useState<"library" | "production">("library");
  const [preserveExisting, setPreserveExisting] = useState(true);
  const [recordPreview, setRecordPreview] = useState<{ title: string; rows: Record<string, string>[] } | null>(null);
  const [isAssetImageZoomEnabled, setIsAssetImageZoomEnabled] = useLocalState("asset-image-zoom-enabled", "false");
  const normalizedBundle = normalizeAssetReviewBundle(bundle);
  const records = normalizedBundle.records[activeKind];
  const trueSources = normalizedBundle.trueSources[activeKind];
  const lockedCount = Object.values(normalizedBundle.trueSources).flat().filter((item) => item.status === "locked").length;
  const confirmedCount = Object.values(normalizedBundle.trueSources).flat().filter((item) => item.status === "confirmed").length;

  function updateTrueSources(rows: Record<string, string>[]) {
    onChange({
      ...normalizedBundle,
      trueSources: {
        ...normalizedBundle.trueSources,
        [activeKind]: rows,
      },
    });
  }

  function addAssetCard() {
    updateTrueSources([...trueSources, createBlankTrueSource(activeKind, trueSources)]);
  }

  function extractAssetKind(kind: AssetKind) {
    if (isDirty) {
      onImageEvent("warning", "请先保存资产文件", "当前有未保存的人工修改，为避免重新分析覆盖修改，请先保存。");
      return;
    }
    const mode: AssetExtractMode = preserveExisting ? "preserve" : "overwrite";
    const hasExisting = normalizedBundle.trueSources[kind].length > 0;
    if (mode === "overwrite" && hasExisting && !window.confirm(`重新提取${assetKindLabel(kind)}资产会替换现有 ID 和图片。确认继续？`)) return;
    onExtractChapterAssets(kind, mode);
  }

  if (workspaceMode === "production") {
    return (
      <section className="page-stack">
        <div className="page-header work-header">
          <div><h2>资产审阅</h2></div>
        </div>
        <AssetWorkspaceSwitch value={workspaceMode} onChange={setWorkspaceMode} />
        <AssetProductionSliceView
          projectId={projectId}
          onEvent={(level, message, detail) => onImageEvent(level, message, detail)}
        />
      </section>
    );
  }

  return (
    <section className="page-stack">
      <div className="page-header work-header">
        <div>
          <h2>资产审阅</h2>
        </div>
        <div className="header-actions">
          <label className="asset-image-zoom-switch">
            <input type="checkbox" checked={preserveExisting} onChange={(event) => setPreserveExisting(event.target.checked)} />
            <span className="switch-track" aria-hidden="true"><span className="switch-thumb" /></span>
            <span>保留现有 ID 和图片</span>
          </label>
          {assetKindOptions.map((kind) => {
            const isRunning = runningExtractKinds.includes(kind.id);
            const hasExisting = normalizedBundle.trueSources[kind.id].length > 0;
            return (
              <button key={kind.id} className="primary-button" onClick={() => extractAssetKind(kind.id)} disabled={isRunning}>
                <Sparkles size={16} />
                {isRunning ? `${kind.label}提取中` : hasExisting ? `重新分析${kind.label}` : `提取${kind.label}资产`}
              </button>
            );
          })}
          <button onClick={() => setRecordPreview({ title: `${assetKindLabel(activeKind)}记录`, rows: records })}>
            <Eye size={16} />
            查看记录
          </button>
          <button onClick={addAssetCard}>
            <Plus size={16} />
            新增资产
          </button>
          <button className="primary-button" onClick={() => onSave(normalizedBundle)} disabled={!isDirty}>
            <Save size={16} />
            保存资产文件
          </button>
        </div>
      </div>

      <AssetWorkspaceSwitch value={workspaceMode} onChange={setWorkspaceMode} />

      <div className="work-status-grid">
        <ReviewStat label="角色主体 / 版本" value={assetCountLabel(normalizedBundle.trueSources.characters)} tone="normal" />
        <ReviewStat label="场景主体 / 版本" value={assetCountLabel(normalizedBundle.trueSources.scenes)} tone="normal" />
        <ReviewStat label="道具主体 / 版本" value={assetCountLabel(normalizedBundle.trueSources.props)} tone="normal" />
        <ReviewStat label="提取记录" value={Object.values(normalizedBundle.records).flat().length} tone="muted" />
        <ReviewStat label="已确认" value={confirmedCount + lockedCount} tone="muted" />
      </div>

      <section className="tool-strip">
        {assetKindOptions.map((kind) => (
          <button key={kind.id} className={activeKind === kind.id ? "active" : ""} onClick={() => setActiveKind(kind.id)}>
            {kind.label}
          </button>
        ))}
        <label className="asset-image-zoom-switch">
          <input type="checkbox" checked={isAssetImageZoomEnabled === "true"} onChange={(event) => setIsAssetImageZoomEnabled(event.target.checked ? "true" : "false")} />
          <span className="switch-track" aria-hidden="true">
            <span className="switch-thumb" />
          </span>
          <span>图片悬停放大</span>
        </label>
      </section>

      <AssetCardList
        projectId={projectId}
        kind={activeKind}
        isDirty={isDirty}
        rows={trueSources}
        records={records}
        imageZoomEnabled={isAssetImageZoomEnabled === "true"}
        onChange={updateTrueSources}
        onPersist={(rows) => {
          const nextBundle = {
            ...normalizedBundle,
            trueSources: {
              ...normalizedBundle.trueSources,
              [activeKind]: rows,
            },
          };
          onChange(nextBundle);
          onSave(nextBundle);
        }}
        onOpenRecord={(row) => setRecordPreview({ title: `${row.name || row.id || assetKindLabel(activeKind)} 的记录`, rows: findRelatedRecords(activeKind, row, records) })}
        onImageEvent={onImageEvent}
        onTaskRefresh={onTaskRefresh}
      />
      {recordPreview && <AssetRecordDialog title={recordPreview.title} rows={recordPreview.rows} onClose={() => setRecordPreview(null)} />}
    </section>
  );
}

function AssetWorkspaceSwitch({ value, onChange }: { value: "library" | "production"; onChange: (value: "library" | "production") => void }) {
  return (
    <div className="asset-workspace-switch" aria-label="资产工作范围">
      <button className={value === "library" ? "active" : ""} onClick={() => onChange("library")}><Database size={16} />全集资产库</button>
      <button className={value === "production" ? "active" : ""} onClick={() => onChange("production")}><GitBranch size={16} />使用、状态与本集快照</button>
    </div>
  );
}


function AssetCardList({
  projectId,
  kind,
  isDirty,
  rows,
  records,
  imageZoomEnabled,
  onChange,
  onPersist,
  onOpenRecord,
  onImageEvent,
  onTaskRefresh,
}: {
  projectId: string;
  kind: AssetKind;
  isDirty: boolean;
  rows: Record<string, string>[];
  records: Record<string, string>[];
  imageZoomEnabled: boolean;
  onChange: (rows: Record<string, string>[]) => void;
  onPersist: (rows: Record<string, string>[]) => void;
  onOpenRecord: (row: Record<string, string>) => void;
  onImageEvent: (level: DevLogLevel, message: string, detail?: string) => void;
  onTaskRefresh: () => void;
}) {
  const [selectedRowIndex, setSelectedRowIndex] = useState(0);
  const [isImportingImage, setIsImportingImage] = useState(false);
  const [generatingAssetIds, setGeneratingAssetIds] = useState<string[]>([]);
  const [runningCandidateUrl, setRunningCandidateUrl] = useState("");
  const [candidateMenu, setCandidateMenu] = useState<{ x: number; y: number; candidate: AssetImageReviewCandidate } | null>(null);
  const [selectedCandidateUrl, setSelectedCandidateUrl] = useState("");
  const [imagePreview, setImagePreview] = useState<{ url: string; x: number; y: number; label: string } | null>(null);
  const [selectedPromptVersionIds, setSelectedPromptVersionIds] = useState<string[]>([]);
  const [revisionNotes, setRevisionNotes] = useState<Record<string, string>>({});
  const [runningPromptVersionIds, setRunningPromptVersionIds] = useState<string[]>([]);
  const imageFileInputRef = useRef<HTMLInputElement | null>(null);
  const selectedRow = rows[selectedRowIndex] ?? rows[0];

  useEffect(() => {
    if (!rows.length) return;
    if (selectedRowIndex > rows.length - 1) setSelectedRowIndex(rows.length - 1);
  }, [rows.length, selectedRowIndex]);

  useEffect(() => {
    setSelectedCandidateUrl("");
    setCandidateMenu(null);
    setSelectedPromptVersionIds([]);
  }, [selectedRowIndex, kind]);

  useEffect(() => {
    if (!candidateMenu) return;
    const close = () => setCandidateMenu(null);
    window.addEventListener("click", close);
    window.addEventListener("scroll", close, true);
    return () => {
      window.removeEventListener("click", close);
      window.removeEventListener("scroll", close, true);
    };
  }, [candidateMenu]);

  function updateCell(rowIndex: number, column: string, value: string) {
    onChange(rows.map((row, index) => (index === rowIndex ? { ...row, [column]: value } : row)));
  }

  function removeRow(rowIndex: number) {
    const row = rows[rowIndex];
    if (!window.confirm(`删除资产「${row?.name || row?.id || "未命名资产"}」？此操作会从当前资产真源列表移除。`)) return;
    onChange(rows.filter((_, index) => index !== rowIndex));
    setSelectedRowIndex((current) => Math.max(0, Math.min(current, rows.length - 2)));
  }

  function updateSelectedCell(column: string, value: string) {
    if (!selectedRow) return;
    updateCell(selectedRowIndex, column, value);
  }

  function updateSelectedCells(values: Record<string, string>) {
    if (!selectedRow) return;
    onChange(rows.map((row, index) => (index === selectedRowIndex ? { ...row, ...values } : row)));
  }

  function requireSavedAssetFile(action: string) {
    if (!isDirty) return true;
    onImageEvent("warning", "请先保存资产文件", `当前有未保存的人工修改，保存后再${action}，避免旧文件覆盖修改。`);
    return false;
  }

  function persistSelectedCells(values: Record<string, string>) {
    if (!selectedRow) return;
    onPersist(rows.map((row, index) => (index === selectedRowIndex ? { ...row, ...values } : row)));
  }

  function showImagePreview(url: string, label: string, event: MouseEvent) {
    if (!imageZoomEnabled || !url) return;
    setImagePreview({ url, label, x: event.clientX, y: event.clientY });
  }

  function moveImagePreview(event: MouseEvent) {
    setImagePreview((current) => (current ? { ...current, x: event.clientX, y: event.clientY } : current));
  }

  async function selectImageCandidate(candidate: AssetImageReviewCandidate) {
    if (!candidate.url) return;
    if (!selectedRow || runningCandidateUrl) return;
    if (!requireSavedAssetFile("确认图片")) return;
    setCandidateMenu(null);
    setRunningCandidateUrl(candidate.url);
    try {
      const selected = await selectProjectAssetImage(projectId, kind, selectedRow.id || selectedRow.name || "asset", candidate.url);
      if (selected.bundle) {
        onPersist(normalizeAssetReviewBundle(selected.bundle).trueSources[kind]);
      } else {
        persistSelectedCells({
          selected_image: selected.url,
          image_url: selected.url,
          image_path: selected.path,
          image_updated_at: new Date().toISOString(),
          status: "confirmed",
        });
      }
      onImageEvent("success", "真源图片已更新", `${selectedRow.name || selectedRow.id || "当前资产"} -> ${selected.path}`);
    } catch (error) {
      onImageEvent("error", "真源图片更新失败", error instanceof Error ? error.message : "未知错误");
    } finally {
      setRunningCandidateUrl("");
    }
  }

  async function deleteImageCandidate(candidate: AssetImageReviewCandidate) {
    if (!candidate.url || !selectedRow || runningCandidateUrl) return;
    if (!requireSavedAssetFile("删除候选图")) return;
    setCandidateMenu(null);
    if (!window.confirm(`删除候选图「${candidate.label}」？此操作只删除候选文件，不影响已确认真源图。`)) return;
    setRunningCandidateUrl(candidate.url);
    try {
      await deleteProjectAssetCandidateImage(projectId, candidate.url);
      const nextCandidates = getAssetImageCandidates(selectedRow)
        .filter((item) => item.url && item.url !== candidate.url)
        .filter((item) => item.kind === "candidate")
        .map(({ id, label, url }) => ({ id, label, url }));
      persistSelectedCells({ image_candidates: JSON.stringify(nextCandidates) });
      onImageEvent("success", "候选图片已删除", `${selectedRow.name || selectedRow.id || "当前资产"} / ${candidate.label}`);
    } catch (error) {
      onImageEvent("error", "候选图片删除失败", error instanceof Error ? error.message : "未知错误");
    } finally {
      setRunningCandidateUrl("");
    }
  }

  async function copyCandidatePath(candidate: AssetImageReviewCandidate) {
    setCandidateMenu(null);
    try {
      await navigator.clipboard.writeText(candidate.url);
      onImageEvent("success", "候选图片路径已复制", candidate.url);
    } catch {
      onImageEvent("error", "复制失败", candidate.url);
    }
  }

  async function importAssetImage(file: File | undefined) {
    if (!file || !selectedRow || isImportingImage) return;
    if (!requireSavedAssetFile("导入图片")) return;
    setIsImportingImage(true);
    try {
      const uploaded = await uploadProjectAssetImage(projectId, kind, selectedRow.id || selectedRow.name || "asset", file.name, await readFileAsDataUrl(file));
      const selected = await selectProjectAssetImage(projectId, kind, selectedRow.id || selectedRow.name || "asset", uploaded.url);
      const sourceRows = selected.bundle ? normalizeAssetReviewBundle(selected.bundle).trueSources[kind] : rows;
      const sourceRow = sourceRows[selectedRowIndex] ?? selectedRow;
      const candidates = getAssetImageCandidates(sourceRow).filter((candidate) => candidate.url && candidate.kind === "candidate");
      const nextCandidates = [{ id: uploaded.id, label: uploaded.label || file.name, url: uploaded.url }, ...candidates].slice(0, 12);
      const nextRows = sourceRows.map((row, index) => (index === selectedRowIndex ? {
        ...row,
        selected_image: selected.url,
        image_url: selected.url,
        image_path: selected.path,
        image_updated_at: new Date().toISOString(),
        image_candidates: JSON.stringify(nextCandidates),
        status: "confirmed",
      } : row));
      onPersist(nextRows);
      onImageEvent("success", "图片已导入并更新真源", `${selectedRow.name || selectedRow.id || "当前资产"} -> ${selected.path}`);
    } catch (error) {
      onImageEvent("error", "图片导入失败", error instanceof Error ? error.message : "未知错误");
    } finally {
      setIsImportingImage(false);
    }
  }

  async function generateSelectedAssetImage() {
    const assetId = selectedRow.id || selectedRow.name || "asset";
    if (!selectedRow || generatingAssetIds.includes(assetId)) return;
    if (!requireSavedAssetFile("生成图片")) return;
    const prompt = selectedRow.image_prompt || formatAssetDescription(kind, selectedRow);
    if (!prompt.trim()) {
      onImageEvent("error", "缺少生图提示词", selectedRow.name || assetId);
      return;
    }
    setGeneratingAssetIds((current) => [...current, assetId]);
    onTaskRefresh();
    window.setTimeout(onTaskRefresh, 1200);
    try {
      const result = await generateProjectAssetImage(projectId, kind, assetId, prompt);
      onPersist(normalizeAssetReviewBundle(result.bundle).trueSources[kind]);
      onImageEvent("success", "图片已生成，首张已设为默认图", `${selectedRow.name || assetId} -> ${result.selected.path}；当前仍为待审状态。`);
    } catch (error) {
      onImageEvent("error", "图片生成失败", error instanceof Error ? error.message : "未知错误");
    } finally {
      setGeneratingAssetIds((current) => current.filter((id) => id !== assetId));
      onTaskRefresh();
    }
  }

  async function generateCharacterPrompts(targetVersionIds: string[]) {
    if (kind !== "characters" || runningPromptVersionIds.length) return;
    if (!requireSavedAssetFile("生成角色提示词")) return;
    const allVersionIds = rows.map((row) => row.version_id || row.id).filter(Boolean);
    const normalizedTargets = Array.from(new Set(targetVersionIds.filter(Boolean)));
    const generatedIds = normalizedTargets.length ? normalizedTargets : allVersionIds;
    if (!generatedIds.length) {
      onImageEvent("error", "没有可生成提示词的角色版本");
      return;
    }
    if (!normalizedTargets.length && rows.some((row) => row.visual_design?.trim())) {
      if (!window.confirm("重新生成全部角色提示词会覆盖现有角色美术设计和提示词。确认继续？")) return;
    }
    const feedbackByVersion = Object.fromEntries(
      generatedIds
        .map((versionId) => [versionId, revisionNotes[versionId]?.trim() || ""])
        .filter(([, feedback]) => feedback),
    );
    setRunningPromptVersionIds(generatedIds);
    onTaskRefresh();
    window.setTimeout(onTaskRefresh, 1200);
    try {
      const result = await generateProjectCharacterPrompts(projectId, normalizedTargets, feedbackByVersion);
      onPersist(normalizeAssetReviewBundle(result.bundle).trueSources.characters);
      setRevisionNotes((current) => Object.fromEntries(Object.entries(current).filter(([versionId]) => !result.generatedVersionIds.includes(versionId))));
      setSelectedPromptVersionIds((current) => current.filter((versionId) => !result.generatedVersionIds.includes(versionId)));
      onImageEvent(
        "success",
        normalizedTargets.length ? "选中角色提示词已重做" : "全部角色提示词已生成",
        `本次更新 ${result.generatedVersionIds.length} 个角色版本。`,
      );
    } catch (error) {
      onImageEvent("error", "角色提示词生成失败", error instanceof Error ? error.message : "未知错误");
    } finally {
      setRunningPromptVersionIds([]);
      onTaskRefresh();
    }
  }

  function togglePromptSelection(versionId: string, checked: boolean) {
    setSelectedPromptVersionIds((current) => checked
      ? Array.from(new Set([...current, versionId]))
      : current.filter((item) => item !== versionId));
  }

  if (!rows.length) {
    return (
      <div className="empty-state">
        {records.length
          ? `已有 ${records.length} 条${assetKindLabel(kind)}记录，但当前没有资产卡片。可以重新按章节提取资产，或手动新增资产。`
          : `暂无${assetKindLabel(kind)}资产。可以先按章节提取资产，或手动新增资产。`}
      </div>
    );
  }

  const selectedRelatedRecords = selectedRow ? findRelatedRecords(kind, selectedRow, records) : [];
  const selectedCandidates = selectedRow ? getAssetImageCandidates(selectedRow) : [];
  const selectedCandidate = selectedCandidates.find((candidate) => candidate.url === selectedCandidateUrl) ?? null;
  const selectedVersionName = selectedRow ? getAssetVersionDisplayValue(kind, selectedRow) : "";
  const selectedAssetId = selectedRow?.id || selectedRow?.name || "asset";
  const selectedVersionId = selectedRow?.version_id || selectedRow?.id || "";
  const isSelectedGenerating = generatingAssetIds.includes(selectedAssetId);
  const isPromptGenerating = runningPromptVersionIds.length > 0;
  const selectedDesignContexts = uniqueNonEmpty(selectedRelatedRecords.map((row) => row.design_context));
  const sortedRows = buildAssetDisplayRows(rows, kind);

  return (
    <section className="asset-review-split">
      <section className="asset-table-workbench asset-list-workbench">
        <div className={`asset-table-head asset-list-head ${kind === "characters" ? "with-prompt-selection" : ""}`} role="row">
          {kind === "characters" && <span>重做</span>}
          <span>已选图片</span>
          <span>资产主体</span>
          <span>当前版本</span>
          <span>摘要</span>
        </div>
        {sortedRows.map(({ row, rowIndex }) => {
          const groupIndex = getAssetGroupIndex(sortedRows.map((item) => item.row), row, kind);
          const isSubVersion = sortedRows.findIndex((item) => getAssetGroupKey(item.row, kind) === getAssetGroupKey(row, kind)) !== sortedRows.findIndex((item) => item.rowIndex === rowIndex);
          const selectedImage = row.selected_image || row.image_url || row.image_path || "";
          const selectedImageUrl = withImageVersion(selectedImage, row.image_updated_at);
          const identityField = getAssetIdentityField(kind);
          const identityValue = getAssetIdentityDisplayValue(kind, row);
          const versionValue = getAssetVersionDisplayValue(kind, row);
          return (
            <article
              className={`asset-table-row asset-list-row ${kind === "characters" ? "with-prompt-selection" : ""} ${isSubVersion ? "sub-version" : ""} ${selectedRowIndex === rowIndex ? "selected" : ""}`}
              data-group={groupIndex % 6}
              key={`${row.id || row.name || rowIndex}-${rowIndex}`}
              onClick={() => setSelectedRowIndex(rowIndex)}
            >
              {kind === "characters" && (
                <div className="asset-cell asset-prompt-select-cell" onClick={(event) => event.stopPropagation()}>
                  <input
                    type="checkbox"
                    aria-label={`选择重做 ${row.name || row.version_id || "角色版本"}`}
                    checked={selectedPromptVersionIds.includes(row.version_id || row.id)}
                    onChange={(event) => togglePromptSelection(row.version_id || row.id, event.target.checked)}
                  />
                </div>
              )}
              <div className="asset-cell asset-list-image-cell">
                <div
                  className={`asset-list-image-preview ${selectedImage ? "has-image" : ""}`}
                  onMouseEnter={(event) => showImagePreview(selectedImageUrl, row.name || row.id || "已选图片", event)}
                  onMouseMove={moveImagePreview}
                  onMouseLeave={() => setImagePreview(null)}
                >
                  {selectedImage ? (
                    <img src={selectedImageUrl} alt={row.name || row.id || "已选图片"} />
                  ) : (
                    <>
                      <Image size={18} />
                      <span>未选择</span>
                    </>
                  )}
                </div>
              </div>

              <div className="asset-cell asset-info-cell">
                <input
                  className="asset-base-input"
                  value={identityValue}
                  onClick={(event) => event.stopPropagation()}
                  onChange={(event) => updateCell(rowIndex, identityField, event.target.value)}
                  placeholder={`${assetKindLabel(kind)}主体名称`}
                />
                <div className="asset-info-badges">
                  <span className="asset-type-badge">{assetKindLabel(kind)}</span>
                  <span
                    className={`asset-status-pill ${row.status === "confirmed" || row.status === "locked" ? "confirmed" : "draft"}`}
                  >
                    {row.status === "confirmed" || row.status === "locked" ? "已确认" : "待审"}
                  </span>
                </div>
                <code>{row.id || "待生成"}</code>
              </div>

              <div className="asset-cell asset-version-cell">
                <input
                  className="asset-version-input"
                  value={versionValue}
                  onClick={(event) => event.stopPropagation()}
                  onChange={(event) => updateCell(rowIndex, "version_name", event.target.value)}
                  placeholder="默认版"
                />
              </div>

              <div className="asset-cell asset-description-cell">
                <textarea
                  className="asset-card-description"
                  value={formatAssetDescription(kind, row)}
                  onClick={(event) => event.stopPropagation()}
                  onChange={(event) => updateAssetDescription(kind, rowIndex, event.target.value, rows, onChange)}
                  spellCheck={false}
                />
              </div>
            </article>
          );
        })}
      </section>

      {selectedRow && (
        <aside className="asset-detail-panel">
          <div className="asset-detail-title">
            <div>
              <span>{kind === "characters" ? "角色设计与生图" : `${assetKindLabel(kind)}生图工作区`}</span>
              <strong>{selectedRow.name || selectedRow.base_name || "未命名资产"}</strong>
              <small>{selectedRow.id || "待生成 ID"}</small>
            </div>
            <div className="asset-detail-title-actions">
              <span
                className={`asset-status-pill ${selectedRow.status === "confirmed" || selectedRow.status === "locked" ? "confirmed" : "draft"}`}
              >
                {selectedRow.status === "confirmed" || selectedRow.status === "locked" ? "已确认" : "待审"}
              </span>
              {kind === "characters" && (
                <button className="asset-action-button asset-generate-button" disabled={isPromptGenerating} onClick={() => void generateCharacterPrompts([])}>
                  <Sparkles size={15} />
                  {isPromptGenerating && runningPromptVersionIds.length === rows.length ? "全部生成中" : "生成全部提示词"}
                </button>
              )}
            </div>
          </div>

          <label className="asset-detail-field">
            <span>当前版本</span>
            <input value={selectedVersionName} onChange={(event) => updateSelectedCell("version_name", event.target.value)} />
          </label>

          {kind === "characters" && (
            <>
              <section className="asset-design-context-panel">
                <div>
                  <span>设计语义</span>
                  <button onClick={() => onOpenRecord(selectedRow)}>查看全部依据 {selectedRelatedRecords.length}</button>
                </div>
                <p>{selectedDesignContexts.length ? selectedDesignContexts.join("\n") : "当前记录没有可用的设计语义。"}</p>
              </section>

              <label className="asset-detail-field asset-visual-design-editor">
                <span>角色美术设计</span>
                <textarea
                  value={selectedRow.visual_design ?? ""}
                  onChange={(event) => updateSelectedCell("visual_design", event.target.value)}
                  placeholder="生成后会在这里形成完整的角色外观、服装、材质与配色设计。"
                  spellCheck={false}
                />
              </label>
            </>
          )}

          <label className="asset-detail-field asset-prompt-editor">
            <span>生图提示词</span>
            <textarea value={selectedRow.image_prompt ?? ""} onChange={(event) => updateSelectedCell("image_prompt", event.target.value)} spellCheck={false} />
          </label>

          {kind === "characters" && (
            <>
              <label className="asset-detail-field asset-revision-editor">
                <span>修改意见</span>
                <textarea
                  value={revisionNotes[selectedVersionId] ?? ""}
                  onChange={(event) => setRevisionNotes((current) => ({ ...current, [selectedVersionId]: event.target.value }))}
                  placeholder="例如：减少华丽感，保留武将身份但更年轻；不要修改玉佩。"
                  spellCheck={false}
                />
                <small>修改意见只用于下一次重做，不写入资产事实。</small>
              </label>

              <div className="asset-prompt-actions">
                <button className="asset-action-button asset-generate-button" disabled={isPromptGenerating || !selectedVersionId} onClick={() => void generateCharacterPrompts([selectedVersionId])}>
                  <Sparkles size={15} />
                  根据意见重做当前
                </button>
                <button className="asset-action-button" disabled={isPromptGenerating || !selectedPromptVersionIds.length} onClick={() => void generateCharacterPrompts(selectedPromptVersionIds)}>
                  重做选中 {selectedPromptVersionIds.length || ""}
                </button>
              </div>
            </>
          )}

          <div className="asset-detail-actions">
            {kind !== "characters" && (
              <button className="asset-action-button" onClick={() => onOpenRecord(selectedRow)}>
                <Eye size={15} />
                查看依据 {selectedRelatedRecords.length}
              </button>
            )}
            <button className="asset-action-button asset-generate-button" disabled={isSelectedGenerating} onClick={() => void generateSelectedAssetImage()}>
              <Sparkles size={15} />
              {isSelectedGenerating ? "生成中" : "生成图片"}
            </button>
            <button
              className="asset-action-button asset-import-button"
              disabled={isImportingImage}
              onClick={() => imageFileInputRef.current?.click()}
            >
              <Upload size={15} />
              {isImportingImage ? "导入中" : "导入图片"}
            </button>
            <input
              ref={imageFileInputRef}
              className="asset-image-file-input"
              type="file"
              accept="image/*"
              disabled={isImportingImage}
              onChange={(event) => {
                void importAssetImage(event.target.files?.[0]);
                event.currentTarget.value = "";
              }}
            />
            <button className="asset-action-button asset-delete-button" onClick={() => removeRow(selectedRowIndex)}>
              <Trash2 size={15} />
              删除资产
            </button>
          </div>

          <div className="asset-image-candidate-section">
            <div className="asset-candidate-header">
              <div>
                <strong>图片候选</strong>
                <span>{selectedCandidates.filter((candidate) => candidate.url).length} 张可选</span>
              </div>
              <div className="asset-candidate-toolbar">
                <button
                  className="asset-set-source-button"
                  disabled={!selectedCandidate || Boolean(runningCandidateUrl)}
                  onClick={() => selectedCandidate && void selectImageCandidate(selectedCandidate)}
                >
                  确认资产
                </button>
              </div>
            </div>
            <div className="asset-image-candidate-grid">
              {selectedCandidates.length ? (
                selectedCandidates.map((candidate) => (
                  <div
                    className={`asset-image-candidate ${candidate.url === selectedCandidateUrl ? "selected" : ""}`}
                    key={candidate.id}
                    onClick={() => setSelectedCandidateUrl(candidate.url)}
                    onMouseEnter={(event) => showImagePreview(toBackendAssetImageUrl(candidate.url), candidate.label, event)}
                    onMouseMove={moveImagePreview}
                    onMouseLeave={() => setImagePreview(null)}
                    onContextMenu={(event) => {
                      event.preventDefault();
                      setSelectedCandidateUrl(candidate.url);
                      setCandidateMenu({ x: event.clientX, y: event.clientY, candidate });
                    }}
                  >
                    <div className="asset-image-preview-button">
                      <img src={toBackendAssetImageUrl(candidate.url)} alt={candidate.label} />
                      <span>{candidate.label}</span>
                    </div>
                    {candidate.kind === "candidate" && (
                      <button
                        className="asset-candidate-delete-button"
                        title="删除候选图"
                        onClick={() => void deleteImageCandidate(candidate)}
                        disabled={Boolean(runningCandidateUrl)}
                      >
                        <X size={14} />
                      </button>
                    )}
                  </div>
                ))
              ) : (
                <div className="asset-candidate-empty">
                  <Image size={22} />
                  <span>暂无候选图。先导入已有图片，或等生图接口接入后生成。</span>
                </div>
              )}
            </div>
            {candidateMenu && (
              <div
                className="asset-candidate-menu"
                style={{ left: candidateMenu.x, top: candidateMenu.y }}
                onClick={(event) => event.stopPropagation()}
              >
                <button onClick={() => void selectImageCandidate(candidateMenu.candidate)}>列为真源</button>
                <button onClick={() => void copyCandidatePath(candidateMenu.candidate)}>复制路径</button>
                <button className="danger" onClick={() => void deleteImageCandidate(candidateMenu.candidate)}>删除候选</button>
              </div>
            )}
          </div>
        </aside>
      )}
      {imagePreview && (
        <div className="asset-image-hover-preview" style={imagePreviewStyle(imagePreview.x, imagePreview.y)}>
          <img src={imagePreview.url} alt={imagePreview.label} />
          <span>{imagePreview.label}</span>
        </div>
      )}
    </section>
  );
}

function AssetRecordDialog({ title, rows, onClose }: { title: string; rows: Record<string, string>[]; onClose: () => void }) {
  return (
    <div className="modal-overlay" role="dialog" aria-modal="true" aria-label="资产记录">
      <article className="modal-panel asset-record-modal">
        <div className="drawer-header">
          <div className="panel-title">
            <Database size={18} />
            <span>{title}</span>
            <strong>{rows.length} 条</strong>
          </div>
          <button onClick={onClose} title="关闭">
            <X size={18} />
          </button>
        </div>
        {rows.length ? (
          <div className="asset-record-list">
            {rows.map((row, index) => (
              <article className="asset-record-item" key={index}>
                {Object.entries(row).map(([key, value]) => (
                  <div key={key}>
                    <strong>{assetColumnLabel(key)}</strong>
                    <p>{value || "空"}</p>
                  </div>
                ))}
              </article>
            ))}
          </div>
        ) : (
          <div className="empty-state">暂无相关记录。</div>
        )}
      </article>
    </div>
  );
}

const assetColumnLabels: Record<string, string> = {
  id: "ID",
  name: "名称",
  version_of: "归属角色",
  base_name: "基础名",
  appearance: "外观",
  outfit: "服装",
  first_seen: "首次出现",
  trigger: "触发原因",
  appearance_source: "外观依据",
  plot_source: "剧情依据",
  design_context: "设计语义",
  visual_description: "视觉描述",
  fixed_elements: "固定元素",
  visual_source: "视觉依据",
  holder_or_location: "持有人/位置",
  state_changes: "状态变化",
  description: "描述",
  image_prompt: "生图提示词",
  continuity: "连续性",
  status: "状态",
};

function assetColumnLabel(column: string) {
  return assetColumnLabels[column] ?? column;
}

export function countAssetBundleRows(bundle: AssetReviewBundle) {
  const normalized = normalizeAssetReviewBundle(bundle);
  return Object.values(normalized.records).flat().length + Object.values(normalized.trueSources).flat().length;
}

function createBlankTrueSource(kind: AssetKind, rows: AssetTrueSourceItem[]): AssetTrueSourceItem {
  const serial = String(nextManualAssetSerial(kind, rows)).padStart(4, "0");
  if (kind === "characters") {
    const assetId = `CHAR_MANUAL_${serial}`;
    const versionId = `${assetId}_v01`;
    return {
      id: versionId,
      asset_id: assetId,
      version_id: versionId,
      version_name: "默认版",
      name: "",
      base_name: "",
      appearance: "",
      outfit: "",
      image_prompt: "",
      continuity: "保持同一版本的年龄感、发型、脸型、服装结构和关键配饰一致。",
      status: "draft",
    };
  }
  if (kind === "scenes") {
    const assetId = `SCENE_MANUAL_${serial}`;
    const versionId = `${assetId}_v01`;
    return {
      id: versionId,
      asset_id: assetId,
      version_id: versionId,
      version_name: "默认版",
      name: "",
      description: "",
      fixed_elements: "",
      image_prompt: "",
      continuity: "保持空间结构、固定陈设、光源方向和可复用角度一致。",
      status: "draft",
    };
  }
  const assetId = `PROP_MANUAL_${serial}`;
  const versionId = `${assetId}_v01`;
  return {
    id: versionId,
    asset_id: assetId,
    version_id: versionId,
    version_name: "默认版",
    name: "",
    description: "",
    image_prompt: "",
    continuity: "保持外观、材质、尺寸、持有人和状态变化一致。",
    status: "draft",
  };
}

function nextManualAssetSerial(kind: AssetKind, rows: AssetTrueSourceItem[]) {
  const prefix = kind === "characters" ? "CHAR" : kind === "scenes" ? "SCENE" : "PROP";
  const pattern = new RegExp(`^${prefix}_MANUAL_(\\d+)$`, "i");
  const highest = rows.reduce((current, row) => {
    const assetId = (row.asset_id || row.id || "").replace(/_v\d+$/i, "");
    const match = assetId.match(pattern);
    return match ? Math.max(current, Number(match[1])) : current;
  }, 0);
  return highest + 1;
}

function inferBaseName(name = "") {
  return name.split(/[-－—_]/)[0]?.trim() || "";
}

function getAssetIdentityField(kind: AssetKind) {
  return kind === "characters" ? "base_name" : "name";
}

function getAssetIdentityDisplayValue(kind: AssetKind, row: Record<string, string>) {
  if (kind === "characters") return row.base_name || inferBaseName(row.name) || "";
  return row.name || row.display_name || "";
}

function getAssetVersionDisplayValue(kind: AssetKind, row: Record<string, string>) {
  const versionName = row.version_name?.trim();
  if (versionName) return versionName;
  if (kind === "characters") return inferAssetVersionLabel(row.name, getAssetIdentityDisplayValue(kind, row)) || row.name || "默认版";
  return inferAssetVersionLabel(row.name, getAssetIdentityDisplayValue(kind, row)) || "默认版";
}

function inferAssetVersionLabel(name = "", baseName = "") {
  if (!name.trim()) return "";
  if (baseName && name.trim() === baseName.trim()) return "默认版";
  if (baseName && name.startsWith(baseName)) return name.slice(baseName.length).replace(/^[-－—_\s/]+/, "").trim();
  return "";
}

function formatAssetDescription(kind: AssetKind, row: Record<string, string>) {
  if (kind === "characters") return [row.appearance, row.outfit].filter(Boolean).join("\n");
  return row.description ?? "";
}

function updateAssetDescription(
  kind: AssetKind,
  rowIndex: number,
  value: string,
  rows: Record<string, string>[],
  onChange: (rows: Record<string, string>[]) => void,
) {
  if (kind === "characters") {
    const [appearance = "", ...outfitParts] = value.split(/\n/);
    onChange(rows.map((row, index) => (index === rowIndex ? { ...row, appearance, outfit: outfitParts.join("\n") } : row)));
    return;
  }
  onChange(rows.map((row, index) => (index === rowIndex ? { ...row, description: value } : row)));
}

function findRelatedRecords(kind: AssetKind, row: Record<string, string>, records: Record<string, string>[]) {
  const aliases = splitAliases(row.aliases);
  const names = new Set([row.name, row.base_name, inferBaseName(row.name), ...aliases].filter(Boolean));
  const matched = records.filter((record) => {
    if (kind === "characters") return names.has(record.name) || names.has(record.version_of) || names.has(inferBaseName(record.name));
    return names.has(record.name) || splitAliases(record.aliases).some((alias) => names.has(alias));
  });
  return matched.length ? matched : records;
}

function splitAliases(value = "") {
  return value.split(/[,，、/]/).map((item) => item.trim()).filter(Boolean);
}

function uniqueNonEmpty(values: string[]) {
  return Array.from(new Set(values.map((value) => value.trim()).filter(Boolean)));
}

function buildAssetDisplayRows(rows: Record<string, string>[], kind: AssetKind) {
  const groupOrder = new Map<string, number>();
  rows.forEach((row, index) => {
    const groupKey = getAssetGroupKey(row, kind);
    if (!groupOrder.has(groupKey)) groupOrder.set(groupKey, index);
  });
  return rows
    .map((row, rowIndex) => ({ row, rowIndex }))
    .sort((left, right) => {
      const leftGroup = getAssetGroupKey(left.row, kind);
      const rightGroup = getAssetGroupKey(right.row, kind);
      if (leftGroup !== rightGroup) return (groupOrder.get(leftGroup) ?? left.rowIndex) - (groupOrder.get(rightGroup) ?? right.rowIndex);
      const leftVersion = getAssetVersionSortKey(left.row);
      const rightVersion = getAssetVersionSortKey(right.row);
      if (leftVersion !== rightVersion) return compareAssetText(leftVersion, rightVersion);
      return left.rowIndex - right.rowIndex;
    });
}

function getAssetGroupKey(row: Record<string, string>, kind: AssetKind) {
  if (kind === "characters") {
    return normalizeAssetSortKey(row.asset_id || row.base_name || inferBaseName(row.name) || row.name || row.id);
  }
  return normalizeAssetSortKey(row.asset_id || row.name || row.id);
}

function getAssetVersionSortKey(row: Record<string, string>) {
  return [
    normalizeVersionNumber(row.version_id || row.id),
    normalizeAssetSortKey(row.first_seen),
    normalizeAssetSortKey(row.version_name),
    normalizeAssetSortKey(row.name),
  ].join("|");
}

function normalizeVersionNumber(value = "") {
  const match = value.match(/(?:_v|v)(\d+)$/i);
  return match ? match[1].padStart(6, "0") : "999999";
}

function normalizeAssetSortKey(value = "") {
  return value.trim().toLocaleLowerCase("zh-Hans-CN");
}

function compareAssetText(left: string, right: string) {
  return left.localeCompare(right, "zh-Hans-CN", { numeric: true, sensitivity: "base" });
}

function getAssetGroupIndex(rows: Record<string, string>[], row: Record<string, string>, kind: AssetKind) {
  const key = getAssetGroupKey(row, kind);
  const groups = Array.from(new Set(rows.map((item) => getAssetGroupKey(item, kind))));
  return Math.max(0, groups.indexOf(key));
}

type AssetImageReviewCandidate = {
  id: string;
  label: string;
  url: string;
  kind: "candidate";
};

function getAssetImageCandidates(row: Record<string, string>): AssetImageReviewCandidate[] {
  const parsed = parseImageCandidateList(row.image_candidates);
  const merged = parsed.filter((candidate, index, list) => candidate.url && list.findIndex((item) => item.url === candidate.url) === index);
  return merged.slice(0, 12);
}

function parseImageCandidateList(value?: string): AssetImageReviewCandidate[] {
  if (!value?.trim()) return [];
  try {
    const parsed = JSON.parse(value);
    if (!Array.isArray(parsed)) return [];
    return parsed
      .map((item, index) => {
        if (typeof item === "string") return { id: `candidate-${index}`, label: `候选 ${index + 1}`, url: item, kind: "candidate" as const };
        if (item && typeof item === "object") {
          const data = item as Record<string, unknown>;
          return {
            id: String(data.id ?? data.candidateId ?? `candidate-${index}`),
            label: String(data.label ?? data.name ?? `候选 ${index + 1}`),
            url: String(data.url ?? data.path ?? data.imageUrl ?? ""),
            kind: "candidate" as const,
          };
        }
        return { id: `candidate-${index}`, label: `候选 ${index + 1}`, url: "", kind: "candidate" as const };
      })
      .filter((item) => item.url);
  } catch {
    return value
      .split(/\n|,/)
      .map((url, index) => ({ id: `candidate-${index}`, label: `候选 ${index + 1}`, url: url.trim(), kind: "candidate" as const }))
      .filter((item) => item.url);
  }
}

function withImageVersion(url: string, version?: string) {
  const resolved = toBackendAssetImageUrl(url);
  if (!resolved || !version) return resolved;
  return `${resolved}${resolved.includes("?") ? "&" : "?"}v=${encodeURIComponent(version)}`;
}

function imagePreviewStyle(x: number, y: number): CSSProperties {
  const width = 520;
  const height = 380;
  const gap = 18;
  const viewportWidth = typeof window === "undefined" ? 1440 : window.innerWidth;
  const viewportHeight = typeof window === "undefined" ? 900 : window.innerHeight;
  const left = x + gap + width > viewportWidth ? Math.max(12, x - width - gap) : x + gap;
  const top = y + gap + height > viewportHeight ? Math.max(12, viewportHeight - height - 12) : y + gap;
  return { left, top };
}

function readFileAsDataUrl(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result || ""));
    reader.onerror = () => reject(reader.error || new Error("图片读取失败"));
    reader.readAsDataURL(file);
  });
}

function ReviewStat({ label, value, tone }: { label: string; value: number | string; tone: "normal" | "warning" | "muted" }) {
  return (
    <div className={`review-stat ${tone}`}>
      <span>{label}</span>
      <strong>{value}</strong>
    </div>
  );
}

function assetCountLabel(rows: Record<string, string>[]) {
  const subjects = new Set(rows.map((row) => row.asset_id || row.id).filter(Boolean)).size;
  return `${subjects} / ${rows.length}`;
}

function useLocalState(key: string, defaultValue: string) {
  const [value, setValue] = useState(() => localStorage.getItem(key) ?? defaultValue);

  useEffect(() => {
    localStorage.setItem(key, value);
  }, [key, value]);

  return [value, setValue] as const;
}
