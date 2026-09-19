import { useEffect, useMemo, useState } from "react";
import { CheckCircle2, ClipboardList, Edit3, Eye, Film, FolderOpen, HardDrive, Image, Layers3, Play, Plus, RefreshCcw, Save, SlidersHorizontal, Sparkles, Terminal, Trash2, X } from "lucide-react";
import { ImageApiHealthPanel, RunHealthPanel } from "./HealthPanels";
import { getBackendPromptDescription, getBackendPromptTitle } from "../lib/promptStageCopy";
import { createBackendImageProvider, deleteBackendImageProvider, getBackendImageApiKey, getBackendLlmApiKey, listBackendAgentModels, listBackendImageModels, listBackendLlmModels, testBackendAgentSettings, testBackendImageSettings, testBackendLlmSettings, type AgentProviderConfig, type BackendHealth, type BackendSettings, type BackendLlmLog, type BackendPromptLibrary, type BackendPromptTemplateGroup, type BackendPromptVersion, type ImageProviderCatalog, type ImageProviderModel, type LlmProviderCatalog, type VideoGenerationConfig, type VideoProviderCatalog } from "../lib/backendStatusApi";
import { createBackendVideoProvider, deleteBackendVideoProvider, listBackendVideoModels, testBackendVideoSettings } from "../lib/backendStatusApi";
import { normalizeImageConfig } from "../lib/imageConfig";
import { normalizeLlmConfig } from "../lib/llmConfig";
import type { ImageGenerationConfig, LlmExecutorConfig } from "../lib/providerConfig";
import type { BackendRoot } from "../lib/projectApi";

export function ToolDrawer({
  imageConfig,
  videoConfig,
  imageProviders,
  videoProviders,
  backendHasApiKey,
  onClose,
  onRefresh,
  onImageConfigChange,
  onVideoConfigChange,
  onCreateVideoProvider,
  onDeleteVideoProvider,
}: {
  imageConfig: ImageGenerationConfig;
  videoConfig: VideoGenerationConfig;
  imageProviders: ImageProviderCatalog[];
  videoProviders: VideoProviderCatalog[];
  backendHasApiKey: boolean;
  onClose: () => void;
  onRefresh: () => void;
  onImageConfigChange: (config: ImageGenerationConfig) => void;
  onVideoConfigChange: (config: VideoGenerationConfig & { apiKey?: string }) => Promise<void>;
  onCreateVideoProvider: () => Promise<void>;
  onDeleteVideoProvider: (providerId: string) => Promise<void>;
}) {
  const [activeToolTab, setActiveToolTab] = useState<"image" | "video">("image");
  return (
    <div className="tool-overlay" role="dialog" aria-modal="true" aria-label="全局工具">
      <aside className="tool-drawer">
        <div className="drawer-header">
          <strong>工具</strong>
          <button onClick={onClose} aria-label="关闭工具面板">
            <X size={17} />
          </button>
        </div>
        <nav className="tool-drawer-tabs" aria-label="生成工具类型">
          <button className={activeToolTab === "image" ? "active" : ""} onClick={() => setActiveToolTab("image")}><Image size={15} />生图配置</button>
          <button className={activeToolTab === "video" ? "active" : ""} onClick={() => setActiveToolTab("video")}><Film size={15} />视频参数</button>
        </nav>
        {activeToolTab === "image" && <ImageConfigPanel
          config={imageConfig}
          providers={imageProviders}
          backendHasApiKey={backendHasApiKey}
          onRefresh={onRefresh}
          onChange={onImageConfigChange}
        />}
        {activeToolTab === "video" && <VideoConfigPanel config={videoConfig} providers={videoProviders} onChange={onVideoConfigChange} />}
      </aside>
    </div>
  );
}

function ImageConfigPanel({
  config,
  providers,
  backendHasApiKey,
  onRefresh,
  onChange,
}: {
  config: ImageGenerationConfig;
  providers: ImageProviderCatalog[];
  backendHasApiKey: boolean;
  onRefresh: () => void;
  onChange: (config: ImageGenerationConfig) => void;
}) {
  const [draft, setDraft] = useState(config);
  const [selectedPresetId, setSelectedPresetId] = useState("");
  const [isCreatingPreset, setIsCreatingPreset] = useState(false);
  const [newPresetName, setNewPresetName] = useState("");
  useEffect(() => {
    setDraft(config);
  }, [config]);

  const activeProvider = providers.find((provider) => provider.id === draft.provider) ?? providers[0];
  const configuredModelIds = config.profiles?.[draft.provider]?.models;
  const selectedModelIds = configuredModelIds?.length ? configuredModelIds : activeProvider?.selectedModelIds;
  const catalogModels = activeProvider?.models ?? [];
  const selectedCatalogModels = catalogModels.filter((model) => !selectedModelIds?.length || selectedModelIds.includes(model.id));
  const missingSelectedModels = (selectedModelIds ?? [])
    .filter((modelId) => !catalogModels.some((model) => model.id === modelId))
    .map((modelId): ImageProviderModel => ({
      id: modelId,
      label: modelId,
      protocol: "openai-images",
      endpointTemplate: "",
      aspectRatios: ["1:1", "16:9", "9:16", "4:3", "3:4"],
      imageSizes: [],
      defaultAspectRatio: "16:9",
      defaultImageSize: "",
      defaultSize: "1920x1080",
      supportsReferenceImages: false,
      supportsMultipleImages: false,
    }));
  const availableModels = [...selectedCatalogModels, ...missingSelectedModels];
  const activeModel = availableModels.find((model) => model.id === draft.model) ?? availableModels[0];
  const canChooseRuntimeBaseUrl = (activeProvider?.baseUrls.length ?? 0) > 1;

  function withProviderDefaults(provider: ImageProviderCatalog, current: ImageGenerationConfig): ImageGenerationConfig {
    const providerSelectedIds = current.profiles?.[provider.id]?.models?.length ? current.profiles[provider.id].models : provider.selectedModelIds;
    const providerModels = provider.models.filter((item) => !providerSelectedIds?.length || providerSelectedIds.includes(item.id));
    const model = providerModels.find((item) => item.id === current.model) ?? providerModels.find((item) => item.id === provider.defaultModel) ?? providerModels[0] ?? provider.models[0];
    return normalizeImageConfig({
      ...current,
      provider: provider.id,
      apiKey: current.profiles?.[provider.id]?.apiKey || "",
      hasApiKey: Boolean(current.profiles?.[provider.id]?.apiKey),
      baseUrl: current.baseUrl && provider.baseUrls.some((item) => item.url === current.baseUrl) ? current.baseUrl : provider.baseUrls[0]?.url ?? current.baseUrl,
      runtimeBaseUrl: provider.baseUrls.length > 1 && provider.baseUrls.some((item) => item.url === current.runtimeBaseUrl)
        ? current.runtimeBaseUrl
        : provider.baseUrls.length > 1 ? provider.baseUrls[0]?.url || "" : "",
      model: model?.id ?? current.model,
      aspectRatio: model?.defaultAspectRatio ?? current.aspectRatio,
      imageSize: model?.defaultImageSize ?? "",
      quality: model?.defaultQuality ?? current.quality,
      size: model?.defaultSize ?? current.size,
    });
  }

  function withModelDefaults(modelId: string, current: ImageGenerationConfig): ImageGenerationConfig {
    const model = activeProvider?.models.find((item) => item.id === modelId);
    if (!model) return normalizeImageConfig({ ...current, model: modelId });
    return normalizeImageConfig({
      ...current,
      model: model.id,
      aspectRatio: model.defaultAspectRatio,
      imageSize: model.defaultImageSize,
      quality: model.defaultQuality ?? current.quality,
      size: model.defaultSize,
    });
  }

  function update(next: Partial<ImageGenerationConfig>) {
    setDraft((current) => {
      let nextConfig: ImageGenerationConfig;
      if (next.provider) {
        const provider = providers.find((item) => item.id === next.provider);
        nextConfig = provider ? withProviderDefaults(provider, { ...current, ...next }) : normalizeImageConfig({ ...current, ...next });
      } else if (next.model) {
        nextConfig = withModelDefaults(next.model, { ...current, ...next });
      } else {
        nextConfig = normalizeImageConfig({ ...current, ...next });
        const model = activeProvider?.models.find((item) => item.id === nextConfig.model);
        if (next.aspectRatio && model?.sizeMap) nextConfig = normalizeImageConfig({ ...nextConfig, size: model.sizeMap[next.aspectRatio] ?? nextConfig.size });
      }
      onChange(nextConfig);
      return nextConfig;
    });
  }

  function presetFromCurrent(id: string, name: string) {
    return { id, name, provider: draft.provider, model: draft.model, baseUrl: draft.baseUrl, runtimeBaseUrl: draft.runtimeBaseUrl, aspectRatio: draft.aspectRatio, imageSize: draft.imageSize, quality: draft.quality, size: draft.size, requestTimeout: draft.requestTimeout, downloadTimeout: draft.downloadTimeout };
  }

  function applyPreset(id: string) {
    setSelectedPresetId(id);
    const preset = draft.presets?.find((item) => item.id === id);
    if (!preset) return;
    // A preset is a complete parameter snapshot. Apply it in one merge so
    // provider/model defaults cannot overwrite the saved aspect ratio.
    const nextConfig = normalizeImageConfig({ ...draft, provider: preset.provider, model: preset.model, baseUrl: preset.baseUrl, runtimeBaseUrl: preset.runtimeBaseUrl, aspectRatio: preset.aspectRatio, imageSize: preset.imageSize, quality: preset.quality, size: preset.size, requestTimeout: preset.requestTimeout, downloadTimeout: preset.downloadTimeout });
    setDraft(nextConfig);
    onChange(nextConfig);
  }

  function beginCreatePreset() {
    setNewPresetName("");
    setIsCreatingPreset(true);
  }

  function createPreset() {
    const name = newPresetName.trim();
    if (!name) return;
    const id = `preset-${Date.now().toString(36)}`;
    setSelectedPresetId(id);
    update({ presets: [...(draft.presets ?? []), presetFromCurrent(id, name)] });
    setNewPresetName("");
    setIsCreatingPreset(false);
  }

  function updatePreset() {
    if (!selectedPresetId) return;
    const current = draft.presets?.find((item) => item.id === selectedPresetId);
    if (!current) return;
    update({ presets: (draft.presets ?? []).map((item) => item.id === selectedPresetId ? presetFromCurrent(item.id, item.name) : item) });
  }

  function deletePreset() {
    if (!selectedPresetId) return;
    const current = draft.presets?.find((item) => item.id === selectedPresetId);
    if (!current || !window.confirm(`确定删除参数预设“${current.name}”？`)) return;
    update({ presets: (draft.presets ?? []).filter((item) => item.id !== selectedPresetId) });
    setSelectedPresetId("");
  }

  if (!providers.length) {
    return (
      <section className="panel image-config-panel">
        <div className="panel-title">
          <Image size={18} />
          <span>生图配置</span>
          <strong>未加载</strong>
        </div>
        <div className="empty-state">未读取到后端 provider 配置。确认后端已启动后刷新。</div>
        <button className="primary-button" onClick={onRefresh}>
          <RefreshCcw size={16} />
          刷新配置
        </button>
      </section>
    );
  }

  return (
    <section className="panel image-config-panel">
      <div className="panel-title">
        <Image size={18} />
        <span>生图配置</span>
        <strong>{backendHasApiKey ? "Key 已配置" : "缺少 Key"}</strong>
      </div>
      <div className="image-provider-summary">
        <strong>{activeProvider?.name ?? draft.provider}</strong>
        <span>{activeProvider?.description ?? "Provider 配置来自设置页；此处仅选择本次生图"}</span>
      </div>
      <div className="image-config-grid provider-config-grid">
        <label>参数预设<select value={selectedPresetId} onChange={(event) => applyPreset(event.target.value)}><option value="">未选择预设</option>{(draft.presets ?? []).map((preset) => <option value={preset.id} key={preset.id}>{preset.name}</option>)}</select></label>
        <div className="actions-row"><button type="button" onClick={beginCreatePreset}><Plus size={15} />另存新预设</button><button type="button" onClick={updatePreset} disabled={!selectedPresetId}><Save size={15} />更新预设</button><button type="button" onClick={deletePreset} disabled={!selectedPresetId}><Trash2 size={15} />删除预设</button></div>
        {isCreatingPreset && <div className="preset-create-row"><input autoFocus value={newPresetName} onChange={(event) => setNewPresetName(event.target.value)} onKeyDown={(event) => { if (event.key === "Enter") createPreset(); if (event.key === "Escape") setIsCreatingPreset(false); }} placeholder="输入预设名称" aria-label="新预设名称" /><button type="button" className="primary-button" onClick={createPreset} disabled={!newPresetName.trim()}><CheckCircle2 size={15} />确认</button><button type="button" onClick={() => setIsCreatingPreset(false)}>取消</button></div>}
      </div>
      <div className="image-config-grid provider-config-grid">
        <label>
          本次使用站点
          <select value={draft.provider} onChange={(event) => update({ provider: event.target.value })}>
            {providers.map((provider) => (
              <option value={provider.id} key={provider.id}>
                {provider.name}
              </option>
            ))}
          </select>
        </label>
        <label>
          模型
          <select value={draft.model} onChange={(event) => update({ model: event.target.value })}>
            {availableModels.map((model) => (
              <option value={model.id} key={model.id}>
                {model.label}
              </option>
            ))}
          </select>
        </label>
        {canChooseRuntimeBaseUrl && (
          <label>
            线路
            <select value={draft.runtimeBaseUrl || draft.baseUrl || activeProvider?.baseUrls[0]?.url || ""} onChange={(event) => update({ runtimeBaseUrl: event.target.value })}>
              {activeProvider?.baseUrls.map((item) => (
                <option value={item.url} key={item.url}>
                  {item.label} / {item.url}
                </option>
              ))}
            </select>
          </label>
        )}
        <label>
          画幅
          <select value={draft.aspectRatio} onChange={(event) => update({ aspectRatio: event.target.value })}>
            {(activeModel?.aspectRatios ?? [draft.aspectRatio]).map((ratio) => (
              <option value={ratio} key={ratio}>
                {ratio}
              </option>
            ))}
          </select>
        </label>
        {(activeModel?.imageSizes.length ?? 0) > 0 && (
          <label>
            分辨率档位
            <select value={draft.imageSize} onChange={(event) => update({ imageSize: event.target.value })}>
              {activeModel?.imageSizes.map((size) => (
                <option value={size} key={size}>
                  {size}
                </option>
              ))}
            </select>
          </label>
        )}
        {(activeModel?.qualities?.length ?? 0) > 0 && (
          <label>
            质量
            <select value={draft.quality} onChange={(event) => update({ quality: event.target.value })}>
              {activeModel?.qualities?.map((quality) => <option value={quality} key={quality}>{quality}</option>)}
            </select>
          </label>
        )}
        <label>
          请求超时
          <input type="number" min={30} max={900} value={draft.requestTimeout} onChange={(event) => update({ requestTimeout: Number(event.target.value) })} />
        </label>
        <label>
          下载超时
          <input type="number" min={30} max={900} value={draft.downloadTimeout} onChange={(event) => update({ downloadTimeout: Number(event.target.value) })} />
        </label>
      </div>
      <div className="provider-model-note">
        <span>协议：{activeModel?.protocol ?? "未知"}</span>
        <span>输出：{draft.size || activeModel?.defaultSize || "随模型默认"}</span>
        <span>{activeModel?.supportsReferenceImages ? "支持参考图" : "不支持参考图"}</span>
        <span>{activeModel?.supportsMultipleImages ? "可返回多图" : "单图模式"}</span>
      </div>
      <div className="actions-row">
        <button onClick={onRefresh}>
          <RefreshCcw size={16} />
          重新读取
        </button>
      </div>
    </section>
  );
}

