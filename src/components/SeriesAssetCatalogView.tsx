import {
  Check,
  FileImage,
  History,
  ImagePlus,
  Sparkles,
  Info,
  LoaderCircle,
  Map,
  Maximize2,
  Package,
  RefreshCcw,
  Search,
  TriangleAlert,
  Trash2,
  UserRound,
} from "lucide-react";
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { toBackendAssetImageUrl, type AssetKind } from "../lib/assetApi";
import { getBackendSettings, listBackendImageTasks, type BackendImageTask } from "../lib/backendStatusApi";
import type { ImageGenerationPreset } from "../lib/providerConfig";
import {
  deleteSeriesAssetCatalogItem,
  loadSeriesAssetCatalog,
  saveSeriesAssetCatalog,
  uploadSeriesAssetCatalogImage,
  generateSeriesAssetPrompt,
  generateSeriesAssetImage,
  type SeriesAssetCatalog,
  type SeriesAssetItem,
  type SeriesAssetReferenceImage,
} from "../lib/seriesAssetCatalogApi";

const KINDS: Array<{ id: AssetKind; label: string; icon: typeof UserRound }> = [
  { id: "characters", label: "人物", icon: UserRound },
  { id: "scenes", label: "场景", icon: Map },
  { id: "props", label: "道具", icon: Package },
];

type DetailTab = "details" | "source";

