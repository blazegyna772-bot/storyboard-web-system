import { useEffect, useMemo, useRef, useState } from "react";
import {
  Activity,
  BookOpenCheck,
  ChevronLeft,
  ChevronRight,
  Clock3,
  Film,
  FolderKanban,
  Languages,
  LayoutGrid,
  List,
  Monitor,
  Plus,
  Rocket,
  Search,
  Trash2,
  Upload,
} from "lucide-react";
import { toBackendAssetImageUrl } from "../lib/assetApi";
import type { StoryboardProject } from "../lib/projectStore";
import { VISUAL_STANDARD_OPTIONS, visualStandardLabel, type AnalysisOptions, type VisualStandard } from "../lib/storyboard";

export function ProjectCenterView({
  projects,
  activeProjectId,
  onOpenCreateProject,
  onOpenProject,
  onRequestDeleteProject,
  onUpdateProjectCover,
  onUpdateProjectOptions,
}: {
  projects: StoryboardProject[];
  activeProjectId: string;
  onOpenCreateProject: () => void;
  onOpenProject: (projectId: string) => void;
  onRequestDeleteProject: (project: StoryboardProject) => void;
  onUpdateProjectCover: (projectId: string, file: File) => void;
  onUpdateProjectOptions: (projectId: string, options: AnalysisOptions) => void;
}) {
  const [query, setQuery] = useState("");
  const [sort, setSort] = useState<"updated" | "created" | "name">("updated");
  const [display, setDisplay] = useState<"cards" | "list">("cards");
  const [page, setPage] = useState(1);
  const [selectedProjectId, setSelectedProjectId] = useState(activeProjectId);
  const pageSize = 12;
  const visibleProjects = useMemo(() => {
    const normalized = query.trim().toLowerCase();
    return projects
      .filter((project) => !normalized || `${project.name} ${project.folderName ?? ""}`.toLowerCase().includes(normalized))
      .slice()
      .sort((left, right) => {
        if (sort === "name") return left.name.localeCompare(right.name, "zh-Hans-CN");
        if (sort === "created") return new Date(right.createdAt || right.updatedAt).getTime() - new Date(left.createdAt || left.updatedAt).getTime();
        return new Date(right.updatedAt).getTime() - new Date(left.updatedAt).getTime();
      });
  }, [projects, query, sort]);
  const pageCount = Math.max(1, Math.ceil(visibleProjects.length / pageSize));
  const currentPage = Math.min(page, pageCount);
  const pagedProjects = visibleProjects.slice((currentPage - 1) * pageSize, currentPage * pageSize);
  const selectedProject = projects.find((project) => project.projectId === selectedProjectId) ?? visibleProjects[0] ?? null;
  const totalEpisodes = projects.reduce((sum, project) => sum + projectStats(project).episodeCount, 0);
  const totalAssets = projects.reduce((sum, project) => sum + projectStats(project).assetCount, 0);

  useEffect(() => {
    if (selectedProjectId && projects.some((project) => project.projectId === selectedProjectId)) return;
    const fallbackProjectId = projects.some((project) => project.projectId === activeProjectId)
      ? activeProjectId
      : visibleProjects[0]?.projectId ?? "";
    setSelectedProjectId(fallbackProjectId);
  }, [activeProjectId, projects, selectedProjectId, visibleProjects]);

  return (
    <section className="project-center-page">
      <SoftwareOverview projectCount={projects.length} episodeCount={totalEpisodes} assetCount={totalAssets} />

      <section className="project-workspace-zone">
        <header className="project-center-toolbar">
          <div className="project-zone-title"><h1>作品</h1><span>{visibleProjects.length} 个项目</span></div>
          <label className="project-center-search">
            <Search size={16} />
            <input value={query} onChange={(event) => { setQuery(event.target.value); setPage(1); }} placeholder="搜索项目" />
          </label>
          <select value={sort} onChange={(event) => setSort(event.target.value as typeof sort)} aria-label="项目排序">
            <option value="updated">最近更新</option>
            <option value="created">创建时间</option>
            <option value="name">项目名称</option>
          </select>
          <div className="project-display-switch" aria-label="显示方式">
            <button className={display === "cards" ? "active" : ""} onClick={() => setDisplay("cards")} title="卡片"><LayoutGrid size={16} /></button>
            <button className={display === "list" ? "active" : ""} onClick={() => setDisplay("list")} title="列表"><List size={16} /></button>
          </div>
          <button className="primary-button" onClick={onOpenCreateProject}><Plus size={16} />新建项目</button>
        </header>

        <div className="project-workspace-body">
          <div className="project-list-region">
            <div className={display === "cards" ? "project-collection cards" : "project-collection list"}>
              {!projects.length && (
                <div className="project-center-empty"><FolderKanban size={32} /><strong>还没有项目</strong><span>创建第一个全集生产项目。</span><button className="primary-button" onClick={onOpenCreateProject}><Plus size={16} />新建项目</button></div>
              )}
              {!!projects.length && !pagedProjects.length && <div className="project-center-empty"><Search size={28} /><strong>没有匹配的项目</strong></div>}
              {pagedProjects.map((project) => (
                <ProjectEntry
                  key={project.projectId}
                  project={project}
                  display={display}
                  selected={project.projectId === selectedProject?.projectId}
                  onSelect={() => setSelectedProjectId(project.projectId)}
                  onOpen={() => onOpenProject(project.projectId)}
                />
              ))}
            </div>
            {visibleProjects.length > pageSize && (
              <footer className="project-center-pagination">
                <button onClick={() => setPage((value) => Math.max(1, value - 1))} disabled={currentPage === 1}><ChevronLeft size={16} /></button>
                <strong>{currentPage} / {pageCount}</strong>
                <button onClick={() => setPage((value) => Math.min(pageCount, value + 1))} disabled={currentPage === pageCount}><ChevronRight size={16} /></button>
              </footer>
            )}
          </div>
          <ProjectDetailPanel
            project={selectedProject}
            onOpen={() => selectedProject && onOpenProject(selectedProject.projectId)}
            onDelete={() => selectedProject && onRequestDeleteProject(selectedProject)}
            onUpdateCover={(file) => selectedProject && onUpdateProjectCover(selectedProject.projectId, file)}
            onUpdateProjectOptions={(options) => selectedProject && onUpdateProjectOptions(selectedProject.projectId, options)}
          />
        </div>
      </section>
    </section>
  );
}

