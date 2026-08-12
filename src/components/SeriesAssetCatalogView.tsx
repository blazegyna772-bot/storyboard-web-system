import { Check, FileImage, ImagePlus, LoaderCircle, RefreshCcw, Save, Search, Trash2, UserRound, Map, Package } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { toBackendAssetImageUrl, uploadProjectAssetImage, type AssetKind } from "../lib/assetApi";
import { loadSeriesAssetCatalog, saveSeriesAssetCatalog, type SeriesAssetCatalog, type SeriesAssetItem, type SeriesAssetReferenceImage } from "../lib/seriesAssetCatalogApi";

const KINDS: Array<{ id: AssetKind; label: string; icon: typeof UserRound }> = [
  { id: "characters", label: "人物", icon: UserRound },
  { id: "scenes", label: "场景", icon: Map },
  { id: "props", label: "道具", icon: Package },
];

export function SeriesAssetCatalogView({ projectId, refreshToken = "", onSelectionChange }: { projectId: string; refreshToken?: string; onSelectionChange?: (selection: { assetId: string; assetName: string; versionId: string; versionName: string }) => void }) {
  const [catalog, setCatalog] = useState<SeriesAssetCatalog | null>(null);
  const [savedCatalog, setSavedCatalog] = useState<SeriesAssetCatalog | null>(null);
  const [kind, setKind] = useState<AssetKind>("characters");
  const [query, setQuery] = useState("");
  const [assetId, setAssetId] = useState("");
  const [versionId, setVersionId] = useState("");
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
    if (selectedAsset && selectedVersion) onSelectionChange?.({ assetId: selectedAsset.asset_id, assetName: selectedAsset.name, versionId: selectedVersion.version_id, versionName: selectedVersion.name });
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
      const image: SeriesAssetReferenceImage = { id: uploaded.id, label: uploaded.label, url: uploaded.url, path: uploaded.path, added_at: new Date().toISOString() };
      updateVersion((version) => {
        version.reference_images = [image, ...(version.reference_images ?? [])];
        if (!version.selected_reference_image) version.selected_reference_image = image.url;
      });
      setNotice("参考图已导入候选区，请保存正式资产目录。")
    } catch (uploadError) {
      setError(errorMessage(uploadError, "参考图导入失败"));
    } finally {
      setBusy(false);
    }
  }

  if (!catalog) return <div className="series-catalog-empty">{busy ? <LoaderCircle className="spin" size={24} /> : <Package size={24} />}<strong>{busy ? "正在读取正式资产目录" : "正式资产目录不可用"}</strong>{error && <span>{error}</span>}</div>;

  const referenceImages = selectedVersion?.reference_images ?? [];
  return (
    <div className="series-catalog">
      <header className="series-catalog-toolbar">
        <div className="series-catalog-kind-tabs">
          {KINDS.map((entry) => {
            const Icon = entry.icon;
            return <button key={entry.id} className={kind === entry.id ? "active" : ""} onClick={() => { setKind(entry.id); setQuery(""); setAssetId(catalog.assets[entry.id][0]?.asset_id ?? ""); setVersionId(""); }}><Icon size={15} />{entry.label}<span>{catalog.counts[entry.id].assets}</span></button>;
          })}
        </div>
        <label className="series-catalog-search"><Search size={15} /><input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="搜索名称、别名或 ID" /></label>
        <button title="重新读取" disabled={busy || dirty} onClick={() => void reload()}><RefreshCcw size={16} /></button>
      </header>

      {(error || notice) && <div className={`series-catalog-message ${error ? "error" : "success"}`}>{error || notice}</div>}

      <div className="series-catalog-layout">
        <aside className="series-catalog-list">
          <header><strong>{KINDS.find((entry) => entry.id === kind)?.label}资产</strong><span>{filtered.length} / {rows.length}</span></header>
          {filtered.map((row) => (
            <button key={row.asset_id} className={selectedAsset?.asset_id === row.asset_id ? "active" : ""} onClick={() => { setAssetId(row.asset_id); setVersionId(row.versions[0]?.version_id ?? ""); }}>
              <span className="series-catalog-thumb">{referenceUrl(row) ? <img src={toBackendAssetImageUrl(referenceUrl(row))} alt="" /> : row.name.slice(0, 1)}</span>
              <span><strong>{row.name}</strong><small>{row.asset_id} · {row.versions.length} 个版本</small></span>
            </button>
          ))}
          {!filtered.length && <p>没有符合条件的资产。</p>}
        </aside>

        {selectedAsset && selectedVersion ? (
          <>
            <aside className="series-catalog-version-list">
              <header><div><strong>{selectedAsset.name}</strong><small>{selectedAsset.asset_id}</small></div><span>{selectedAsset.versions.length} 版</span></header>
              {selectedAsset.versions.map((version, index) => <button key={version.version_id} className={selectedVersion.version_id === version.version_id ? "active" : ""} onClick={() => setVersionId(version.version_id)}><span>{String(index + 1).padStart(2, "0")}</span><div><strong>{version.name}</strong><small>{version.version_id}</small></div></button>)}
              <div className="series-catalog-identity-note"><span>资产身份说明</span><p>{selectedAsset.basic_description || "尚未填写身份说明"}</p></div>
            </aside>
            <main className="series-catalog-editor">
              <header className="series-catalog-editor-head">
                <div><span>{KINDS.find((entry) => entry.id === kind)?.label}资产 / {selectedAsset.name}</span><h4>{selectedVersion.name}</h4></div>
                <div><code>{selectedVersion.version_id}</code><span>下游按稳定版本 ID 绑定</span></div>
              </header>
              <div className="series-catalog-editor-body">
                <section className="series-catalog-data-panel">
                  <div className="series-catalog-section-head"><div><strong>身份与版本资料</strong><span>修改后统一保存到正式目录</span></div></div>
                  <div className="series-catalog-fields two-columns">
                    <label><span>资产名称</span><input value={selectedAsset.name} onChange={(event) => updateAsset((row) => { row.name = event.target.value; })} /></label>
                    <label><span>别名 <small>逗号分隔</small></span><input value={(selectedAsset.aliases ?? []).join("，")} onChange={(event) => updateAsset((row) => { row.aliases = splitAliases(event.target.value, row.name); })} /></label>
                    <label className="wide"><span>资产身份说明</span><textarea value={selectedAsset.basic_description ?? ""} onChange={(event) => updateAsset((row) => { row.basic_description = event.target.value; })} /></label>
                    <label><span>版本名称</span><input value={selectedVersion.name} onChange={(event) => updateVersion((row) => { row.name = event.target.value; })} /></label>
                    <label><span>版本切换条件</span><input value={selectedVersion.version_trigger ?? ""} onChange={(event) => updateVersion((row) => { row.version_trigger = event.target.value; })} placeholder="何时使用这个版本" /></label>
                    <label className="wide"><span>版本简述</span><textarea value={selectedVersion.brief_description ?? ""} onChange={(event) => updateVersion((row) => { row.brief_description = event.target.value; })} /></label>
                    <label className="wide production-description"><span>生产设计说明</span><textarea value={selectedVersion.design_description ?? ""} onChange={(event) => updateVersion((row) => { row.design_description = event.target.value; })} /></label>
                  </div>
                </section>
                <section className="series-catalog-references">
                  <div className="series-catalog-section-head"><div><strong>参考图</strong><span>{referenceImages.length ? `${referenceImages.length} 张 · 选择一张作为当前参考` : "当前版本尚无图片"}</span></div><label className="series-catalog-upload"><ImagePlus size={14} />导入<input type="file" accept="image/*" onChange={(event) => { void importImage(event.target.files?.[0]); event.currentTarget.value = ""; }} /></label></div>
                  <div className="series-catalog-image-grid">
                    {referenceImages.map((image) => {
                      const selected = selectedVersion.selected_reference_image === image.url || selectedVersion.selected_reference_image === image.path;
                      return <article key={image.id || image.url} className={selected ? "selected" : ""}><img src={toBackendAssetImageUrl(image.url || image.path || "")} alt={image.label} /><div><strong>{image.label || "参考图"}</strong><span>{selected ? "当前参考" : "候选"}</span></div><button title="设为当前参考" onClick={() => updateVersion((row) => { row.selected_reference_image = image.url || image.path || ""; })}>{selected ? <Check size={14} /> : <FileImage size={14} />}</button><button title="从目录移除" onClick={() => updateVersion((row) => { row.reference_images = (row.reference_images ?? []).filter((item) => item.id !== image.id); if (row.selected_reference_image === image.url || row.selected_reference_image === image.path) row.selected_reference_image = ""; })}><Trash2 size={14} /></button></article>;
                    })}
                    {!referenceImages.length && <div className="series-catalog-no-images"><FileImage size={20} /><span>拖入或导入当前版本参考图</span></div>}
                  </div>
                </section>
              </div>
            </main>
          </>
        ) : <div className="series-catalog-empty"><Package size={24} /><strong>当前分类没有资产</strong></div>}
      </div>

      <footer className="series-catalog-savebar">
        <span>{dirty ? "存在尚未保存的人工修订" : `正式目录第 ${catalog.revision} 次人工修订`}</span>
        <input value={changeNote} onChange={(event) => setChangeNote(event.target.value)} placeholder="本次修改说明（可选）" />
        <button disabled={!dirty || busy} onClick={() => { if (savedCatalog) setCatalog(clone(savedCatalog)); }}><RefreshCcw size={15} />撤销本次修改</button>
        <button className="primary-button" disabled={!dirty || busy} onClick={() => void save()}>{busy ? <LoaderCircle className="spin" size={15} /> : <Save size={15} />}保存正式目录</button>
      </footer>
    </div>
  );
}

function referenceUrl(asset: SeriesAssetItem) {
  const version = asset.versions[0];
  if (!version) return "";
  return version.selected_reference_image || version.reference_images?.[0]?.url || version.reference_images?.[0]?.path || "";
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