export function SeriesAssetCatalogView({
  projectId,
  refreshToken = "",
  runWarnings = [],
  stale = false,
  onAcknowledgeCurrent,
  onSelectionChange,
  toolbarActions,
}: {
  projectId: string;
  refreshToken?: string;
  runWarnings?: string[];
  stale?: boolean;
  onAcknowledgeCurrent?: () => void;
  onSelectionChange?: (selection: { assetId: string; assetName: string; versionId: string; versionName: string }) => void;
  toolbarActions?: ReactNode;
}) {
  const [catalog, setCatalog] = useState<SeriesAssetCatalog | null>(null);
  const [kind, setKind] = useState<AssetKind>("characters");
  const [query, setQuery] = useState("");
  const [assetId, setAssetId] = useState("");
  const [versionId, setVersionId] = useState("");
  const [detailTab, setDetailTab] = useState<DetailTab>("details");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [saveStatus, setSaveStatus] = useState<"saved" | "dirty" | "saving" | "failed">("saved");
  const [hoverZoom, setHoverZoom] = useState(false);
  const [imageHovered, setImageHovered] = useState(false);
  const [operationStatus, setOperationStatus] = useState<"idle" | "prompt" | "image">("idle");
  const [generationState, setGenerationState] = useState<Record<string, string>>({});
  const [imagePresets, setImagePresets] = useState<ImageGenerationPreset[]>([]);
  const [zoomOrigin, setZoomOrigin] = useState("50% 50%");
  const latestCatalogRef = useRef<SeriesAssetCatalog | null>(null);
  const savedCatalogRef = useRef<SeriesAssetCatalog | null>(null);
  const saveTimerRef = useRef<number | null>(null);
  const saveInFlightRef = useRef<Promise<void> | null>(null);
  const saveRequestedRef = useRef(false);

  useEffect(() => { void reload(); void getBackendSettings().then((settings) => setImagePresets(settings.image.presets ?? [])).catch(() => setImagePresets([])); }, [projectId, refreshToken]);

  useEffect(() => {
    let disposed = false;
    void listBackendImageTasks(120).then(({ tasks }) => {
      if (disposed) return;
      const next: Record<string, string> = {};
      tasks.filter((task: BackendImageTask) => task.projectId === projectId && task.assetKind && task.assetId && task.versionId)
        .forEach((task: BackendImageTask) => {
          const key = `${task.assetKind}/${task.assetId}/${task.versionId}`;
          next[key] = task.status === "running" ? "生成中" : task.status === "success" ? "完成" : "失败";
        });
      setGenerationState((current) => ({ ...current, ...next }));
    }).catch(() => undefined);
    return () => { disposed = true; };
  }, [projectId, refreshToken]);

  const rows = catalog?.assets[kind] ?? [];
  const filtered = useMemo(() => {
    const needle = query.trim().toLowerCase();
    if (!needle) return rows;
    return rows.filter((row) => [row.name, row.asset_id, ...(row.aliases ?? [])].some((value) => value.toLowerCase().includes(needle)));
  }, [query, rows]);
  const selectedAsset = rows.find((row) => row.asset_id === assetId) ?? rows[0] ?? null;
  const selectedVersion = selectedAsset?.versions.find((row) => row.version_id === versionId) ?? selectedAsset?.versions[0] ?? null;
  const dirty = Boolean(catalog && savedCatalogRef.current && JSON.stringify(catalog.assets) !== JSON.stringify(savedCatalogRef.current.assets));

  useEffect(() => {
    const blockUnsafeRefresh = (event: BeforeUnloadEvent) => {
      const latest = latestCatalogRef.current;
      const saved = savedCatalogRef.current;
      if (!latest || !saved || JSON.stringify(latest.assets) === JSON.stringify(saved.assets)) return;
      event.preventDefault();
    };
    window.addEventListener("beforeunload", blockUnsafeRefresh);
    return () => window.removeEventListener("beforeunload", blockUnsafeRefresh);
  }, []);

  useEffect(() => {
    if (!selectedAsset) {
      setAssetId("");
      setVersionId("");
      return;
    }
    if (selectedAsset.asset_id !== assetId) setAssetId(selectedAsset.asset_id);
    if (!selectedAsset.versions.some((row) => row.version_id === versionId)) setVersionId(selectedAsset.versions[0]?.version_id ?? "");
  }, [kind, rows, assetId, versionId, selectedAsset]);

  useEffect(() => {
    if (selectedAsset && selectedVersion) {
      onSelectionChange?.({
        assetId: selectedAsset.asset_id,
        assetName: selectedAsset.name,
        versionId: selectedVersion.version_id,
        versionName: selectedVersion.name,
      });
    }
  }, [selectedAsset?.asset_id, selectedAsset?.name, selectedVersion?.version_id, selectedVersion?.name, onSelectionChange]);

  async function reload() {
    setBusy(true);
    setError("");
    try {
      const loaded = await loadSeriesAssetCatalog(projectId);
      setCatalog(clone(loaded));
      latestCatalogRef.current = clone(loaded);
      savedCatalogRef.current = clone(loaded);
      setSaveStatus("saved");
      const first = loaded.assets[kind][0] ?? loaded.assets.characters[0] ?? loaded.assets.scenes[0] ?? loaded.assets.props[0];
      if (first) {
        const nextKind = KINDS.find((entry) => loaded.assets[entry.id].some((row) => row.asset_id === first.asset_id))?.id ?? kind;
        setKind(nextKind);
        setAssetId(first.asset_id);
        setVersionId(first.versions[0]?.version_id ?? "");
      }
    } catch (loadError) {
      setError(errorMessage(loadError, "正式资产目录读取失败"));
    } finally {
      setBusy(false);
    }
  }

  function updateAsset(updater: (row: SeriesAssetItem) => void, saveImmediately = false) {
    if (!catalog || !selectedAsset) return;
    const next = clone(catalog);
    const target = next.assets[kind].find((row) => row.asset_id === selectedAsset.asset_id);
    if (!target) return;
    updater(target);
    setCatalog(next);
    latestCatalogRef.current = next;
    setNotice("");
    setSaveStatus("dirty");
    scheduleSave(saveImmediately);
  }

  function updateVersion(updater: (row: NonNullable<typeof selectedVersion>) => void, saveImmediately = false) {
    updateAsset((asset) => {
      const target = asset.versions.find((row) => row.version_id === selectedVersion?.version_id);
      if (target) updater(target);
    }, saveImmediately);
  }

  function scheduleSave(immediate = false) {
    if (saveTimerRef.current !== null) window.clearTimeout(saveTimerRef.current);
    saveTimerRef.current = window.setTimeout(() => { void flushSave(); }, immediate ? 0 : 700);
  }

  async function flushSave(): Promise<void> {
    if (saveTimerRef.current !== null) {
      window.clearTimeout(saveTimerRef.current);
      saveTimerRef.current = null;
    }
    if (saveInFlightRef.current) {
      saveRequestedRef.current = true;
      await saveInFlightRef.current;
      return;
    }
    const snapshot = latestCatalogRef.current ? clone(latestCatalogRef.current) : null;
    const lastSaved = savedCatalogRef.current;
    if (!snapshot || (lastSaved && JSON.stringify(snapshot.assets) === JSON.stringify(lastSaved.assets))) {
      setSaveStatus("saved");
      return;
    }
    setSaveStatus("saving");
    setError("");
    const task = (async () => {
      try {
        const saved = await saveSeriesAssetCatalog(projectId, snapshot, "自动保存资产目录维护");
        savedCatalogRef.current = clone(saved);
        const latest = latestCatalogRef.current;
        if (latest && JSON.stringify(latest.assets) === JSON.stringify(snapshot.assets)) {
          latestCatalogRef.current = clone(saved);
          setCatalog(clone(saved));
        } else if (latest) {
          const rebased = { ...latest, revision: saved.revision, updatedAt: saved.updatedAt };
          latestCatalogRef.current = rebased;
          setCatalog(clone(rebased));
          saveRequestedRef.current = true;
        }
        setSaveStatus("saved");
      } catch (saveError) {
        setSaveStatus("failed");
        setError(errorMessage(saveError, "自动保存失败，本地修改仍保留"));
      }
    })();
    saveInFlightRef.current = task;
    await task;
    saveInFlightRef.current = null;
    if (saveRequestedRef.current) {
      saveRequestedRef.current = false;
      await flushSave();
    }
  }

  async function importImage(file: File | undefined) {
    if (!file || !selectedAsset || !selectedVersion) return;
    setBusy(true);
    setError("");
    try {
      await flushSave();
      const current = latestCatalogRef.current;
      if (!current) return;
      if (!savedCatalogRef.current || JSON.stringify(current.assets) !== JSON.stringify(savedCatalogRef.current.assets)) throw new Error("请先处理自动保存失败，再导入图片。");
      const saved = await uploadSeriesAssetCatalogImage(projectId, current, kind, selectedAsset.asset_id, selectedVersion.version_id, file.name, await fileAsDataUrl(file));
      applyServerCatalog(saved);
      setNotice("参考图已导入并写入当前版本。");
    } catch (uploadError) {
      setError(errorMessage(uploadError, "参考图导入失败"));
    } finally {
      setBusy(false);
    }
  }

  async function runPromptGeneration() {
    if (!selectedAsset || !selectedVersion || !catalog) return;
    if (selectedVersion.image_prompt?.trim() && !window.confirm("当前版本已有生图提示词，重新生成会覆盖它。确定继续吗？")) return;
    setOperationStatus("prompt");
    setError("");
    try {
      await flushSave();
      const current = latestCatalogRef.current;
      if (!current) return;
      const saved = await generateSeriesAssetPrompt(projectId, current, kind, selectedAsset.asset_id, selectedVersion.version_id);
      applyServerCatalog(saved);
      setNotice("生图提示词已生成并保存。");
    } catch (operationError) {
      setError(errorMessage(operationError, "生图提示词生成失败"));
    } finally {
      setOperationStatus("idle");
    }
  }

  async function runImageGeneration(targetVersion = selectedVersion, targetAsset = selectedAsset) {
    if (!targetAsset || !targetVersion || !catalog) return;
    const key = String(kind) + "/" + targetAsset.asset_id + "/" + targetVersion.version_id;
    setGenerationState((current) => ({ ...current, [key]: "生成中" }));
    setOperationStatus("image");
    setError("");
    try {
      await flushSave();
      const current = latestCatalogRef.current;
      if (!current) return;
      const saved = await generateSeriesAssetImage(projectId, current, kind, targetAsset.asset_id, targetVersion.version_id, targetVersion.image_preset_id || "");
      applyServerCatalog(saved);
      setNotice("候选图已生成并保存。");
      setGenerationState((state) => ({ ...state, [key]: "完成" }));
    } catch (operationError) {
      setGenerationState((state) => ({ ...state, [key]: "失败" }));
      setError(errorMessage(operationError, "生图失败"));
    } finally {
      setOperationStatus("idle");
    }
  }

  async function runBatchGeneration() {
    if (!catalog) return;
    const targets = rows.flatMap((row) => row.versions.filter((version) => version.image_prompt?.trim()).map((version) => ({ row, version })));
    if (!targets.length) {
      setNotice("当前类别没有已填写生图提示词的版本。");
      return;
    }
    if (!window.confirm("将按当前参数依次生成当前类别的 " + targets.length + " 个版本。缺少提示词的版本会跳过。继续吗？")) return;
    for (const target of targets) {
      setAssetId(target.row.asset_id);
      setVersionId(target.version.version_id);
      await runImageGeneration(target.version, target.row);
    }
  }

  function applyServerCatalog(saved: SeriesAssetCatalog) {
    const next = clone(saved);
    latestCatalogRef.current = next;
    savedCatalogRef.current = clone(next);
    setCatalog(next);
    setSaveStatus("saved");
  }

  async function deleteItem(target: "asset" | "version") {
    if (!selectedAsset || !selectedVersion) return;
    const label = target === "asset" ? `资产“${selectedAsset.name}”及其全部版本` : `版本“${selectedVersion.name}”`;
    if (!window.confirm(`确定删除${label}？\n\n对应 ID、参考图和依赖它的场记/本集资产快照会一并清理，且无法撤销。`)) return;
    setBusy(true);
    setError("");
    try {
      await flushSave();
      const current = latestCatalogRef.current;
      if (!current) return;
      if (!savedCatalogRef.current || JSON.stringify(current.assets) !== JSON.stringify(savedCatalogRef.current.assets)) throw new Error("请先处理自动保存失败，再删除资产记录。");
      const saved = await deleteSeriesAssetCatalogItem(projectId, current, kind, selectedAsset.asset_id, target === "version" ? selectedVersion.version_id : "");
      applyServerCatalog(saved);
      setAssetId(saved.assets[kind][0]?.asset_id ?? "");
      setVersionId("");
      setNotice(`${label}已删除。`);
    } catch (deleteError) {
      setError(errorMessage(deleteError, "删除失败"));
    } finally {
      setBusy(false);
    }
  }

  if (!catalog) {
    return <div className="series-catalog-empty">{busy ? <LoaderCircle className="spin" size={24} /> : <Package size={24} />}<strong>{busy ? "正在读取正式资产目录" : "正式资产目录不可用"}</strong>{error && <span>{error}</span>}</div>;
  }

  const referenceImages = selectedVersion?.reference_images ?? [];
  const selectedImage = selectedVersion ? findSelectedImage(selectedVersion.selected_reference_image, referenceImages) : null;
  return (
    <div className="series-catalog">
      <header className="series-catalog-toolbar">
        {toolbarActions && <div className="series-catalog-toolbar-actions">{toolbarActions}</div>}
        <div className={`series-catalog-edit-actions ${saveStatus}`}><span>{saveStatus === "saving" ? "正在保存" : saveStatus === "failed" ? "保存失败" : dirty ? "等待自动保存" : "已自动保存"}</span></div>
        <button title="重新读取" disabled={busy || dirty || saveStatus === "saving"} onClick={() => void reload()}><RefreshCcw size={16} /></button>
      </header>

      {(error || notice) && <div className={`series-catalog-message ${error ? "error" : "success"}`}>{error || notice}</div>}
      {(stale || runWarnings.length > 0) && <section className="series-catalog-notices" aria-label="资产工作台提醒">
        {stale && <div className="warning"><TriangleAlert size={15} /><span><strong>上游内容已变化</strong> 当前仍显示上次确认的正式资产目录。</span>{onAcknowledgeCurrent && <button onClick={onAcknowledgeCurrent}>继续使用当前目录</button>}</div>}
        {runWarnings.map((warning, index) => <div className="notice" key={`${warning}-${index}`}><Info size={15} /><span>{warning}</span></div>)}
      </section>}

      <div className="series-catalog-layout">
        <aside className="series-catalog-list">
          <div className="series-catalog-list-tools">
            <label className="series-catalog-search"><Search size={14} /><input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="搜索资产" /></label>
          </div>
          <nav className="series-catalog-kind-tabs" aria-label="资产分类">
            {KINDS.map((entry) => {
              const Icon = entry.icon;
              return <button key={entry.id} className={kind === entry.id ? "active" : ""} onClick={() => {
                setKind(entry.id);
                setQuery("");
                setAssetId(catalog.assets[entry.id][0]?.asset_id ?? "");
                setVersionId("");
                setDetailTab("details");
              }}><Icon size={15} /><span>{entry.label}</span><em>{catalog.counts[entry.id].assets}</em></button>;
            })}
          </nav>
          {filtered.map((row) => {
            const readyVersions = row.versions.filter(hasSelectedReference).length;
            return (
              <button
                key={row.asset_id}
                className={selectedAsset?.asset_id === row.asset_id ? "active" : ""}
                onClick={() => { setAssetId(row.asset_id); setVersionId(row.versions[0]?.version_id ?? ""); setDetailTab("details"); }}
              >
                <span className="series-catalog-thumb">{referenceUrl(row) ? <img src={toBackendAssetImageUrl(referenceUrl(row))} alt="" /> : row.name.slice(0, 1)}</span>
                <span className="series-catalog-list-copy"><strong>{row.name}</strong><small>{row.versions.length} 个版本 · {readyVersions === row.versions.length && row.versions.length ? "图片齐备" : `${readyVersions} 个已定图`}</small></span>
                <span className={`series-catalog-ready-dot ${readyVersions === row.versions.length && row.versions.length ? "ready" : ""}`} title={readyVersions === row.versions.length ? "图片齐备" : "仍有版本未定图"} />
              </button>
            );
          })}
          {!filtered.length && <p>没有符合条件的资产。</p>}
        </aside>

        {selectedAsset && selectedVersion ? (
          <main className="series-catalog-workbench">
            <header className="series-catalog-asset-head">
              <div className="series-catalog-asset-title">
                <h3>{selectedAsset.name}</h3>
                <button title="删除整个资产" className="danger-button" disabled={busy} onClick={() => void deleteItem("asset")}><Trash2 size={14} /></button>
              </div>
              <section className="series-catalog-version-strip" aria-label="资产版本">
                {selectedAsset.versions.map((version, index) => {
                  const versionReference = versionReferenceUrl(version);
                  return (
                    <button key={version.version_id} className={selectedVersion.version_id === version.version_id ? "active" : ""} onClick={() => { setVersionId(version.version_id); setDetailTab("details"); }}>
                      <span className="series-catalog-version-thumb">{versionReference ? <img src={toBackendAssetImageUrl(versionReference)} alt="" /> : String(index + 1).padStart(2, "0")}</span>
                      <span><strong>{version.name}</strong><small>{version.version_trigger || "未填写切换条件"}</small></span>
                      {hasSelectedReference(version) && <Check size={14} />}
                    </button>
                  );
                })}
              </section>
              <p>{selectedAsset.basic_description || "尚未填写资产身份说明"}</p>
            </header>

            <div className="series-catalog-production">
              <section className="series-catalog-visual-stage">
                <header className="series-catalog-section-head">
                  <div><strong>{selectedVersion.name}</strong><span>{selectedVersion.version_id} · 当前正式参考</span></div>
                  <div className="series-catalog-image-actions">
                    <label className="series-catalog-upload"><ImagePlus size={15} />导入图片<input type="file" accept="image/*" disabled={busy || saveStatus === "saving"} onChange={(event) => { void importImage(event.target.files?.[0]); event.currentTarget.value = ""; }} /></label>
                    <button className={hoverZoom ? "active" : ""} title="悬停放大正式图" onClick={() => setHoverZoom((value) => !value)}><Maximize2 size={15} />悬停放大</button>
                    <button onClick={() => void runImageGeneration()} disabled={busy || operationStatus !== "idle" || !selectedVersion.image_prompt?.trim()}><Sparkles size={15} />{operationStatus === "image" ? "生成中" : "生成图片"}</button>
                    <button onClick={() => void runBatchGeneration()} disabled={busy || operationStatus !== "idle"}><Sparkles size={15} />批量生成{KINDS.find((entry) => entry.id === kind)?.label}</button>
                    <button title={selectedAsset.versions.length <= 1 ? "资产至少保留一个版本；可删除整个资产" : "删除当前版本"} className="danger-button" disabled={busy || selectedAsset.versions.length <= 1} onClick={() => void deleteItem("version")}><Trash2 size={14} /></button>
                  </div>
                </header>
                <div className={`series-catalog-selected-image ${selectedImage ? "has-image" : ""}`} onMouseEnter={() => setImageHovered(true)} onMouseLeave={() => setImageHovered(false)} onMouseMove={(event) => {
                  if (!hoverZoom) return;
                  const box = event.currentTarget.getBoundingClientRect();
                  setZoomOrigin(`${((event.clientX - box.left) / box.width) * 100}% ${((event.clientY - box.top) / box.height) * 100}%`);
                }}>
                  {selectedImage ? (
                    <>
                      <img
                        src={toBackendAssetImageUrl(selectedImage.url || selectedImage.path || "")}
                        alt={selectedImage.label || selectedVersion.name}
                        style={{ position: "absolute", inset: 0, width: "100%", height: "100%", objectFit: "contain", transform: hoverZoom && imageHovered ? "scale(2)" : "scale(1)", transformOrigin: zoomOrigin, transition: "transform 120ms ease", cursor: hoverZoom ? "zoom-in" : "default" }}
                      />
                      <span><Check size={14} />正式参考图</span>
                    </>
                  ) : (
                    <div><FileImage size={30} /><strong>当前版本尚未定图</strong><span>从候选图中选择，或先导入参考图</span></div>
                  )}
                </div>
                <div className="series-catalog-candidates">
                  <header><strong>候选图</strong><span>{referenceImages.length} 张</span></header>
                  <div className="series-catalog-image-grid">
                    {referenceImages.map((image) => {
                      const selected = isSelectedImage(selectedVersion.selected_reference_image, image);
                      return (
                        <article key={image.id || image.url} className={selected ? "selected" : ""}>
                          <button className="series-catalog-candidate-preview" title="设为正式参考图" onClick={() => updateVersion((row) => { row.selected_reference_image = image.url || image.path || ""; }, true)}>
                            <img src={toBackendAssetImageUrl(image.url || image.path || "")} alt={image.label} />
                            {selected && <span><Check size={13} />已选</span>}
                          </button>
                          <div><strong>{image.label || "参考图"}</strong></div>
                        </article>
                      );
                    })}
                    {!referenceImages.length && <div className="series-catalog-no-images"><FileImage size={20} /><span>导入后，候选图会显示在这里</span></div>}
                  </div>
                </div>
              </section>

              <section className="series-catalog-details">
                <nav>
                  <button className={detailTab === "details" ? "active" : ""} onClick={() => setDetailTab("details")}><Info size={14} />身份与版本</button>
                  <button className={detailTab === "source" ? "active" : ""} onClick={() => setDetailTab("source")}><History size={14} />来源依据</button>
                </nav>

                {detailTab === "details" && (
                  <div className="series-catalog-fields">
                    <div className="series-catalog-field-row">
                      <label><span>资产名称</span><input value={selectedAsset.name} onChange={(event) => updateAsset((row) => { row.name = event.target.value; })} onBlur={() => void flushSave()} /></label>
                      <label><span>别名 <small>逗号分隔</small></span><input value={(selectedAsset.aliases ?? []).join("，")} onChange={(event) => updateAsset((row) => { row.aliases = splitAliases(event.target.value, row.name); })} onBlur={() => void flushSave()} /></label>
                    </div>
                    <label><span>稳定身份说明</span><textarea value={selectedAsset.basic_description ?? ""} onChange={(event) => updateAsset((row) => { row.basic_description = event.target.value; })} onBlur={() => void flushSave()} /></label>
                    <div className="series-catalog-field-row">
                      <label><span>版本名称</span><input value={selectedVersion.name} onChange={(event) => updateVersion((row) => { row.name = event.target.value; })} onBlur={() => void flushSave()} /></label>
                      <label><span>版本切换条件</span><input value={selectedVersion.version_trigger ?? ""} onChange={(event) => updateVersion((row) => { row.version_trigger = event.target.value; })} onBlur={() => void flushSave()} placeholder="何时开始使用这个版本" /></label>
                    </div>
                    <label><span>版本简述</span><textarea value={selectedVersion.brief_description ?? ""} onChange={(event) => updateVersion((row) => { row.brief_description = event.target.value; })} onBlur={() => void flushSave()} /></label>
                    <label><span>生产设计说明</span><textarea className="production-description" value={selectedVersion.design_description ?? ""} onChange={(event) => updateVersion((row) => { row.design_description = event.target.value; })} onBlur={() => void flushSave()} /></label>
                    <label><span>生图提示词</span><textarea className="production-description" value={selectedVersion.image_prompt ?? ""} onChange={(event) => updateVersion((row) => { row.image_prompt = event.target.value; })} onBlur={() => void flushSave()} placeholder="可手动维护，也可由生产设计说明生成" /><button onClick={() => void runPromptGeneration()} disabled={operationStatus !== "idle"}><Sparkles size={14} />{operationStatus === "prompt" ? "生成中" : "生成/重生成提示词"}</button></label>
                    <label><span>生图参数预设 <small>不选则使用工具抽屉当前参数</small></span><select value={selectedVersion.image_preset_id ?? ""} onChange={(event) => updateVersion((row) => { row.image_preset_id = event.target.value; }, true)}><option value="">当前工具抽屉参数</option>{imagePresets.map((preset) => <option value={preset.id} key={preset.id}>{preset.name}</option>)}</select></label>
                  </div>
                )}

                {detailTab === "source" && (
                  <div className="series-catalog-source">
                    <section><span>首次出现</span><strong>{sourceLocation(selectedVersion.first_seen ?? selectedAsset.first_seen)}</strong></section>
                    <section><span>稳定身份 ID</span><code>{selectedAsset.asset_id}</code></section>
                    <section><span>稳定版本 ID</span><code>{selectedVersion.version_id}</code></section>
                    <details><summary>查看版本来源记录</summary><pre>{readableSource(selectedVersion.sources ?? selectedAsset.sources)}</pre></details>
                    <details open><summary>本目录覆盖历史</summary><div className="series-catalog-history">
                      {(catalog.sourceHistory ?? []).map((entry, index) => <article key={`${entry.applied_candidate_ref ?? "source"}-${index}`}><strong>{(entry.episode_ids ?? []).join("、") || "未记录分集"}</strong><span>{entry.applied_candidate_ref || "未记录候选引用"}</span></article>)}
                      {!catalog.sourceHistory?.length && <span>暂无覆盖记录</span>}
                    </div></details>
                  </div>
                )}
              </section>
            </div>
          </main>
        ) : <div className="series-catalog-empty"><Package size={24} /><strong>当前分类没有资产</strong></div>}
      </div>

    </div>
  );
}