function SoftwareOverview({ projectCount, episodeCount, assetCount }: { projectCount: number; episodeCount: number; assetCount: number }) {
  return (
    <section className="software-overview-zone">
      <div className="software-feature">
        <div className="software-feature-mark"><BookOpenCheck size={26} /></div>
        <div><span>全集生产中枢</span><h1>先统一全剧，再进入每一集</h1><p>导演、美术、资产身份与连续性在全集视角下确认，单集生产始终消费同一套正式产物。</p></div>
      </div>
      <section className="software-status-panel">
        <header><Activity size={16} /><strong>工作区概况</strong></header>
        <div><span><strong>{projectCount}</strong>项目</span><span><strong>{episodeCount}</strong>集剧本</span><span><strong>{assetCount}</strong>项资产</span></div>
      </section>
      <section className="software-update-panel">
        <header><Rocket size={16} /><strong>当前版本</strong></header>
        <p>项目中心工作台更新</p>
        <span>项目选择与进入分离，固定详情区已启用。</span>
      </section>
    </section>
  );
}

function ProjectEntry({ project, display, selected, onSelect, onOpen }: { project: StoryboardProject; display: "cards" | "list"; selected: boolean; onSelect: () => void; onOpen: () => void }) {
  const stats = projectStats(project);
  const state = projectState(project, stats.assetCount);
  return (
    <article className={`project-entry ${display}${selected ? " selected" : ""}`} onDoubleClick={onOpen} title="单击查看项目，双击进入全集工作区">
      <button className="project-entry-main" onClick={onSelect} aria-label={`查看项目 ${project.name}`}>
        <ProjectCover project={project} />
        <span className="project-entry-copy">
          <span className="project-entry-state">{state.label}</span>
          <strong>{project.name}</strong>
          <small>{state.next}</small>
        </span>
        <span className="project-entry-meta">
          <span><Film size={14} />{stats.episodeCount} 集</span>
          <span><Clock3 size={14} />{formatRelativeTime(project.updatedAt)}</span>
        </span>
      </button>
    </article>
  );
}

function ProjectCover({ project, large = false }: { project: StoryboardProject; large?: boolean }) {
  return (
    <span className={large ? "project-entry-cover large" : "project-entry-cover"}>
      {project.coverImage ? <img src={toBackendAssetImageUrl(project.coverImage)} alt="" /> : <span>{project.name.slice(0, 1) || "项"}</span>}
    </span>
  );
}