export function PipelineConfigView({
  llmConfig,
  backendHealth,
  backendPromptLibrary,
  backendLlmLogs,
  backendLlmLogDetail,
  backendLlmHasApiKey,
  agentConfig,
  llmProviders,
  generalConfig,
  imageConfig,
  imageProviders,
  videoConfig,
  videoProviders,
  backendImageHasApiKey,
  projectRoots,
  activeProjectRoot,
  onRefreshBackendStatus,
  onClearBackendLogs,
  onInspectBackendLlmLog,
  onCloseBackendLlmLog,
  onGeneralConfigChange,
  onLlmConfigChange,
  onAgentConfigChange,
  onCreateAgentProvider,
  onDeleteAgentProvider,
  onCreateLlmProvider,
  onDeleteLlmProvider,
  onImageConfigChange,
  onVideoConfigChange,
  onCreateVideoProvider,
  onDeleteVideoProvider,
  onPickProjectRoot,
  onOpenManualProjectRoot,
  onSelectProjectRoot,
  onRemoveProjectRoot,
  onRefreshProjectRoot,
  onCreatePromptVersion,
  onUpdatePromptVersion,
  onDeletePromptVersion,
  onActivatePromptVersion,
}: {
  llmConfig: LlmExecutorConfig;
  backendHealth: BackendHealth | null;
  backendPromptLibrary: BackendPromptLibrary;
  backendLlmLogs: BackendLlmLog[];
  backendLlmLogDetail: BackendLlmLog | null;
  backendLlmHasApiKey: boolean;
  agentConfig: AgentProviderConfig;
  llmProviders: LlmProviderCatalog[];
  generalConfig: BackendSettings["general"];
  imageConfig: ImageGenerationConfig;
  imageProviders: ImageProviderCatalog[];
  videoConfig: VideoGenerationConfig;
  videoProviders: VideoProviderCatalog[];
  backendImageHasApiKey: boolean;
  projectRoots: BackendRoot[];
  activeProjectRoot: BackendRoot | null;
  onRefreshBackendStatus: () => void;
  onClearBackendLogs: () => void;
  onInspectBackendLlmLog: (logId: string) => void;
  onCloseBackendLlmLog: () => void;
  onGeneralConfigChange: (config: BackendSettings["general"]) => void;
  onLlmConfigChange: (config: LlmExecutorConfig) => Promise<void>;
  onAgentConfigChange: (config: AgentProviderConfig) => Promise<void>;
  onCreateAgentProvider: () => Promise<void>;
  onDeleteAgentProvider: (providerId: string) => Promise<void>;
  onCreateLlmProvider: () => Promise<void>;
  onDeleteLlmProvider: (providerId: string) => Promise<void>;
  onImageConfigChange: (config: ImageGenerationConfig) => void;
  onVideoConfigChange: (config: VideoGenerationConfig & { apiKey?: string }) => Promise<void>;
  onCreateVideoProvider: () => Promise<void>;
  onDeleteVideoProvider: (providerId: string) => Promise<void>;
  onPickProjectRoot: () => void;
  onOpenManualProjectRoot: () => void;
  onSelectProjectRoot: (root: BackendRoot) => void;
  onRemoveProjectRoot: (root: BackendRoot) => void;
  onRefreshProjectRoot: () => void;
  onCreatePromptVersion: (input: { promptId: string; sourceVersionId?: string; name?: string; description?: string; content?: string }) => void;
  onUpdatePromptVersion: (versionId: string, input: { name?: string; description?: string; content?: string }) => void;
  onDeletePromptVersion: (versionId: string) => void;
  onActivatePromptVersion: (promptId: string, versionId: string) => void;
}) {
  const [activeConfigTab, setActiveConfigTab] = useState<"workspace" | "llm" | "agent" | "image" | "video" | "prompts">("workspace");
  function selectConfigTab(tab: "workspace" | "llm" | "agent" | "image" | "video" | "prompts") {
    if (tab === "llm") onCloseBackendLlmLog();
    setActiveConfigTab(tab);
  }

  return (
    <section className="page-stack">
      <div className="page-header work-header">
        <div>
          <h2>模型与流程设置</h2>
        </div>
        <div className="header-actions header-actions-placeholder" aria-hidden="true">
          <button tabIndex={-1} />
        </div>
      </div>

      <div className="config-tab-bar" role="tablist" aria-label="流程配置分类">
        <button className={activeConfigTab === "workspace" ? "active" : ""} onClick={() => selectConfigTab("workspace")} role="tab">
          <ClipboardList size={17} />
          工作区
        </button>
        <button className={activeConfigTab === "llm" ? "active" : ""} onClick={() => selectConfigTab("llm")} role="tab">
          <Sparkles size={17} />
          文本 API
        </button>
        <button className={activeConfigTab === "agent" ? "active" : ""} onClick={() => selectConfigTab("agent")} role="tab">
          <Terminal size={17} />
          Agent API
        </button>
        <button className={activeConfigTab === "image" ? "active" : ""} onClick={() => selectConfigTab("image")} role="tab">
          <Image size={17} />
          生图 API
        </button>
        <button className={activeConfigTab === "video" ? "active" : ""} onClick={() => selectConfigTab("video")} role="tab">
          <Film size={17} />
          视频 API
        </button>
        <button className={activeConfigTab === "prompts" ? "active" : ""} onClick={() => selectConfigTab("prompts")} role="tab">
          <Edit3 size={17} />
          提示词模板
        </button>
      </div>

      {activeConfigTab === "workspace" && (
        <section className="settings-layout workspace-settings-layout" role="tabpanel">
          <BasicConfigForm config={generalConfig} onChange={onGeneralConfigChange} />
          <StorageConfigPanel
            roots={projectRoots}
            activeRoot={activeProjectRoot}
            onPickRoot={onPickProjectRoot}
            onOpenManualRoot={onOpenManualProjectRoot}
            onSelectRoot={onSelectProjectRoot}
            onRemoveRoot={onRemoveProjectRoot}
            onRefresh={onRefreshProjectRoot}
          />
        </section>
      )}

      {activeConfigTab === "llm" && (
        <section className="settings-layout" role="tabpanel">
          <LlmConfigForm
            config={llmConfig}
            providers={llmProviders}
            backendHasApiKey={backendLlmHasApiKey}
            onChange={onLlmConfigChange}
            onCreateProvider={onCreateLlmProvider}
            onDeleteProvider={onDeleteLlmProvider}
          />
          <RunHealthPanel config={llmConfig} backendHealth={backendHealth} onRefresh={onRefreshBackendStatus} />
          <LlmLogPanel
            logs={backendLlmLogs}
            logDetail={backendLlmLogDetail}
            onRefresh={onRefreshBackendStatus}
            onClearLogs={onClearBackendLogs}
            onInspectLog={onInspectBackendLlmLog}
            onCloseLogDetail={onCloseBackendLlmLog}
          />
        </section>
      )}

      {activeConfigTab === "agent" && (
        <section className="settings-layout" role="tabpanel">
          <AgentProviderConfigForm config={agentConfig} onChange={onAgentConfigChange} onCreateProvider={onCreateAgentProvider} onDeleteProvider={onDeleteAgentProvider} />
        </section>
      )}

      {activeConfigTab === "image" && (
        <section className="settings-layout image-settings-layout" role="tabpanel">
          <ImageProviderCredentialForm
            config={imageConfig}
            providers={imageProviders}
            backendHasApiKey={backendImageHasApiKey}
            onChange={onImageConfigChange}
            onRefresh={onRefreshBackendStatus}
          />
        </section>
      )}

      {activeConfigTab === "video" && (
        <section className="settings-layout image-settings-layout" role="tabpanel">
          <VideoProviderCredentialForm config={videoConfig} providers={videoProviders} onChange={onVideoConfigChange} onCreateProvider={onCreateVideoProvider} onDeleteProvider={onDeleteVideoProvider} />
        </section>
      )}

      {activeConfigTab === "prompts" && (
        <BackendPromptTemplatePanel
          library={backendPromptLibrary}
          onCreateVersion={onCreatePromptVersion}
          onUpdateVersion={onUpdatePromptVersion}
          onDeleteVersion={onDeletePromptVersion}
          onActivateVersion={onActivatePromptVersion}
        />
      )}

    </section>
  );
}