function hasSelectedReference(version: SeriesAssetItem["versions"][number]) {
  return Boolean(version.selected_reference_image);
}

function versionReferenceUrl(version: SeriesAssetItem["versions"][number]) {
  return version.selected_reference_image || version.reference_images?.[0]?.url || version.reference_images?.[0]?.path || "";
}

function referenceUrl(asset: SeriesAssetItem) {
  return asset.versions.map(versionReferenceUrl).find(Boolean) || "";
}

function isSelectedImage(selectedReference: string | undefined, image: SeriesAssetReferenceImage) {
  return Boolean(selectedReference && (selectedReference === image.url || selectedReference === image.path));
}

function findSelectedImage(selectedReference: string | undefined, images: SeriesAssetReferenceImage[]) {
  return images.find((image) => isSelectedImage(selectedReference, image)) ?? null;
}

function splitAliases(value: string, name: string) {
  return Array.from(new Set(value.split(/[,，、;；\n]/).map((item) => item.trim()).filter((item) => item && item !== name)));
}

function sourceLocation(firstSeen: SeriesAssetItem["first_seen"] | undefined) {
  if (!firstSeen) return "未记录";
  return [firstSeen.episode_id, firstSeen.scene_id, firstSeen.source_ref].filter(Boolean).join(" · ") || "未记录";
}

function readableSource(sources: unknown[] | undefined) {
  if (!sources?.length) return "暂无来源记录";
  return JSON.stringify(sources, null, 2);
}

function clone<T>(value: T): T {
  return JSON.parse(JSON.stringify(value)) as T;
}

function fileAsDataUrl(file: File) {
  return new Promise<string>((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result || ""));
    reader.onerror = () => reject(reader.error);
    reader.readAsDataURL(file);
  });
}

function errorMessage(error: unknown, fallback: string) {
  return error instanceof Error ? error.message : fallback;
}