function ProjectDetailPanel({ project, onOpen, onDelete, onUpdateCover, onUpdateProjectOptions }: { project: StoryboardProject | null; onOpen: () => void; onDelete: () => void; onUpdateCover: (file: File) => void; onUpdateProjectOptions: (options: AnalysisOptions) => void }) {
  const fileInput = useRef<HTMLInputElement | null>(null);
  if (!project) return <aside className="project-detail-panel empty"><FolderKanban size={30} /><strong>选择一个项目</strong><span>在左侧查看项目详情。</span></aside>;
  const stats = projectStats(project);
  const state = projectState(project, stats.assetCount);
  const updateOption = <Key extends keyof AnalysisOptions,>(key: Key, value: AnalysisOptions[Key]) => onUpdateProjectOptions({ ...project.options, [key]: value });
  return (
    <aside className="project-detail-panel" aria-label="项目详情">
      <header><strong>项目详情</strong><span>{formatRelativeTime(project.updatedAt)}</span></header>
      <div className="project-detail-content">
        <div className="project-detail-identity">
          <button className="project-cover-edit" onClick={() => fileInput.current?.click()} title="更换封面"><ProjectCover project={project} large /><Upload size={15} /></button>
          <input ref={fileInput} type="file" accept="image/*" hidden onChange={(event) => { const file = event.target.files?.[0]; if (file) onUpdateCover(file); event.currentTarget.value = ""; }} />
          <div><strong>{project.name}</strong><span>{state.label}</span></div>
        </div>
        <button className="primary-button project-open-button" onClick={onOpen}>进入项目</button>
        <section className="project-detail-section project-settings"><h3>项目设置</h3><dl>
          <div><dt><Languages size={15} />默认台词语言</dt><dd><select aria-label="默认台词语言" value={project.options.contentLanguage} onChange={(event) => updateOption("contentLanguage", event.target.value)}><option value="zh-CN">中文</option><option value="en-US">英文</option></select></dd></div>
          <div><dt><Film size={15} />内容形态</dt><dd><select aria-label="内容形态" value={project.options.contentType} onChange={(event) => updateOption("contentType", event.target.value)}><option value="短剧">短剧</option><option value="剧集">剧集</option><option value="电影">电影</option><option value="短片">短片</option><option value="广告">广告</option></select></dd></div>
          <div><dt><Monitor size={15} />成片画幅</dt><dd><select aria-label="成片画幅" value={project.options.aspectRatio} onChange={(event) => updateOption("aspectRatio", event.target.value)}><option value="9:16">9:16 竖屏</option><option value="16:9">16:9 横屏</option><option value="1:1">1:1 方形</option><option value="4:3">4:3</option><option value="2.39:1">2.39:1 宽银幕</option></select></dd></div>
          <div><dt><Film size={15} />视觉制式</dt><dd><select aria-label="项目视觉制式" value={project.options.visualStandard} onChange={(event) => event.target.value && updateOption("visualStandard", event.target.value as Exclude<VisualStandard, "">)}><option value="">未设置</option>{VISUAL_STANDARD_OPTIONS.map((item) => <option key={item.value} value={item.value}>{item.label}</option>)}</select></dd></div>
        </dl>{!project.options.visualStandard && <p>进入美术与资产设计前，请选择项目视觉制式。</p>}{project.options.visualStandard && <p>{visualStandardLabel(project.options.visualStandard)}。设置变更只提示受影响的后续阶段，不使已有产物失效。</p>}</section>
        <section className="project-detail-section"><h3>生产概况</h3><dl><div><dt>集数</dt><dd>{stats.episodeCount}</dd></div><div><dt>资产</dt><dd>{stats.assetCount}</dd></div><div><dt>下一步</dt><dd>{state.next}</dd></div><div><dt>最近更新</dt><dd>{new Date(project.updatedAt).toLocaleString("zh-CN", { hour12: false })}</dd></div></dl></section>
        <section className="project-detail-section secondary"><h3>工程信息</h3><p>{project.folderName || project.name}</p><p>{project.projectId}</p></section>
      </div>
      <footer><button className="danger-quiet-button" onClick={onDelete}><Trash2 size={15} />删除项目</button></footer>
    </aside>
  );
}

function projectStats(project: StoryboardProject) {
  if (project.stats) return project.stats;
  return {
    episodeCount: project.analysis.episodes.length,
    assetCount: project.analysis.episodes.reduce((sum, episode) => sum + episode.assets.length, 0),
    shotCount: project.analysis.episodes.reduce((sum, episode) => sum + episode.shots.length, 0),
    totalCharacters: project.analysis.totalCharacters,
  };
}

function projectState(project: StoryboardProject, assetCount: number) {
  if (!project.script.trim()) return { label: "待导入剧本", next: "导入全集剧本" };
  if (!assetCount) return { label: "全集分析中", next: "继续全集分析" };
  return { label: "全集制作中", next: "继续上次工作" };
}

function formatRelativeTime(value: string) {
  const timestamp = new Date(value).getTime();
  const delta = Date.now() - timestamp;
  if (!Number.isFinite(timestamp)) return "时间未知";
  if (delta < 60_000) return "刚刚更新";
  if (delta < 3_600_000) return `${Math.floor(delta / 60_000)} 分钟前`;
  if (delta < 86_400_000) return `${Math.floor(delta / 3_600_000)} 小时前`;
  return new Date(value).toLocaleDateString("zh-CN");
}