function StorageConfigPanel({
  roots,
  activeRoot,
  onPickRoot,
  onOpenManualRoot,
  onSelectRoot,
  onRemoveRoot,
  onRefresh,
}: {
  roots: BackendRoot[];
  activeRoot: BackendRoot | null;
  onPickRoot: () => void;
  onOpenManualRoot: () => void;
  onSelectRoot: (root: BackendRoot) => void;
  onRemoveRoot: (root: BackendRoot) => void;
  onRefresh: () => void;
}) {
  return (
    <section className="storage-settings-panel" role="tabpanel">
      <header>
        <div><HardDrive size={19} /><span><strong>项目存储目录</strong><small>项目、剧本、正式产物和生成资产均写入当前目录。</small></span></div>
        <div>
          <button onClick={onRefresh} title="刷新项目目录"><RefreshCcw size={16} />刷新</button>
          <button onClick={onOpenManualRoot}>手动输入</button>
          <button className="primary-button" onClick={onPickRoot}><FolderOpen size={16} />选择目录</button>
        </div>
      </header>
      <div className="storage-current-root">
        <span>当前项目目录</span>
        <strong>{activeRoot?.rootName ?? "尚未配置"}</strong>
        <p>{activeRoot?.rootPath ?? "选择一个本地目录后，项目中心会读取并管理其中的项目。"}</p>
      </div>
      <div className="storage-root-list">
        {roots.map((root) => (
          <article className={root.isActive ? "active" : ""} key={root.rootPath}>
            <button className="storage-root-main" onClick={() => onSelectRoot(root)} disabled={root.isActive}>
              <FolderOpen size={18} />
              <span><strong>{root.rootName}</strong><small>{root.rootPath}</small></span>
              <em>{root.isActive ? "当前使用" : "切换到此目录"}</em>
            </button>
            <button className="danger-quiet-button" onClick={() => onRemoveRoot(root)} title={`移除 ${root.rootName}`}><Trash2 size={15} /></button>
          </article>
        ))}
        {!roots.length && <div className="empty-state">还没有已授权的项目目录。</div>}
      </div>
      <p className="storage-settings-note">移除授权不会删除目录中的项目文件。切换目录后，项目中心会显示该目录下的项目。</p>
    </section>
  );
}

function BackendPromptTemplatePanel({
  library,
  onCreateVersion,
  onUpdateVersion,
  onDeleteVersion,
  onActivateVersion,
}: {
  library: BackendPromptLibrary;
  onCreateVersion: (input: { promptId: string; sourceVersionId?: string; name?: string; description?: string; content?: string }) => void;
  onUpdateVersion: (versionId: string, input: { name?: string; description?: string; content?: string }) => void;
  onDeleteVersion: (versionId: string) => void;
  onActivateVersion: (promptId: string, versionId: string) => void;
}) {
  const categories = useMemo(() => buildPromptTemplateCategories(library.groups), [library.groups]);
  const [activeCategoryId, setActiveCategoryId] = useState("story");
  const activeCategory = categories.find((category) => category.id === activeCategoryId) ?? categories[0];
  const visibleGroups = activeCategory?.groups ?? [];
  const [selectedPromptId, setSelectedPromptId] = useState("");
  const selectedGroup = visibleGroups.find((group) => group.prompt.id === selectedPromptId) ?? visibleGroups[0] ?? library.groups[0];
  const versions = selectedGroup ? [selectedGroup.official, ...selectedGroup.userVersions] : [];
  const [selectedVersionId, setSelectedVersionId] = useState("");
  const selectedVersion = versions.find((version) => version.id === selectedVersionId)
    ?? versions.find((version) => version.id === selectedGroup?.activeVersionId)
    ?? versions[0];
  const [draft, setDraft] = useState<BackendPromptVersion | null>(selectedVersion ? { ...selectedVersion } : null);

  useEffect(() => {
    if (!categories.some((category) => category.id === activeCategoryId)) {
      setActiveCategoryId(categories[0]?.id ?? "story");
    }
  }, [categories, activeCategoryId]);

  useEffect(() => {
    if (!visibleGroups.length) {
      setSelectedPromptId("");
      return;
    }
    if (!visibleGroups.some((group) => group.prompt.id === selectedPromptId)) {
      setSelectedPromptId(visibleGroups[0].prompt.id);
    }
  }, [visibleGroups, selectedPromptId]);

  useEffect(() => {
    if (!selectedGroup) {
      setSelectedVersionId("");
      return;
    }
    if (!versions.some((version) => version.id === selectedVersionId)) {
      setSelectedVersionId(selectedGroup.activeVersionId || selectedGroup.official.id);
    }
  }, [selectedGroup?.prompt.id, selectedGroup?.activeVersionId, versions.length, selectedVersionId]);

  useEffect(() => {
    setDraft(selectedVersion ? { ...selectedVersion } : null);
  }, [selectedVersion?.id]);

  function createUserVersion() {
    if (!selectedGroup || !selectedVersion) return;
    onCreateVersion({
      promptId: selectedGroup.prompt.id,
      sourceVersionId: selectedVersion.id,
      name: `${selectedVersion.name.replace(/^官方 - /, "")} 用户版`,
      description: selectedVersion.description,
      content: selectedVersion.content,
    });
  }

  function saveDraft() {
    if (!draft || draft.readonly) return;
    onUpdateVersion(draft.id, {
      name: draft.name,
      description: draft.description,
      content: draft.content,
    });
  }

  function deleteDraft() {
    if (!draft || draft.readonly) return;
    if (!window.confirm(`删除提示词版本“${draft.name}”？`)) return;
    onDeleteVersion(draft.id);
  }

  const activeVersion = versions.find((version) => version.id === selectedGroup?.activeVersionId);

  return (
    <article className="panel prompt-template-panel">
      <div className="prompt-template-layout">
        <nav className="prompt-template-tabs" aria-label="模板分类">
          {categories.map((category) => (
            <button key={category.id} className={category.id === activeCategoryId ? "active" : ""} onClick={() => setActiveCategoryId(category.id)}>
              <strong>{category.title}</strong>
            </button>
          ))}
        </nav>

        <nav className="prompt-template-tabs prompt-template-tabs-secondary" aria-label={`${activeCategory?.title ?? "模板"}模板`}>
          {visibleGroups.map((group) => {
            return (
              <button
                key={group.prompt.id}
                className={group.prompt.id === selectedGroup?.prompt.id ? "active" : ""}
                onClick={() => setSelectedPromptId(group.prompt.id)}
              >
                <strong>{getBackendPromptTitle(group.prompt.stage)}</strong>
              </button>
            );
          })}
          {!visibleGroups.length && <div className="empty-state">当前分类暂无模板。</div>}
        </nav>

        <section className="prompt-template-workbench">
          {selectedGroup && draft ? (
            <>
              <aside className="prompt-version-nav">
                <div className="compact-section-title">
                  <strong>版本</strong>
                  <span>{versions.length} 个</span>
                </div>
                {versions.map((version) => (
                  <button
                    key={version.id}
                    className={version.id === selectedVersion?.id ? "active" : ""}
                    onClick={() => setSelectedVersionId(version.id)}
                  >
                    <Layers3 size={15} />
                    <span>
                      <strong>{formatPromptVersionLabel(version)}</strong>
                    </span>
                  </button>
                ))}
              </aside>

              <section className="prompt-template-editor">
                <div className="prompt-editor-top">
                  <div className="prompt-editor-active">
                    <span className="prompt-version-badge active-version">
                      当前启用 <strong>{activeVersion?.name ?? "官方版本"}</strong>
                    </span>
                    <label className="prompt-inline-field prompt-inline-name">
                      <span>版本名称</span>
                      <input value={draft.name} readOnly={draft.readonly} onChange={(event) => setDraft({ ...draft, name: event.target.value })} />
                    </label>
                    <label className="prompt-variable-inline">
                      <span>变量</span>
                      <div className="prompt-variable-row">
                        {(draft.variables.length ? draft.variables : selectedGroup.prompt.variables).map((variable) => (
                          <code key={variable}>{`{{${variable}}}`}</code>
                        ))}
                        {!draft.variables.length && !selectedGroup.prompt.variables.length && <small>无变量</small>}
                      </div>
                    </label>
                  </div>
                </div>

                <div className="prompt-version-toolbar">
                  <button onClick={() => onActivateVersion(selectedGroup.prompt.id, draft.id)} disabled={draft.id === selectedGroup.activeVersionId}>
                    <CheckCircle2 size={16} />
                    设为当前
                  </button>
                  <button className="primary-button" onClick={saveDraft} disabled={draft.readonly}>
                    <Save size={16} />
                    保存版本
                  </button>
                  <button className="danger-right" onClick={deleteDraft} disabled={draft.readonly}>
                    <Trash2 size={16} />
                    删除版本
                  </button>
                </div>

                <label className="prompt-content-editor">
                  Prompt 内容
                  <textarea
                    value={draft.content}
                    readOnly={draft.readonly}
                    onChange={(event) => setDraft({ ...draft, content: event.target.value })}
                    spellCheck={false}
                  />
                </label>
              </section>
            </>
          ) : (
            <div className="empty-state">后端还没有可配置的提示词模板。</div>
          )}
        </section>
      </div>
    </article>
  );
}

