import {
  Check,
  FileImage,
  History,
  ImagePlus,
  Info,
  LoaderCircle,
  Map,
  Package,
  RefreshCcw,
  Save,
  Search,
  Sparkles,
  Trash2,
  UserRound,
} from "lucide-react";
import { useEffect, useMemo, useState, type ReactNode } from "react";
import { toBackendAssetImageUrl, uploadProjectAssetImage, type AssetKind } from "../lib/assetApi";
import {
  loadSeriesAssetCatalog,
  saveSeriesAssetCatalog,
  type SeriesAssetCatalog,
  type SeriesAssetItem,
  type SeriesAssetReferenceImage,
} from "../lib/seriesAssetCatalogApi";

const KINDS: Array<{ id: AssetKind; label: string; icon: typeof UserRound }> = [
  { id: "characters", label: "人物", icon: UserRound },
  { id: "scenes", label: "场景", icon: Map },
  { id: "props", label: "道具", icon: Package },
];

type DetailTab = "identity" | "version" | "source";

export function SeriesAssetCatalogView({
  projectId,
  refreshToken = "",
  onSelectionChange,
  toolbarActions,
}: {
  projectId: string;
  refreshToken?: string;
  onSelectionChange?: (selection: { assetId: string; assetName: string; versionId: string; versionName: string }) => void;
  toolbarActions?: ReactNode;
}) {
  const [catalog, setCatalog] = useState<SeriesAssetCatalog | null>(null);
  const [savedCatalog, setSavedCatalog] = useState<SeriesAssetCatalog | null>(null);
  const [kind, setKind] = useState<AssetKind>("characters");
  const [query, setQuery] = useState("");
  const [assetId, setAssetId] = useState("");
  const [versionId, setVersionId] = useState("");
  const [detailTab, setDetailTab] = useState<DetailTab>("identity");
  const [changeNote, setChangeNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  useEffect(() => { void reload(); }, [projectId, refreshToken]);

  const rows = catalog?.assets[kind] ?? [];
  const filtered = useMemo(() => {
    const needle = query.trim().toLowerCase();
    if (!needle) return rows;
    return rows.filter((row) => [row.name, row.asset_id, ...(row.aliases ?? [])].some((value) => value.toLowerCase().includes(needle)));
  }, [query, rows]);
  const selectedAsset = rows.find((row) => row.asset_id === assetId) ?? rows[0] ?? null;
  const selectedVersion = selectedAsset?.versions.find((row) => row.version_id === versionId) ?? selectedAsset?.versions[0] ?? null;
  const dirty = Boolean(catalog && savedCatalog && JSON.stringify(catalog.assets) !== JSON.stringify(savedCatalog.assets));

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
      setSavedCatalog(clone(loaded));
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

  function updateAsset(updater: (row: SeriesAssetItem) => void) {
    if (!catalog || !selectedAsset) return;
    const next = clone(catalog);
    const target = next.assets[kind].find((row) => row.asset_id === selectedAsset.asset_id);
    if (!target) return;
    updater(target);
    setCatalog(next);
    setNotice("");
  }

  function updateVersion(updater: (row: NonNullable<typeof selectedVersion>) => void) {
    updateAsset((asset) => {
      const target = asset.versions.find((row) => row.version_id === selectedVersion?.version_id);
      if (target) updater(target);
    });
  }

  async function save() {
    if (!catalog) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const saved = await saveSeriesAssetCatalog(projectId, catalog, changeNote);
      setCatalog(clone(saved));
      setSavedCatalog(clone(saved));
      setChangeNote("");
      setNotice(`正式资产目录已保存为人工修订第 ${saved.revision} 版。`);
    } catch (saveError) {
      setError(errorMessage(saveError, "正式资产目录保存失败"));
    } finally {
      setBusy(false);
    }
  }

  async function importImage(file: File | undefined) {
    if (!file || !selectedAsset || !selectedVersion) return;
    setBusy(true);
    setError("");
    try {
      const uploaded = await uploadProjectAssetImage(projectId, kind, selectedAsset.asset_id, file.name, await fileAsDataUrl(file));
      const image: SeriesAssetReferenceImage = {
        id: uploaded.id,
        label: uploaded.label,
        url: uploaded.url,
        path: uploaded.path,
        added_at: new Date().toISOString(),
      };
      updateVersion((version) => {
        version.reference_images = [image, ...(version.reference_images ?? [])];
        if (!version.selected_reference_image) version.selected_reference_image = image.url;
      });
      setNotice("参考图已加入当前版本候选区，请保存正式资产目录。");
    } catch (uploadError) {
      setError(errorMessage(uploadError, "参考图导入失败"));
    } finally {
      setBusy(false);
    }
  }

  if (!catalog) {
    return <div className="series-catalog-empty">{busy ? <LoaderCircle className="spin" size={24} /> : <Package size={24} />}<strong>{busy ? "正在读取正式资产目录" : "正式资产目录不可用"}</strong>{error && <span>{error}</span>}</div>;
  }

  const referenceImages = selectedVersion?.reference_images ?? [];
  const selectedImage = selectedVersion ? findSelectedImage(selectedVersion.selected_reference_image, referenceImages) : null;
  const categoryLabel = KINDS.find((entry) => entry.id === kind)?.label ?? "资产";

  return (
    <div className="series-catalog">
      <header className="series-catalog-toolbar">
        <div className="series-catalog-kind-tabs">
          {KINDS.map((entry) => {
            const Icon = entry.icon;
            return (
              <button
                key={entry.id}
                className={kind === entry.id ? "active" : ""}
                onClick={() => {
                  setKind(entry.id);
                  setQuery("");
                  setAssetId(catalog.assets[entry.id][0]?.asset_id ?? "");
                  setVersionId("");
                  setDetailTab("identity");
                }}
              ><Icon size={15} />{entry.label}<span>{catalog.counts[entry.id].assets}</span></button>
            );
          })}
        </div>
        <label className="series-catalog-search"><Search size={15} /><input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="搜索名称、别名或 ID" /></label>
        {toolbarActions && <div className="series-catalog-toolbar-actions">{toolbarActions}</div>}
        <button title="重新读取" disabled={busy || dirty} onClick={() => void reload()}><RefreshCcw size={16} /></button>
      </header>

      {(error || notice) && <div className={`series-catalog-message ${error ? "error" : "success"}`}>{error || notice}</div>}

      <div className="series-catalog-layout">
        <aside className="series-catalog-list">
          <header><strong>{categoryLabel}资产</strong><span>{filtered.length} / {rows.length}</span></header>
          {filtered.map((row) => {
            const readyVersions = row.versions.filter(hasSelectedReference).length;
            return (
              <button
                key={row.asset_id}
                className={selectedAsset?.asset_id === row.asset_id ? "active" : ""}
                onClick={() => { setAssetId(row.asset_id); setVersionId(row.versions[0]?.version_id ?? ""); setDetailTab("identity"); }}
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
                <span>{categoryLabel}身份</span>
                <h3>{selectedAsset.name}</h3>
                <code>{selectedAsset.asset_id}</code>
              </div>
              <p>{selectedAsset.basic_description || "尚未填写资产身份说明"}</p>
              <div className="series-catalog-asset-progress">
                <strong>{selectedAsset.versions.filter(hasSelectedReference).length}/{selectedAsset.versions.length}</strong>
                <span>版本已定图</span>
              </div>
            </header>

            <section className="series-catalog-version-strip" aria-label="资产版本">
              <header><span>版本</span><strong>{selectedAsset.versions.length}</strong></header>
              <div>
                {selectedAsset.versions.map((version, index) => {
                  const versionReference = versionReferenceUrl(version);
                  return (
                    <button key={version.version_id} className={selectedVersion.version_id === version.version_id ? "active" : ""} onClick={() => { setVersionId(version.version_id); setDetailTab("version"); }}>
                      <span className="series-catalog-version-thumb">{versionReference ? <img src={toBackendAssetImageUrl(versionReference)} alt="" /> : String(index + 1).padStart(2, "0")}</span>
                      <span><strong>{version.name}</strong><small>{version.version_trigger || "未填写切换条件"}</small></span>
                      {hasSelectedReference(version) && <Check size={14} />}
                    </button>
                  );
                })}
              </div>
            </section>

            <div className="series-catalog-production">
              <section className="series-catalog-visual-stage">
                <header className="series-catalog-section-head">
                  <div><strong>{selectedVersion.name}</strong><span>{selectedVersion.version_id} · 当前正式参考</span></div>
                  <div className="series-catalog-image-actions">
                    <button disabled title="版本级生图接口接入后启用"><Sparkles size={15} />生成图片</button>
                    <label className="series-catalog-upload"><ImagePlus size={15} />导入图片<input type="file" accept="image/*" onChange={(event) => { void importImage(event.target.files?.[0]); event.currentTarget.value = ""; }} /></label>
                  </div>
                </header>
                <div className={`series-catalog-selected-image ${selectedImage ? "has-image" : ""}`}>
                  {selectedImage ? (
                    <>
                      <img src={toBackendAssetImageUrl(selectedImage.url || selectedImage.path || "")} alt={selectedImage.label || selectedVersion.name} />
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
                          <button className="series-catalog-candidate-preview" title="设为正式参考图" onClick={() => updateVersion((row) => { row.selected_reference_image = image.url || image.path || ""; })}>
                            <img src={toBackendAssetImageUrl(image.url || image.path || "")} alt={image.label} />
                            {selected && <span><Check size={13} />已选</span>}
                          </button>
                          <div><strong>{image.label || "参考图"}</strong><button title="从当前版本移除" onClick={() => updateVersion((row) => { row.reference_images = (row.reference_images ?? []).filter((item) => item.id !== image.id); if (isSelectedImage(row.selected_reference_image, image)) row.selected_reference_image = ""; })}><Trash2 size={14} /></button></div>
                        </article>
                      );
                    })}
                    {!referenceImages.length && <div className="series-catalog-no-images"><FileImage size={20} /><span>导入后，候选图会显示在这里</span></div>}
                  </div>
                </div>
              </section>

              <section className="series-catalog-details">
                <nav>
                  <button className={detailTab === "identity" ? "active" : ""} onClick={() => setDetailTab("identity")}><Info size={14} />身份资料</button>
                  <button className={detailTab === "version" ? "active" : ""} onClick={() => setDetailTab("version")}><FileImage size={14} />版本设计</button>
                  <button className={detailTab === "source" ? "active" : ""} onClick={() => setDetailTab("source")}><History size={14} />来源依据</button>
                </nav>

                {detailTab === "identity" && (
                  <div className="series-catalog-fields">
                    <label><span>资产名称</span><input value={selectedAsset.name} onChange={(event) => updateAsset((row) => { row.name = event.target.value; })} /></label>
                    <label><span>别名 <small>逗号分隔</small></span><input value={(selectedAsset.aliases ?? []).join("，")} onChange={(event) => updateAsset((row) => { row.aliases = splitAliases(event.target.value, row.name); })} /></label>
                    <label><span>资产身份说明</span><textarea className="identity-description" value={selectedAsset.basic_description ?? ""} onChange={(event) => updateAsset((row) => { row.basic_description = event.target.value; })} /></label>
                    <p className="series-catalog-field-note">这里描述跨版本不变的身份。服装、年龄阶段和状态变化写入对应版本。</p>
                  </div>
                )}

                {detailTab === "version" && (
                  <div className="series-catalog-fields">
                    <label><span>版本名称</span><input value={selectedVersion.name} onChange={(event) => updateVersion((row) => { row.name = event.target.value; })} /></label>
                    <label><span>版本切换条件</span><input value={selectedVersion.version_trigger ?? ""} onChange={(event) => updateVersion((row) => { row.version_trigger = event.target.value; })} placeholder="何时开始使用这个版本" /></label>
                    <label><span>版本简述</span><textarea value={selectedVersion.brief_description ?? ""} onChange={(event) => updateVersion((row) => { row.brief_description = event.target.value; })} /></label>
                    <label><span>生产设计说明</span><textarea className="production-description" value={selectedVersion.design_description ?? ""} onChange={(event) => updateVersion((row) => { row.design_description = event.target.value; })} /></label>
                  </div>
                )}

                {detailTab === "source" && (
                  <div className="series-catalog-source">
                    <section><span>首次出现</span><strong>{sourceLocation(selectedVersion.first_seen ?? selectedAsset.first_seen)}</strong></section>
                    <section><span>稳定身份 ID</span><code>{selectedAsset.asset_id}</code></section>
                    <section><span>稳定版本 ID</span><code>{selectedVersion.version_id}</code></section>
                    <details><summary>查看版本来源记录</summary><pre>{readableSource(selectedVersion.sources ?? selectedAsset.sources)}</pre></details>
                  </div>
                )}
              </section>
            </div>
          </main>
        ) : <div className="series-catalog-empty"><Package size={24} /><strong>当前分类没有资产</strong></div>}
      </div>

      <footer className="series-catalog-savebar">
        <span className={dirty ? "dirty" : ""}>{dirty ? "存在尚未保存的人工修订" : `正式目录第 ${catalog.revision} 次人工修订`}</span>
        <input value={changeNote} onChange={(event) => setChangeNote(event.target.value)} placeholder="本次修改说明（可选）" />
        <button disabled={!dirty || busy} onClick={() => { if (savedCatalog) setCatalog(clone(savedCatalog)); }}><RefreshCcw size={15} />撤销</button>
        <button className="primary-button" disabled={!dirty || busy} onClick={() => void save()}>{busy ? <LoaderCircle className="spin" size={15} /> : <Save size={15} />}保存正式目录</button>
      </footer>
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

function sourceLocation(firstSeen: SeriesAssetItem["first_seen"] | undefined) {
  if (!firstSeen) return "未记录";
  return [firstSeen.episode_id, firstSeen.scene_id, firstSeen.source_ref].filter(Boolean).join(" · ") || "未记录";
}

function readableSource(sources: unknown[] | undefined) {
  if (!sources?.length) return "暂无来源记录";
  return JSON.stringify(sources, null, 2);
}

function splitAliases(value: string, name: string) {
  return Array.from(new Set(value.split(/[,，、;；\n]/).map((item) => item.trim()).filter((item) => item && item !== name)));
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