function LlmLogPanel({
  logs,
  logDetail,
  onRefresh,
  onClearLogs,
  onInspectLog,
  onCloseLogDetail,
}: {
  logs: BackendLlmLog[];
  logDetail: BackendLlmLog | null;
  onRefresh: () => void;
  onClearLogs: () => void;
  onInspectLog: (logId: string) => void;
  onCloseLogDetail: () => void;
}) {
  return (
    <section className="panel llm-log-panel">
      <div className="panel-title">
        <Terminal size={18} />
        <span>LLM 调用日志</span>
        <strong>{logs.length} 条</strong>
        <button onClick={onRefresh}>
          <RefreshCcw size={15} />
          刷新
        </button>
        <button onClick={onClearLogs}>
          <Trash2 size={15} />
          清空
        </button>
      </div>
      <div className="llm-log-list">
        {logs.map((log) => (
          <article key={log.id} className={`llm-log-item ${log.level}`}>
            <div>
              <strong>{log.label ?? log.stageId ?? "LLM"}</strong>
              <span>{log.statusCode ? `HTTP ${log.statusCode}` : log.level}</span>
              {log.durationMs !== undefined && <span>{log.durationMs}ms</span>}
            </div>
            <p>{log.message}</p>
            <small>{log.provider || "provider"} / {log.protocol || "openai-chat-completions"} / {log.model} / {log.baseUrl}</small>
            {log.request && <small>输入：system {log.request.systemChars ?? 0} 字，user {log.request.userChars ?? 0} 字</small>}
            {log.responseChars !== undefined && <small>输出：{log.responseChars} 字</small>}
            <button onClick={() => onInspectLog(log.id)}>
              <Eye size={15} />
              详情
            </button>
          </article>
        ))}
        {!logs.length && <div className="empty-state">暂无后端 LLM 调用。</div>}
      </div>
      {logDetail && <BackendLlmLogDialog log={logDetail} onClose={onCloseLogDetail} />}
    </section>
  );
}

function BackendLlmLogDialog({ log, onClose }: { log: BackendLlmLog; onClose: () => void }) {
  const responseText = log.responseText || log.responsePreview || "";
  return (
    <div className="modal-overlay" role="dialog" aria-modal="true" aria-label="LLM 调用详情">
      <article className="modal-panel llm-log-modal">
        <div className="drawer-header">
          <div className="panel-title">
            <Terminal size={18} />
            <span>{log.label ?? log.stageId ?? "LLM 调用详情"}</span>
            <strong>{log.durationMs ?? 0}ms</strong>
          </div>
          <button onClick={onClose} title="关闭">
            <X size={18} />
          </button>
        </div>
        <div className="llm-log-meta">
          <span>{log.provider}</span>
          <span>{log.protocol}</span>
          <span>{log.model}</span>
          <span>{log.promptId}</span>
          <span>{log.statusCode ? `HTTP ${log.statusCode}` : log.level}</span>
          <span>{log.time}</span>
        </div>
        <div className="llm-log-detail-grid">
          <label>
            输入 messages
            <textarea
              value={(log.messages ?? []).map((message) => `### ${message.role}\n${message.content}`).join("\n\n") || "无完整输入。"}
              readOnly
              spellCheck={false}
            />
          </label>
          <label>
            输出 response
            <textarea value={responseText || "无完整输出。"} readOnly spellCheck={false} />
          </label>
        </div>
      </article>
    </div>
  );
}

function buildPromptTemplateCategories(groups: BackendPromptTemplateGroup[]) {
  const categoryDefs = [
    { id: "story", title: "分镜工作流", match: (stage: string) => stage.startsWith("story_workflow_") },
    { id: "asset", title: "资产提取", match: (stage: string) => stage.startsWith("asset_extract_") },
    { id: "script", title: "剧本校检", match: (stage: string) => stage === "script_check" },
    { id: "other", title: "其他规则", match: (_stage: string) => true },
  ];
  const used = new Set<string>();
  return categoryDefs.map((category) => {
    const matched = groups.filter((group) => !used.has(group.prompt.id) && category.match(group.prompt.stage));
    matched.forEach((group) => used.add(group.prompt.id));
    return { id: category.id, title: category.title, groups: matched };
  }).filter((category) => category.groups.length > 0 || category.id !== "other");
}

function formatPromptVersionLabel(version: BackendPromptVersion) {
  const sourceLabel = version.source === "official" ? "官方" : "用户";
  const name = version.source === "official" ? version.name.replace(/^官方\s*[-－]\s*/, "") : version.name;
  return `${sourceLabel} - ${name}`;
}

function ImageProviderCredentialForm({
  config,
  providers,
  backendHasApiKey,
  onChange,
  onRefresh,
}: {
  config: ImageGenerationConfig;
  providers: ImageProviderCatalog[];
  backendHasApiKey: boolean;
  onChange: (config: ImageGenerationConfig) => void;
  onRefresh: () => void | Promise<void>;
}) {
  const [draft, setDraft] = useState(config);
  const [message, setMessage] = useState("");
  const [isKeyVisible, setIsKeyVisible] = useState(false);
  const [isLoadingKey, setIsLoadingKey] = useState(false);
  const [isManaging, setIsManaging] = useState(false);
  const [isLoadingModels, setIsLoadingModels] = useState(false);
  const [isTesting, setIsTesting] = useState(false);
  const [remoteModels, setRemoteModels] = useState<string[]>([]);
  const [remoteModelCategories, setRemoteModelCategories] = useState<Record<string, "image" | "video" | "llm" | "other">>({});
  const [selectedModelIds, setSelectedModelIds] = useState<string[]>([]);
  const [modelCategory, setModelCategory] = useState<"all" | "image" | "video" | "llm" | "other">("all");
  const [modelSearch, setModelSearch] = useState("");
  const [deleteArmedProvider, setDeleteArmedProvider] = useState("");

  useEffect(() => {
    const selectedProfile = config.profiles?.[config.provider];
    setDraft({ ...config, apiKey: selectedProfile?.apiKey || (backendHasApiKey ? "******" : "") });
    setSelectedModelIds(selectedProfile?.models?.length ? selectedProfile.models : (providers.find((provider) => provider.id === config.provider)?.models.map((model) => model.id) ?? []));
    setIsKeyVisible(false);
  }, [config, backendHasApiKey]);

  const activeProvider = providers.find((provider) => provider.id === draft.provider) ?? providers[0];
  const configuredProviderIds = providers.filter((provider) => Boolean(config.profiles?.[provider.id]?.hasApiKey || config.profiles?.[provider.id]?.apiKey)).map((provider) => provider.id);
  const activeProfile = config.profiles?.[draft.provider];
  const activeProtocol = activeProfile?.protocol || activeProvider?.models.find((model) => model.id === draft.model)?.protocol || "openai-images";
  const allModelIds = Array.from(new Set([...((activeProvider?.models ?? []).map((model) => model.id)), ...remoteModels]));
  const classifyModel = (modelId: string) => {
    if (remoteModelCategories[modelId]) return remoteModelCategories[modelId];
    const value = modelId.toLowerCase();
    if (/image|nano.?banana|gemini.*flash.*image|seedream|grok-imagine|flux|sdxl|dall|midjourney/.test(value)) return "image";
    if (/video|seedance|veo|sora|wan-|kling|hailuo|minimax-h3/.test(value)) return "video";
    if (/gpt|claude|deepseek|gemini|qwen|llama|mistral|doubao|ernie/.test(value)) return "llm";
    return "other";
  };
  const visibleModelIds = allModelIds.filter((modelId) => (modelCategory === "all" || classifyModel(modelId) === modelCategory) && modelId.toLowerCase().includes(modelSearch.trim().toLowerCase()));

  function update(next: Partial<ImageGenerationConfig>) {
    setDraft((current) => {
      const merged = normalizeImageConfig({ ...current, ...next, hasApiKey: backendHasApiKey });
      if (next.provider) {
        const provider = providers.find((item) => item.id === next.provider);
        if (!provider) return merged;
        return normalizeImageConfig({
          ...merged,
          provider: provider.id,
          apiKey: current.profiles?.[provider.id]?.apiKey || "",
          hasApiKey: Boolean(current.profiles?.[provider.id]?.apiKey),
          baseUrl: provider.baseUrls[0]?.url ?? merged.baseUrl,
          runtimeBaseUrl: "",
          model: provider.defaultModel,
        });
      }
      return merged;
    });
    setMessage("");
  }

  function updateProfile(next: Partial<NonNullable<ImageGenerationConfig["profiles"]>[string]>) {
    setDraft((current) => ({
      ...current,
      profiles: {
        ...(current.profiles || {}),
        [current.provider]: {
          name: activeProvider?.name || current.provider,
          baseUrl: current.baseUrl || "",
          runtimeBaseUrl: current.runtimeBaseUrl || "",
          apiKey: current.apiKey || "",
          hasApiKey: current.hasApiKey,
          protocol: activeProtocol,
          model: current.model,
          models: [],
          ...(current.profiles?.[current.provider] || {}),
          ...next,
        },
      },
    }));
    setMessage("");
  }

  function saveConfig() {
    const apiKey = draft.apiKey === "******" ? "" : draft.apiKey;
    const nextModel = selectedModelIds.includes(draft.model)
      ? draft.model
      : selectedModelIds[0] || draft.model;
    const profiles = {
      ...(draft.profiles || {}),
      [draft.provider]: {
        ...(draft.profiles?.[draft.provider] || { name: activeProvider?.name || draft.provider, baseUrl: draft.baseUrl || "", runtimeBaseUrl: "", apiKey: "", hasApiKey: false }),
        name: draft.profiles?.[draft.provider]?.name || activeProvider?.name || draft.provider,
        baseUrl: draft.baseUrl || "",
        apiKey: apiKey || draft.profiles?.[draft.provider]?.apiKey || "",
        hasApiKey: Boolean(apiKey || draft.profiles?.[draft.provider]?.apiKey),
        protocol: activeProtocol,
        model: nextModel,
        models: selectedModelIds,
      },
    };
    onChange(normalizeImageConfig({ ...draft, apiKey, model: nextModel, profiles, hasApiKey: backendHasApiKey || Boolean(apiKey?.trim()) }));
    setMessage("配置已保存");
    if (apiKey?.trim()) setIsKeyVisible(false);
  }

  async function toggleKeyVisible() {
    if (isKeyVisible) {
      setDraft((current) => ({ ...current, apiKey: backendHasApiKey ? "******" : "" }));
      setIsKeyVisible(false);
      return;
    }
    if (!backendHasApiKey) {
      setIsKeyVisible(true);
      return;
    }
    setIsLoadingKey(true);
    setMessage("");
    try {
      const result = await getBackendImageApiKey(draft.provider);
      setDraft((current) => ({ ...current, apiKey: result.apiKey }));
      setIsKeyVisible(true);
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "读取 Key 失败");
    } finally {
      setIsLoadingKey(false);
    }
  }

  async function createProvider() {
    setIsManaging(true);
    try {
      const result = await createBackendImageProvider({ name: "自定义生图站点", protocol: "openai-images" });
      const stored = normalizeImageConfig({ ...result.settings.image, apiKey: "" });
      setDraft(stored);
      setSelectedModelIds([]);
      await onRefresh();
      setMessage("已新增并切换到新 Provider，请填写配置。");
    } catch (error) {
      setMessage(error instanceof Error ? `新增失败：${error.message}` : "新增 Provider 失败");
    } finally {
      setIsManaging(false);
    }
  }
  async function deleteProvider() { if (!activeProvider || activeProvider.id === "geeknow") return; if (deleteArmedProvider !== activeProvider.id) { setDeleteArmedProvider(activeProvider.id); setMessage(`再次点击删除按钮，确认删除“${activeProvider.name}”。`); return; } setIsManaging(true); try { await deleteBackendImageProvider(activeProvider.id); setDeleteArmedProvider(""); await onRefresh(); setMessage("Provider 已删除。"); } catch (error) { setMessage(error instanceof Error ? `删除失败：${error.message}` : "删除 Provider 失败"); } finally { setIsManaging(false); } }
  async function resolveApiKey() { if (draft.apiKey && draft.apiKey !== "******") return draft.apiKey; return (await getBackendImageApiKey(draft.provider)).apiKey; }
  async function loadImageModels() { setIsLoadingModels(true); setMessage("正在拉取 Provider 模型……"); try { const result = await listBackendImageModels({ protocol: activeProtocol, baseUrl: draft.baseUrl, apiKey: await resolveApiKey() }); setRemoteModels(result.models); setRemoteModelCategories(result.categories || {}); setMessage(result.models.length ? `已拉取 ${result.models.length} 个模型，已根据 Provider 元数据分类，请选择后保存。` : "Provider 未返回模型列表，可手动填写模型。"); } catch (error) { setRemoteModels([]); setRemoteModelCategories({}); setMessage(error instanceof Error ? `拉取模型失败：${error.message}` : "拉取模型失败"); } finally { setIsLoadingModels(false); } }
  async function testProvider() { setIsTesting(true); setMessage("正在验证 Provider 协议……"); try { const result = await testBackendImageSettings({ protocol: activeProtocol, baseUrl: draft.baseUrl, apiKey: await resolveApiKey() }); setMessage(`协议验证成功：${activeProtocol}，发现 ${result.modelCount} 个模型。`); } catch (error) { setMessage(error instanceof Error ? `协议验证失败：${error.message}` : "协议验证失败"); } finally { setIsTesting(false); } }

  if (!providers.length) {
    return (
      <article className="panel config-editor-panel">
        <div className="panel-title">
          <Image size={18} />
          <span>生图 API 配置</span>
          <strong>未加载</strong>
        </div>
        <div className="empty-state">未读取到后端商家配置。</div>
      </article>
    );
  }

  return (
    <article className="panel config-editor-panel">
      <div className="panel-title">
        <Image size={18} />
        <span>生图 API 配置</span>
        <strong>{backendHasApiKey || draft.apiKey?.trim() ? "Key 已填" : "未填 Key"}</strong>
      </div>
      <div className="llm-config-form">
        <p className="config-description">设置页维护站点凭据和可用模型；右上角只选择本次生图使用的站点、模型和参数。{configuredProviderIds.length ? ` 当前已配置 ${configuredProviderIds.length} 个站点。` : ""}</p>
        <label>
          配置名称
          <input
            value={draft.profiles?.[draft.provider]?.name ?? activeProvider?.name ?? ""}
            onChange={(event) => updateProfile({ name: event.target.value })}
            placeholder="例如：公司生图线路"
          />
        </label>
        <label>
          Provider 站点
          <div className="provider-select-row">
          <select value={draft.provider} onChange={(event) => { const nextProvider = providers.find((item) => item.id === event.target.value); update({ provider: event.target.value }); setSelectedModelIds(config.profiles?.[event.target.value]?.models?.length ? (config.profiles[event.target.value].models ?? []) : (nextProvider?.models.map((model) => model.id) ?? [])); }}>
            {providers.map((provider) => (
              <option value={provider.id} key={provider.id}>
                {config.profiles?.[provider.id]?.name || provider.name}
              </option>
            ))}
          </select>
          <button type="button" title="新增 Provider" onClick={() => void createProvider()} disabled={isManaging}><Plus size={16} /></button>
          <button type="button" title={deleteArmedProvider === activeProvider?.id ? "再次点击确认删除" : "删除当前 Provider"} className={deleteArmedProvider === activeProvider?.id ? "delete-armed" : ""} onClick={() => void deleteProvider()} disabled={isManaging || activeProvider?.id === "geeknow"}><Trash2 size={16} /></button>
          </div>
        </label>
        <label>
          默认 Base URL
          <input list="image-base-url-options" value={draft.baseUrl ?? ""} onChange={(event) => update({ baseUrl: event.target.value })} placeholder="https://api.example.com" />
          <datalist id="image-base-url-options">
            {activeProvider?.baseUrls.map((item) => (
              <option value={item.url} key={item.url}>{item.label}</option>
            ))}
          </datalist>
        </label>
        <label>
          协议
          <select value={activeProtocol} disabled={Boolean(activeProvider?.models.length)} onChange={(event) => setDraft((current) => ({ ...current, profiles: { ...current.profiles, [current.provider]: { ...(current.profiles?.[current.provider] || { name: activeProvider?.name || current.provider, baseUrl: current.baseUrl || "", runtimeBaseUrl: "", apiKey: "", hasApiKey: false }), protocol: event.target.value } } }))}>
            <option value="openai-images">OpenAI Images</option>
            <option value="gemini-generate-content">Gemini Image / Nano Banana</option>
          </select>
        </label>
        <label className="key-input-field">
          API Key
          <div>
            <input
              type={isKeyVisible ? "text" : "password"}
              value={draft.apiKey ?? ""}
              onChange={(event) => update({ apiKey: event.target.value })}
              placeholder={backendHasApiKey ? "******（后端已保存）" : "填写商家 API Key"}
            />
            <button type="button" onClick={() => void toggleKeyVisible()} disabled={isLoadingKey}>
              <Eye size={15} />
            </button>
          </div>
          <small>API Key 只保存到本机后端配置，不写入 providerpack。</small>
        </label>
        <label className="wide-field image-model-field">
          模型
          <div className="model-input-row">
            <button type="button" onClick={() => void loadImageModels()} disabled={isLoadingModels || isManaging || isTesting}>{isLoadingModels ? "拉取中" : "拉取模型"}</button>
            <span className="field-status">已选 {selectedModelIds.length} 个模型</span>
          </div>
          <div className="model-filter-row">
            {([['all', '全部'], ['image', '图像'], ['video', '视频'], ['llm', 'LLM'], ['other', '其他']] as const).map(([id, label]) => <button type="button" className={modelCategory === id ? "active" : ""} onClick={() => setModelCategory(id)} key={id}>{label}</button>)}
            <input value={modelSearch} onChange={(event) => setModelSearch(event.target.value)} placeholder="搜索模型" aria-label="搜索模型" />
          </div>
          <div className="model-capability-list" aria-label="选择该站点可用的生图模型">
            {visibleModelIds.map((modelId) => (
              <label className="checkbox-line" key={modelId}>
                <input type="checkbox" checked={selectedModelIds.includes(modelId)} onChange={(event) => setSelectedModelIds((current) => event.target.checked ? Array.from(new Set([...current, modelId])) : current.filter((id) => id !== modelId))} />
                {modelId}
              </label>
            ))}
          </div>
        </label>
        <div className="config-actions image-config-actions">
          <button className="primary-button" onClick={saveConfig} disabled={isManaging || isTesting}>
            <Save size={16} />
            保存配置
          </button>
          <button onClick={() => void testProvider()} disabled={isTesting || isManaging}>{isTesting ? "验证中" : "协议验证"}</button>
        </div>
        {message && <p className="form-message">{message}</p>}
      </div>
    </article>
  );
}

function VideoProviderCredentialForm({
  config,
  providers,
  onChange,
  onCreateProvider,
  onDeleteProvider,
}: {
  config: VideoGenerationConfig;
  providers: VideoProviderCatalog[];
  onChange: (config: VideoGenerationConfig & { apiKey?: string }) => Promise<void>;
  onCreateProvider: () => Promise<void>;
  onDeleteProvider: (providerId: string) => Promise<void>;
}) {
  const [draft, setDraft] = useState({ ...config, apiKey: "" });
  const [message, setMessage] = useState("");
  const [remoteModels, setRemoteModels] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [selectedPresetId, setSelectedPresetId] = useState("");
  const activeProvider = providers.find((item) => item.id === draft.provider) ?? providers[0];
  useEffect(() => setDraft({ ...config, apiKey: config.hasApiKey ? "******" : "" }), [config]);
  function update(next: Partial<typeof draft>) { setDraft((current) => ({ ...current, ...next })); setMessage(""); }
  async function save() { setBusy(true); try { await onChange(draft); setMessage("视频 API 配置已保存"); } catch (error) { setMessage(error instanceof Error ? `保存失败：${error.message}` : "保存失败"); } finally { setBusy(false); } }
  async function loadModels() { setBusy(true); try { const result = await listBackendVideoModels({ baseUrl: draft.baseUrl, apiKey: draft.apiKey }); setRemoteModels(result.models); setMessage(`已读取 ${result.models.length} 个视频模型`); } catch (error) { setMessage(error instanceof Error ? `读取模型失败：${error.message}` : "读取模型失败"); } finally { setBusy(false); } }
  async function test() { setBusy(true); try { await testBackendVideoSettings({ baseUrl: draft.baseUrl, apiKey: draft.apiKey }); setMessage("视频接口验证通过"); } catch (error) { setMessage(error instanceof Error ? `验证失败：${error.message}` : "验证失败"); } finally { setBusy(false); } }
  return <article className="panel config-editor-panel">
    <div className="panel-title"><Film size={18} /><span>视频 API</span><strong>{draft.hasApiKey ? "Key 已配置" : "缺少 Key"}</strong></div>
    <div className="llm-config-form">
      <label>配置名称<input value={draft.profiles?.[draft.provider]?.name ?? activeProvider?.name ?? ""} onChange={(event) => update({ profiles: { ...draft.profiles, [draft.provider]: { ...(draft.profiles?.[draft.provider] ?? { name: "", baseUrl: draft.baseUrl, apiKey: "", hasApiKey: false, protocol: "openai-videos", model: "", models: [], builtin: false }), name: event.target.value } } })} /></label>
      <label>Provider 站点<div className="provider-select-row"><select value={draft.provider} onChange={(event) => { const id = event.target.value; const provider = providers.find((item) => item.id === id); update({ provider: id, baseUrl: provider?.baseUrls[0]?.url ?? "", model: provider?.defaultModel ?? "", apiKey: provider?.hasApiKey ? "******" : "" }); }} >{providers.map((provider) => <option key={provider.id} value={provider.id}>{provider.name}</option>)}</select><button type="button" title="新增 Provider" onClick={() => void onCreateProvider()}><Plus size={16} /></button><button type="button" title="删除当前 Provider" disabled={activeProvider?.builtin} onClick={() => void onDeleteProvider(draft.provider)}><Trash2 size={16} /></button></div></label>
      <label>Base URL<input value={draft.baseUrl} onChange={(event) => update({ baseUrl: event.target.value })} placeholder="https://api.example.com" /></label>
      <label>API Key<input type="text" value={draft.apiKey} onChange={(event) => update({ apiKey: event.target.value })} placeholder="填写视频 API Key" /></label>
      <label>协议<select value={draft.profiles?.[draft.provider]?.protocol ?? "openai-videos"} onChange={(event) => update({ profiles: { ...draft.profiles, [draft.provider]: { ...(draft.profiles?.[draft.provider] ?? {}), protocol: event.target.value } } })}><option value="openai-videos">OpenAI 视频兼容</option><option value="geeknow-videos">Geeknow 视频</option></select></label>
      <label className="wide-field">已选模型<div className="model-input-row"><button type="button" onClick={() => void loadModels()} disabled={busy}>拉取模型</button><span className="field-status">已选 {draft.profiles?.[draft.provider]?.models?.length ?? 0} 个</span></div><div className="model-capability-list">{(remoteModels.length ? remoteModels : activeProvider?.models ?? []).map((model) => <label className="checkbox-line" key={model}><input type="checkbox" checked={draft.profiles?.[draft.provider]?.models?.includes(model) ?? false} onChange={(event) => { const current = draft.profiles?.[draft.provider]?.models ?? []; update({ profiles: { ...draft.profiles, [draft.provider]: { ...(draft.profiles?.[draft.provider] ?? {}), models: event.target.checked ? [...new Set([...current, model])] : current.filter((id) => id !== model) } } }); }} />{model}</label>)}</div></label>
      <div className="config-actions"><button className="primary-button" onClick={() => void save()} disabled={busy}><Save size={16} />保存配置</button><button onClick={() => void test()} disabled={busy}>协议验证</button></div>
      {message && <p className="form-message">{message}</p>}
    </div>
  </article>;
}

function VideoConfigPanel({ config, providers, onChange }: { config: VideoGenerationConfig; providers: VideoProviderCatalog[]; onChange: (config: VideoGenerationConfig & { apiKey?: string }) => Promise<void> }) {
  const [draft, setDraft] = useState(config);
  const [selectedPresetId, setSelectedPresetId] = useState("");
  const [isCreatingPreset, setIsCreatingPreset] = useState(false);
  const [newPresetName, setNewPresetName] = useState("");
  useEffect(() => setDraft(config), [config]);
  const active = providers.find((item) => item.id === draft.provider);
  function update(next: Partial<VideoGenerationConfig>) { const value = { ...draft, ...next }; setDraft(value); void onChange(value); }
  function presetFromCurrent(id: string, name: string) { return { id, name, provider: draft.provider, model: draft.model, baseUrl: draft.baseUrl, aspectRatio: draft.aspectRatio, durationSeconds: draft.durationSeconds, quality: draft.quality }; }
  function applyPreset(id: string) { setSelectedPresetId(id); const preset = draft.presets?.find((item) => item.id === id); if (preset) update({ provider: preset.provider, model: preset.model, baseUrl: preset.baseUrl, aspectRatio: preset.aspectRatio, durationSeconds: preset.durationSeconds, quality: preset.quality }); }
  function createPreset() { const name = newPresetName.trim(); if (!name) return; const id = `video-preset-${Date.now().toString(36)}`; setSelectedPresetId(id); update({ presets: [...(draft.presets ?? []), presetFromCurrent(id, name)] }); setNewPresetName(""); setIsCreatingPreset(false); }
  function updatePreset() { if (!selectedPresetId) return; const current = draft.presets?.find((item) => item.id === selectedPresetId); if (current) update({ presets: (draft.presets ?? []).map((item) => item.id === selectedPresetId ? presetFromCurrent(item.id, item.name) : item) }); }
  function deletePreset() { if (!selectedPresetId) return; const current = draft.presets?.find((item) => item.id === selectedPresetId); if (!current || !window.confirm(`确定删除视频参数预设“${current.name}”？`)) return; update({ presets: (draft.presets ?? []).filter((item) => item.id !== selectedPresetId) }); setSelectedPresetId(""); }
  return <section className="panel image-config-panel"><div className="panel-title"><Film size={18} /><span>视频生成参数</span><strong>{active?.name ?? draft.provider}</strong></div><div className="image-config-grid provider-config-grid"><label>参数预设<select value={selectedPresetId} onChange={(event) => applyPreset(event.target.value)}><option value="">未选择预设</option>{(draft.presets ?? []).map((preset) => <option value={preset.id} key={preset.id}>{preset.name}</option>)}</select></label><div className="actions-row"><button type="button" onClick={() => { setNewPresetName(""); setIsCreatingPreset(true); }}><Plus size={15} />另存新预设</button><button type="button" onClick={updatePreset} disabled={!selectedPresetId}><Save size={15} />更新预设</button><button type="button" onClick={deletePreset} disabled={!selectedPresetId}><Trash2 size={15} />删除预设</button></div>{isCreatingPreset && <div className="preset-create-row"><input autoFocus value={newPresetName} onChange={(event) => setNewPresetName(event.target.value)} onKeyDown={(event) => { if (event.key === "Enter") createPreset(); if (event.key === "Escape") setIsCreatingPreset(false); }} placeholder="输入预设名称" aria-label="新预设名称" /><button type="button" className="primary-button" onClick={createPreset} disabled={!newPresetName.trim()}><CheckCircle2 size={15} />确认</button><button type="button" onClick={() => setIsCreatingPreset(false)}>取消</button></div>}<label>站点<select value={draft.provider} onChange={(event) => update({ provider: event.target.value })}>{providers.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label><label>模型<select value={draft.model} onChange={(event) => update({ model: event.target.value })}>{(active?.models ?? []).map((model) => <option key={model} value={model}>{model}</option>)}</select></label><label>画幅<select value={draft.aspectRatio} onChange={(event) => update({ aspectRatio: event.target.value })}><option>16:9</option><option>9:16</option><option>1:1</option></select></label><label>时长<input type="number" min={1} max={60} value={draft.durationSeconds} onChange={(event) => update({ durationSeconds: Number(event.target.value) })} /></label><label>质量<select value={draft.quality} onChange={(event) => update({ quality: event.target.value })}><option value="standard">标准</option><option value="high">高</option></select></label></div></section>;
}

function BasicConfigForm({
  config,
  onChange,
}: {
  config: BackendSettings["general"];
  onChange: (config: BackendSettings["general"]) => void;
}) {
  const [draft, setDraft] = useState(config);
  const [message, setMessage] = useState("");

  useEffect(() => {
    setDraft(config);
  }, [config.imageConcurrency]);

  function updateImageConcurrency(value: number) {
    setDraft((current) => ({
      ...current,
      imageConcurrency: Math.max(1, Math.min(Number.isFinite(value) ? value : 1, 8)),
    }));
    setMessage("");
  }

  function saveConfig() {
    onChange(draft);
    setMessage("基本配置已保存");
  }

  return (
    <article className="panel config-editor-panel basic-config-panel">
      <div className="panel-title">
        <SlidersHorizontal size={18} />
        <span>基本配置</span>
        <strong>本机运行参数</strong>
      </div>
      <div className="llm-config-form">
        <label>
          生图并发数
          <input
            type="number"
            min={1}
            max={8}
            value={draft.imageConcurrency}
            onChange={(event) => updateImageConcurrency(Number(event.target.value))}
          />
          <small>控制后端同时执行的生图请求数量。超出的请求会等待，不丢任务。</small>
        </label>
        <label>
          正式图选择规则
          <select value={draft.assetImageSelectionRule ?? "first"} onChange={(event) => setDraft((current) => ({ ...current, assetImageSelectionRule: event.target.value as "first" | "latest" }))}>
            <option value="first">每个版本第一张候选自动正式</option>
            <option value="latest">最新生成或导入的候选自动正式</option>
          </select>
          <small>原正式图仍保留在候选集中，只更新正式图指针。</small>
        </label>
        <div className="actions-row">
          <button className="primary-button" onClick={saveConfig}>
            <Save size={16} />
            保存配置
          </button>
        </div>
        {message && <p className="form-message">{message}</p>}
      </div>
    </article>
  );
}

function LlmConfigForm({
  config,
  providers,
  backendHasApiKey,
  onChange,
  onCreateProvider,
  onDeleteProvider,
}: {
  config: LlmExecutorConfig;
  providers: LlmProviderCatalog[];
  backendHasApiKey: boolean;
  onChange: (config: LlmExecutorConfig) => Promise<void>;
  onCreateProvider: () => Promise<void>;
  onDeleteProvider: (providerId: string) => Promise<void>;
}) {
  const [draft, setDraft] = useState(config);
  const [message, setMessage] = useState("");
  const [isKeyVisible, setIsKeyVisible] = useState(false);
  const [isLoadingKey, setIsLoadingKey] = useState(false);
  const [isTesting, setIsTesting] = useState(false);
  const [isLoadingModels, setIsLoadingModels] = useState(false);
  const [remoteModels, setRemoteModels] = useState<string[]>([]);
  const [isManaging, setIsManaging] = useState(false);
  const [deleteArmedProvider, setDeleteArmedProvider] = useState("");
  const activeProvider = providers.find((provider) => provider.id === draft.provider) ?? providers[0];
  const activeHasApiKey = activeProvider?.hasApiKey ?? backendHasApiKey;
  const reasoningControl = draft.protocol === "openai-responses"
    ? { type: "effort" as const, options: ["default", "none", "low", "medium", "high", "xhigh", "max"] as const, description: "按 Responses 接口发送 reasoning.effort；默认表示由模型决定。" }
    : activeProvider?.reasoningControl;
  useEffect(() => {
    setDraft({ ...config, apiKey: backendHasApiKey ? "******" : "" });
    setIsKeyVisible(false);
  }, [config, backendHasApiKey]);

  function update(next: Partial<LlmExecutorConfig>) {
    if (next.provider || next.baseUrl !== undefined || next.apiKey !== undefined) setRemoteModels([]);
    setDraft((current) => {
      const providerId = next.provider ?? current.provider;
      const provider = providers.find((item) => item.id === providerId);
      if (next.provider && provider) {
        return normalizeLlmConfig({
          ...current,
          ...provider.config,
          provider: provider.id,
          apiKey: provider.hasApiKey ? "******" : "",
          hasApiKey: provider.hasApiKey,
        });
      }
      return normalizeLlmConfig({ ...current, hasApiKey: provider?.hasApiKey ?? current.hasApiKey, ...next });
    });
    setMessage("");
    setIsKeyVisible(false);
    if (next.provider) setDeleteArmedProvider("");
  }

  async function saveConfig() {
    const apiKey = draft.apiKey === "******" ? "" : draft.apiKey;
    setIsManaging(true);
    setMessage("正在保存配置……");
    try {
      await onChange(normalizeLlmConfig({ ...draft, apiKey, hasApiKey: activeHasApiKey || Boolean(apiKey?.trim()) }));
      setMessage("配置已保存");
      if (apiKey?.trim()) setIsKeyVisible(false);
    } catch (error) {
      setMessage(error instanceof Error ? `保存失败：${error.message}` : "保存失败");
    } finally {
      setIsManaging(false);
    }
  }

  async function testConfig() {
    const apiKey = draft.apiKey === "******" ? "" : draft.apiKey;
    const normalized = normalizeLlmConfig({ ...draft, apiKey, hasApiKey: activeHasApiKey || Boolean(apiKey?.trim()) });
    if (!normalized.apiKey?.trim() && !normalized.hasApiKey) {
      setMessage("缺少 API Key，不能测试真实接口。");
      return;
    }
    if (!normalized.baseUrl?.trim() || !normalized.model.trim()) {
      setMessage("Base URL 和模型不能为空。");
      return;
    }
    setIsTesting(true);
    setMessage("正在测试真实接口……");
    try {
      const result = await testBackendLlmSettings(normalized);
      setMessage(`连接成功：${result.provider} / ${result.model}${result.response ? ` · ${result.response}` : ""}`);
    } catch (error) {
      setMessage(error instanceof Error ? `连接失败：${error.message}` : "连接失败");
    } finally {
      setIsTesting(false);
    }
  }

  async function loadModels() {
    const apiKey = draft.apiKey === "******" ? "" : draft.apiKey;
    const normalized = normalizeLlmConfig({ ...draft, apiKey, hasApiKey: activeHasApiKey || Boolean(apiKey?.trim()) });
    if (!normalized.apiKey?.trim() && !normalized.hasApiKey) {
      setMessage("缺少 API Key，不能读取模型列表。");
      return;
    }
    if (!normalized.baseUrl?.trim()) {
      setMessage("Base URL 不能为空。");
      return;
    }
    setIsLoadingModels(true);
    setMessage("正在读取模型列表……");
    try {
      const result = await listBackendLlmModels(normalized);
      setRemoteModels(result.models);
      setMessage(result.models.length ? `已读取 ${result.models.length} 个模型，点击列表可回填。` : "接口未返回模型列表，请手动填写 Model。");
    } catch (error) {
      setRemoteModels([]);
      setMessage(error instanceof Error ? `读取模型失败：${error.message}；仍可手动填写。` : "读取模型失败，仍可手动填写。");
    } finally {
      setIsLoadingModels(false);
    }
  }

  async function toggleKeyVisible() {
    if (isKeyVisible) {
      setDraft((current) => ({ ...current, apiKey: activeHasApiKey ? "******" : "" }));
      setIsKeyVisible(false);
      return;
    }
    if (!activeHasApiKey) {
      setIsKeyVisible(true);
      return;
    }
    setIsLoadingKey(true);
    setMessage("");
    try {
      const result = await getBackendLlmApiKey(draft.provider);
      setDraft((current) => ({ ...current, apiKey: result.apiKey }));
      setIsKeyVisible(true);
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "读取 Key 失败");
    } finally {
      setIsLoadingKey(false);
    }
  }

  async function createProvider() {
    setIsManaging(true);
    setMessage("");
    try {
      await onCreateProvider();
      setMessage("已新增供应商，请填写名称和接口配置后保存。");
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "新增供应商失败");
    } finally {
      setIsManaging(false);
    }
  }

  async function deleteProvider() {
    if (!activeProvider || activeProvider.builtin) return;
    if (deleteArmedProvider !== activeProvider.id) {
      setDeleteArmedProvider(activeProvider.id);
      setMessage(`再次点击删除按钮，确认删除“${activeProvider.name}”。`);
      return;
    }
    setIsManaging(true);
    setMessage("");
    try {
      await onDeleteProvider(activeProvider.id);
      setDeleteArmedProvider("");
      setMessage("供应商已删除。");
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "删除供应商失败");
    } finally {
      setIsManaging(false);
    }
  }

  return (
    <article className="panel config-editor-panel">
      <div className="panel-title">
        <Sparkles size={18} />
        <span>文本供应商配置</span>
        <strong>{activeHasApiKey || draft.apiKey?.trim() ? "Key 已填" : "未填 Key"}</strong>
      </div>
      <div className="llm-config-form">
        <label>
          供应商
          <div className="provider-select-row">
            <select value={draft.provider} onChange={(event) => update({ provider: event.target.value })}>
              {providers.map((provider) => (
                <option value={provider.id} key={provider.id}>{provider.name}</option>
              ))}
            </select>
            <button type="button" title="新增供应商" onClick={() => void createProvider()} disabled={isManaging}>
              <Plus size={16} />
            </button>
            <button
              type="button"
              className={deleteArmedProvider === activeProvider?.id ? "delete-armed" : ""}
              title={deleteArmedProvider === activeProvider?.id ? "再次点击确认删除" : "删除当前供应商"}
              aria-label={deleteArmedProvider === activeProvider?.id ? "确认删除当前供应商" : "删除当前供应商"}
              onClick={() => void deleteProvider()}
              disabled={isManaging || activeProvider?.builtin}
            >
              <Trash2 size={16} />
            </button>
          </div>
        </label>
        <label>
          配置名称
          <input value={draft.name} onChange={(event) => update({ name: event.target.value })} placeholder="例如：兔子 Coding" readOnly={activeProvider?.builtin} />
        </label>
        <label>
          接口类型
          <select value={draft.protocol} onChange={(event) => update({ protocol: event.target.value as LlmExecutorConfig["protocol"] })} disabled={activeProvider?.builtin}>
            <option value="openai-chat-completions">OpenAI Chat Completions</option>
            <option value="openai-responses">OpenAI Responses</option>
          </select>
        </label>
        <label className="wide-field">
          Base URL
          <input
            list="llm-base-url-options"
            value={draft.baseUrl ?? ""}
            onChange={(event) => update({ baseUrl: event.target.value })}
            placeholder="https://example.com/v1"
            readOnly={Boolean(activeProvider && !activeProvider.allowCustomBaseUrl && activeProvider.baseUrls.length === 1)}
          />
          <datalist id="llm-base-url-options">
            {activeProvider?.baseUrls.map((item) => <option value={item.url} key={item.url}>{item.label}</option>)}
          </datalist>
          <small>按供应商文档填写基础地址；程序会按接口类型追加 `/chat/completions` 或 `/responses`。</small>
        </label>
        <label>
          Model
          <div className="model-input-row">
            <input list="llm-model-options" value={draft.model} onChange={(event) => update({ model: event.target.value })} placeholder="模型 ID" />
            <button type="button" onClick={() => void loadModels()} disabled={isLoadingModels || isManaging || isTesting}>
              <RefreshCcw size={15} />
              {isLoadingModels ? "读取中" : "读取模型"}
            </button>
          </div>
          <datalist id="llm-model-options">
            {activeProvider?.models.map((model) => <option value={model.id} key={model.id}>{model.label}</option>)}
            {remoteModels.map((model) => <option value={model} key={model}>{model}</option>)}
          </datalist>
          {remoteModels.length > 0 && (
            <select aria-label="返回的模型列表" value="" onChange={(event) => event.target.value && update({ model: event.target.value })}>
              <option value="">选择返回的模型…</option>
              {remoteModels.map((model) => <option value={model} key={model}>{model}</option>)}
            </select>
          )}
        </label>
        <label className="wide-field">
          API Key
          <div className="key-input-row">
            <input
              type={isKeyVisible ? "text" : "password"}
              value={draft.apiKey ?? ""}
              onChange={(event) => update({ apiKey: event.target.value })}
              placeholder={activeHasApiKey ? "******" : "保存到本机后端设置"}
            />
            <button type="button" title={isKeyVisible ? "隐藏 Key" : "显示 Key"} onClick={() => void toggleKeyVisible()} disabled={isLoadingKey}>
              <Eye size={16} />
            </button>
          </div>
          <small className={activeHasApiKey ? "field-status success" : "field-status warning"}>
            {activeHasApiKey ? "当前供应商的 Key 已单独保存；切换供应商不会覆盖。" : "当前供应商尚未保存 Key。"}
          </small>
        </label>
        {draft.protocol !== "openai-responses" && (
          <label>
            Temperature
            <input
              type="number"
              min="0"
              max="1"
              step="0.1"
              value={draft.temperature}
              onChange={(event) => update({ temperature: Number(event.target.value) })}
            />
          </label>
        )}
        {reasoningControl?.type === "effort" && (
          <label>
            思考强度
            <select value={draft.reasoningEffort} onChange={(event) => update({ reasoningEffort: event.target.value as LlmExecutorConfig["reasoningEffort"] })}>
              <option value="default">默认（模型决定）</option>
              <option value="none">关闭</option>
              <option value="low">低</option>
              <option value="medium">中</option>
              <option value="high">高</option>
              <option value="xhigh">很高</option>
              <option value="max">最高</option>
            </select>
            <small>{reasoningControl.description}</small>
          </label>
        )}
        {reasoningControl?.type === "model" && (
          <label className="wide-field">
            思考模式
            <input value="由模型决定" readOnly />
            <small>{reasoningControl.description}</small>
          </label>
        )}
        <label className="checkbox-line">
          <input type="checkbox" checked={draft.jsonMode} onChange={(event) => update({ jsonMode: event.target.checked })} />
          JSON Output
        </label>
      </div>
      <div className="provider-model-note">
        <span>{activeProvider?.name ?? draft.provider}</span>
        <span>协议：{draft.protocol}</span>
        <span>{activeProvider?.description ?? "供应商配置来自后端 providerpack"}</span>
      </div>
      <div className="config-actions">
        <button className="primary-button" onClick={() => void saveConfig()} disabled={isManaging}>
          <Save size={16} />
          保存配置
        </button>
        <button onClick={() => void testConfig()} disabled={isTesting || isManaging}>
          <Play size={16} />
          {isTesting ? "测试中" : "测试连接"}
        </button>
        {message && <span>{message}</span>}
      </div>
    </article>
  );
}

function AgentProviderConfigForm({
  config,
  onChange,
  onCreateProvider,
  onDeleteProvider,
}: {
  config: AgentProviderConfig;
  onChange: (config: AgentProviderConfig) => Promise<void>;
  onCreateProvider: () => Promise<void>;
  onDeleteProvider: (providerId: string) => Promise<void>;
}) {
  const [draft, setDraft] = useState<AgentProviderConfig>(config);
  const [message, setMessage] = useState("");
  const [isKeyVisible, setIsKeyVisible] = useState(false);
  const [isSaving, setIsSaving] = useState(false);
  const [isTesting, setIsTesting] = useState(false);
  const [isLoadingModels, setIsLoadingModels] = useState(false);
  const [remoteModels, setRemoteModels] = useState<string[]>([]);
  const profiles = Object.entries(draft.profiles ?? {});

  useEffect(() => {
    setDraft({ ...config });
    setIsKeyVisible(false);
  }, [config]);

  function update(next: Partial<AgentProviderConfig>) {
    setDraft((current) => ({ ...current, ...next }));
    setMessage("");
  }

  async function selectProvider(providerId: string) {
    const profile = draft.profiles?.[providerId];
    if (!profile) return;
    await onChange({ ...draft, provider: providerId, ...profile, apiKey: profile.apiKey, profiles: draft.profiles });
  }

  async function saveConfig() {
    const apiKey = draft.apiKey;
    setIsSaving(true);
    setMessage("正在保存 Agent Provider……");
    try {
      await onChange({ ...draft, apiKey, hasApiKey: draft.hasApiKey || Boolean(apiKey?.trim()) });
      setMessage("Agent Provider 已保存；后续全集 Agent 将使用这份配置。");
      setIsKeyVisible(false);
    } catch (error) {
      setMessage(error instanceof Error ? `保存失败：${error.message}` : "保存失败");
    } finally {
      setIsSaving(false);
    }
  }

  async function testConfig() {
    const apiKey = draft.apiKey;
    setIsTesting(true);
    setMessage("正在启动隔离 Codex CLI 测试……");
    try {
      const result = await testBackendAgentSettings({ ...draft, enabled: true, apiKey, hasApiKey: draft.hasApiKey || Boolean(apiKey?.trim()) });
      setMessage(`测试成功：${result.provider} / ${result.model} · ${result.response}`);
    } catch (error) {
      setMessage(error instanceof Error ? `测试失败：${error.message}` : "测试失败");
    } finally {
      setIsTesting(false);
    }
  }

  async function toggleKeyVisible() {
    setIsKeyVisible((current) => !current);
  }

  async function loadModels() {
    setIsLoadingModels(true);
    setMessage("正在读取 Provider 模型列表……");
    try {
      const result = await listBackendAgentModels({ ...draft, enabled: true });
      setRemoteModels(result.models);
      setMessage(result.models.length ? `已读取 ${result.models.length} 个模型，请选择或回填。` : "接口未返回模型列表，请手动填写 Model。");
    } catch (error) {
      setMessage(error instanceof Error ? `读取模型失败：${error.message}` : "读取模型失败");
    } finally {
      setIsLoadingModels(false);
    }
  }

  return (
    <article className="panel config-editor-panel">
      <div className="panel-title">
        <Terminal size={18} />
        <span>Codex CLI Provider</span>
        <strong>{draft.enabled ? (draft.hasApiKey || draft.apiKey?.trim() ? "已启用" : "缺少 Key") : "未启用"}</strong>
      </div>
      <div className="provider-select-row">
        <select value={draft.provider} onChange={(event) => void selectProvider(event.target.value)} aria-label="激活 Agent Provider">
          {profiles.map(([id, profile]) => <option value={id} key={id}>{profile.name}{profile.builtin ? "（官方）" : ""}</option>)}
        </select>
        <button type="button" title="新增 Provider" onClick={() => void onCreateProvider()}>+</button>
        <button type="button" title="删除当前自定义 Provider" disabled={draft.profiles?.[draft.provider]?.builtin} onClick={() => void onDeleteProvider(draft.provider)}>−</button>
      </div>
      <p className="config-description">全集 Agent 只使用这里保存的 App Provider，并在隔离的 Codex 环境中运行。不会读取本机 Codex 的登录态、Provider 或配置；未启用时不能运行全集 Agent。</p>
      <div className="llm-config-form">
        <label className="checkbox-line wide-field">
          <input type="checkbox" checked={draft.enabled} onChange={(event) => update({ enabled: event.target.checked })} />
          使用 App Provider（推荐）
        </label>
        <label>
          配置名称
          <input value={draft.name} onChange={(event) => update({ name: event.target.value })} placeholder="例如：公司 OpenAI 兼容线路" />
        </label>
        <label>
          Model
          <div className="model-input-row">
            <input list="agent-model-options" value={draft.model} onChange={(event) => update({ model: event.target.value })} placeholder="例如：gpt-5.6-terra" />
            <button type="button" onClick={() => void loadModels()} disabled={isLoadingModels || isSaving || isTesting}>{isLoadingModels ? "读取中" : "拉取模型"}</button>
          </div>
          <datalist id="agent-model-options">{remoteModels.map((model) => <option value={model} key={model} />)}</datalist>
          {remoteModels.length > 0 && <select aria-label="Provider 模型列表" value="" onChange={(event) => event.target.value && update({ model: event.target.value })}><option value="">选择已拉取模型</option>{remoteModels.map((model) => <option value={model} key={model}>{model}</option>)}</select>}
        </label>
        <label className="wide-field">
          Base URL
          <input value={draft.baseUrl} onChange={(event) => update({ baseUrl: event.target.value })} placeholder="https://api.example.com/v1" />
          <small>Codex CLI 使用 Responses 协议；填写 Provider 的 API 基础地址，不要填 `/responses`。</small>
        </label>
        <label className="wide-field">
          API Key
          <div className="key-input-row">
            <input type={isKeyVisible ? "text" : "password"} value={draft.apiKey ?? ""} onChange={(event) => update({ apiKey: event.target.value })} placeholder={draft.hasApiKey ? "已保存，留空不修改" : "保存到本机后端设置"} />
            <button type="button" title={isKeyVisible ? "隐藏本次输入" : "显示本次输入"} onClick={() => void toggleKeyVisible()}><Eye size={16} /></button>
          </div>
          <small className={draft.hasApiKey ? "field-status success" : "field-status warning"}>{draft.hasApiKey ? "Key 已保存到本机设置。" : "尚未保存 API Key。"}</small>
        </label>
        <label>
          思考强度
          <select value={draft.reasoningEffort} onChange={(event) => update({ reasoningEffort: event.target.value as AgentProviderConfig["reasoningEffort"] })}>
            <option value="default">默认</option>
            <option value="minimal">最小</option>
            <option value="low">低</option>
            <option value="medium">中</option>
            <option value="high">高</option>
            <option value="xhigh">很高</option>
          </select>
        </label>
      </div>
      <div className="provider-model-note"><span>协议：OpenAI Responses</span><span>运行方式：隔离 Codex CLI</span><span>{draft.enabled ? "全集 Agent 使用 App 配置" : "请启用并测试 App Provider 后再运行"}</span></div>
      <div className="config-actions">
        <button className="primary-button" onClick={() => void saveConfig()} disabled={isSaving || isTesting}><Save size={16} />保存配置</button>
        <button onClick={() => void testConfig()} disabled={isSaving || isTesting}><Play size={16} />{isTesting ? "测试中" : "测试 Codex CLI"}</button>
        {message && <span>{message}</span>}
      </div>
    </article>
  );
}
