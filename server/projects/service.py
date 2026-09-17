from __future__ import annotations

import re
import secrets
import base64
import binascii
import hashlib
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from server.core.config import APP_CONFIG_FILE, default_project_root_dir
from server.projects.models import AnalysisOptions, BackendRoot, RootState, StoryboardProject
from server.projects.visual_standard import visual_standard_config
from server.storage.json_io import read_json, write_json


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def safe_folder_name(value: str) -> str:
    cleaned = re.sub(r'[\\/:*?"<>|]', "-", value.strip())
    cleaned = re.sub(r"\s+", " ", cleaned)
    return cleaned or default_project_name()


def default_project_name() -> str:
    now = datetime.now()
    return f"{now.year}{now.month:02d}{now.day:02d}-001"


def create_project_id() -> str:
    return f"PRJ-{int(datetime.now().timestamp() * 1000):X}-{secrets.token_hex(2).upper()}"


def read_app_config() -> dict[str, Any]:
    parsed = read_json(APP_CONFIG_FILE, {})
    roots = parsed.get("roots")
    default_root = str(default_project_root_dir().resolve())
    normalized_roots = roots if isinstance(roots, list) else []
    normalized_roots = [default_root, *[str(Path(item).expanduser().resolve()) for item in normalized_roots if str(Path(item).expanduser().resolve()) != default_root]]
    active_root = str(parsed.get("activeRootPath") or "") or default_root
    if active_root not in normalized_roots:
        active_root = default_root
    default_project_root_dir().mkdir(parents=True, exist_ok=True)
    return {
        "roots": normalized_roots,
        "activeRootPath": active_root,
    }


def write_app_config(config: dict[str, Any]) -> None:
    write_json(APP_CONFIG_FILE, config)


def get_root_state() -> RootState:
    config = read_app_config()
    roots = [
        BackendRoot(rootName=Path(root_path).name, rootPath=root_path, isActive=root_path == config["activeRootPath"])
        for root_path in config["roots"]
    ]
    return RootState(roots=roots, activeRootPath=config["activeRootPath"])


def add_root(root_path: str) -> RootState:
    resolved = str(Path(root_path).expanduser().resolve())
    Path(resolved).mkdir(parents=True, exist_ok=True)
    config = read_app_config()
    roots = [resolved, *[item for item in config["roots"] if item != resolved]]
    write_app_config({**config, "roots": roots, "activeRootPath": resolved})
    return get_root_state()


def activate_root(root_path: str) -> RootState:
    resolved = str(Path(root_path).expanduser().resolve())
    Path(resolved).mkdir(parents=True, exist_ok=True)
    config = read_app_config()
    roots = [resolved, *[item for item in config["roots"] if item != resolved]]
    write_app_config({**config, "roots": roots, "activeRootPath": resolved})
    return get_root_state()


def remove_root(root_path: str) -> RootState:
    resolved = str(Path(root_path).expanduser().resolve())
    default_root = str(default_project_root_dir().resolve())
    if resolved == default_root:
        return get_root_state()
    config = read_app_config()
    roots = [item for item in config["roots"] if item != resolved]
    active = "" if config["activeRootPath"] == resolved else config["activeRootPath"]
    write_app_config({"roots": roots, "activeRootPath": active})
    return get_root_state()


def require_active_root() -> Path:
    config = read_app_config()
    active = config["activeRootPath"]
    if not active:
        raise ValueError("未配置当前项目根目录")
    root = Path(active)
    root.mkdir(parents=True, exist_ok=True)
    return root


def empty_analysis(options: dict[str, Any] | None) -> dict[str, Any]:
    return {"totalCharacters": 0, "options": options or {}, "episodes": [], "warnings": []}


def normalize_project_options(options: dict[str, Any] | None) -> dict[str, Any]:
    raw = dict(options or {})
    if raw.get("contentType") == "中剧":
        raw["contentType"] = "剧集"
    return AnalysisOptions.model_validate(raw).model_dump()


def create_project_record(name: str, options: dict[str, Any] | None) -> StoryboardProject:
    safe_name = name.strip() or default_project_name()
    raw_options = options or {}
    if not visual_standard_config(str(raw_options.get("visualStandard") or ""))["id"]:
        raise ValueError("创建项目时必须选择项目视觉制式。")
    normalized_options = normalize_project_options(raw_options)
    now = now_iso()
    return StoryboardProject(
        projectId=create_project_id(),
        name=safe_name,
        folderName=safe_folder_name(safe_name),
        createdAt=now,
        updatedAt=now,
        description="",
        owner="",
        status="制作中",
        coverImage="",
        script="",
        options=normalized_options,
        analysis=empty_analysis(normalized_options),
    )


def project_dir(root_path: Path, project: StoryboardProject) -> Path:
    return root_path / safe_folder_name(project.folderName or project.name)


def normalize_episode_text(value: str) -> str:
    normalized = value.replace("\r\n", "\n").replace("\r", "\n")
    return "\n".join(line for line in normalized.split("\n") if line.strip()).strip("\n")


def write_project(root_path: Path, project: StoryboardProject, source_update_mode: str = "replace") -> StoryboardProject:
    raw_options = project.options or {}
    visual_standard = str(raw_options.get("visualStandard") or "") if isinstance(raw_options, dict) else ""
    if visual_standard and not visual_standard_config(visual_standard)["id"]:
        raise ValueError("项目视觉制式无效。")
    project.options = normalize_project_options(raw_options)
    folder_name = safe_folder_name(project.folderName or project.name)
    project.folderName = folder_name
    if not project.createdAt:
        project.createdAt = project.updatedAt or now_iso()
    project.updatedAt = now_iso()
    base = root_path / folder_name
    episodes_dir = base / "input" / "episodes"
    episodes_dir.mkdir(parents=True, exist_ok=True)
    (base / "config").mkdir(parents=True, exist_ok=True)
    (base / "artifacts").mkdir(parents=True, exist_ok=True)
    (base / "exports").mkdir(parents=True, exist_ok=True)

    # Keep episode text separate from project metadata, so large scripts are not read for lists.
    episodes = project.analysis.get("episodes") if isinstance(project.analysis, dict) else None
    episode_texts = [
        (str(episode.get("episodeId") or "EP01"), normalize_episode_text(str(episode.get("sourceText") or "")))
        for episode in episodes or []
        if isinstance(episode, dict)
    ]
    episode_ids = [episode_id for episode_id, _ in episode_texts]
    if len(episode_ids) != len(set(episode_ids)):
        raise ValueError("分集编号重复，请返回分集确认后重新保存。")
    desired_episode_texts: dict[str, str] | None = None
    if any(text.strip() for _, text in episode_texts):
        desired_episode_texts = {episode_id: text for episode_id, text in episode_texts if text.strip()}
    elif project.script.strip():
        desired_episode_texts = {"EP01": normalize_episode_text(project.script)}

    if desired_episode_texts is not None:
        existing_episode_texts = {
            path.stem: normalize_episode_text(path.read_text(encoding="utf-8"))
            for path in episodes_dir.glob("*.txt")
        }
        source_changed = existing_episode_texts != desired_episode_texts
        for old_file in episodes_dir.glob("*.txt"):
            old_file.unlink()
        for episode_id, source_text in desired_episode_texts.items():
            (episodes_dir / f"{episode_id}.txt").write_text(source_text, encoding="utf-8")
        if source_changed:
            if source_update_mode == "incremental":
                reconcile_checked_script(base, desired_episode_texts, episodes or [])
            else:
                invalidate_checked_script(base)
    project.stats = build_project_stats(base)
    manifest = project.model_dump(exclude={"script", "analysis"})
    manifest["storageVersion"] = 2
    write_json(base / "project.json", manifest)
    return project


def invalidate_checked_script(base: Path) -> None:
    artifact_dir = base / "artifacts" / "script_check"
    result_path = artifact_dir / "result.json"
    if result_path.exists():
        result_path.unlink()
    episodes_dir = artifact_dir / "episodes"
    if episodes_dir.exists():
        for path in episodes_dir.glob("*.txt"):
            path.unlink()


def reconcile_checked_script(base: Path, source_texts: dict[str, str], episode_rows: list[dict[str, Any]]) -> None:
    artifact_dir = base / "artifacts" / "script_check"
    checked_dir = artifact_dir / "episodes"
    metadata_path = artifact_dir / "result.json"
    previous = read_json(metadata_path, {})
    previous_items = previous.get("episodes") if isinstance(previous, dict) else []
    previous_by_id = {
        str(item.get("episodeId")): item
        for item in previous_items or []
        if isinstance(item, dict) and item.get("episodeId")
    }
    checked_dir.mkdir(parents=True, exist_ok=True)
    titles = {
        str(row.get("episodeId") or ""): str(row.get("title") or row.get("episodeId") or "")
        for row in episode_rows
        if isinstance(row, dict)
    }
    next_items: list[dict[str, Any]] = []
    for episode_id, source_text in source_texts.items():
        source_digest = hashlib.sha256(source_text.encode("utf-8")).hexdigest()
        checked_path = checked_dir / f"{episode_id}.txt"
        previous_item = previous_by_id.get(episode_id)
        if previous_item and previous_item.get("sourceHash") == source_digest and checked_path.exists():
            next_items.append(previous_item)
            continue
        checked_path.write_text(source_text, encoding="utf-8")
        next_items.append({
            "episodeId": episode_id,
            "title": titles.get(episode_id) or episode_id,
            "status": "pass",
            "changed": False,
            "validationIssues": [],
            "llmError": "",
            "sourceHash": source_digest,
            "manuallyEdited": False,
            "sourceMode": "original",
            "checkPerformed": False,
        })
    expected_files = {f"{episode_id}.txt" for episode_id in source_texts}
    for path in checked_dir.glob("*.txt"):
        if path.name not in expected_files:
            path.unlink()
    all_original = all(item.get("sourceMode", previous.get("sourceMode")) == "original" for item in next_items)
    all_checked = all(item.get("checkPerformed", previous.get("checkPerformed")) is not False for item in next_items)
    write_json(metadata_path, {
        "status": "fail" if any(item.get("status") == "fail" for item in next_items) else "pass",
        "validationIssues": [f"{item['episodeId']} 程序检查不通过" for item in next_items if item.get("status") == "fail"],
        "sourceMode": "original" if all_original else "formatted",
        "checkPerformed": all_checked,
        "promptId": str(previous.get("promptId") or ""),
        "savedAt": now_iso(),
        "episodes": next_items,
    })


def read_project_script(base: Path) -> str:
    episodes_dir = base / "input" / "episodes"
    episode_files = sorted(episodes_dir.glob("*.txt"), key=lambda p: p.name)
    if episode_files:
        return "\n".join(text for text in (normalize_episode_text(f.read_text(encoding="utf-8")) for f in episode_files) if text)
    return ""


def read_project_analysis(base: Path, options: dict[str, Any] | None) -> dict[str, Any]:
    episodes_dir = base / "input" / "episodes"
    episodes = []
    for episode_file in sorted(episodes_dir.glob("*.txt"), key=lambda path: path.name):
        source_text = normalize_episode_text(episode_file.read_text(encoding="utf-8"))
        title = next((line.strip() for line in source_text.splitlines() if line.strip()), episode_file.stem)
        episodes.append({
            "episodeId": episode_file.stem,
            "title": title,
            "logline": "",
            "sourceText": source_text,
            "characterCount": len(source_text),
            "assets": [],
            "shots": [],
            "prompts": [],
        })
    return {
        "totalCharacters": sum(episode["characterCount"] for episode in episodes),
        "options": options or {},
        "episodes": episodes,
        "warnings": [],
    }


def read_project_by_folder(root_path: Path, folder_name: str, include_script: bool) -> StoryboardProject | None:
    base = root_path / folder_name
    manifest = read_json(base / "project.json", None)
    if not isinstance(manifest, dict):
        return None
    manifest = migrate_legacy_project_manifest(base, manifest)
    manifest["script"] = read_project_script(base) if include_script else ""
    manifest["rootName"] = root_path.name
    manifest.setdefault("projectId", manifest.get("project_id"))
    manifest.setdefault("name", manifest.get("title") or manifest.get("projectId") or folder_name)
    manifest.setdefault("folderName", folder_name)
    manifest.setdefault("updatedAt", manifest.get("updated_at") or manifest.get("created_at") or now_iso())
    manifest.setdefault("createdAt", manifest.get("created_at") or manifest.get("updatedAt") or now_iso())
    manifest.setdefault("description", "")
    manifest.setdefault("owner", "")
    manifest.setdefault("status", "制作中")
    manifest.setdefault("coverImage", "")
    manifest["options"] = normalize_project_options(manifest.get("options"))
    manifest["analysis"] = read_project_analysis(base, manifest.get("options")) if include_script else empty_analysis(manifest.get("options"))
    manifest["stats"] = build_project_stats(base)
    return StoryboardProject(**manifest)


def list_projects(root_path: Path) -> list[StoryboardProject]:
    projects = []
    for entry in root_path.iterdir() if root_path.exists() else []:
        if not entry.is_dir():
            continue
        try:
            project = read_project_by_folder(root_path, entry.name, include_script=False)
        except Exception:
            project = None
        if project:
            projects.append(project)
    return sorted(projects, key=lambda p: p.updatedAt, reverse=True)


def summarize_project(project: StoryboardProject) -> dict[str, Any]:
    summary = project.model_dump(exclude={"script", "analysis"})
    return summary


def migrate_legacy_project_manifest(base: Path, manifest: dict[str, Any]) -> dict[str, Any]:
    if int(manifest.get("storageVersion") or 0) >= 2 and "analysis" not in manifest and "script" not in manifest:
        return manifest

    episodes_dir = base / "input" / "episodes"
    episode_files = list(episodes_dir.glob("*.txt")) if episodes_dir.exists() else []
    if not episode_files:
        analysis = manifest.get("analysis") if isinstance(manifest.get("analysis"), dict) else {}
        episodes = analysis.get("episodes") if isinstance(analysis.get("episodes"), list) else []
        episode_texts = [
            (str(episode.get("episodeId") or f"EP{index + 1:02d}"), str(episode.get("sourceText") or ""))
            for index, episode in enumerate(episodes)
            if isinstance(episode, dict) and str(episode.get("sourceText") or "").strip()
        ]
        script = str(manifest.get("script") or "")
        if episode_texts or script.strip():
            episodes_dir.mkdir(parents=True, exist_ok=True)
            if episode_texts:
                for episode_id, source_text in episode_texts:
                    (episodes_dir / f"{episode_id}.txt").write_text(normalize_episode_text(source_text), encoding="utf-8")
            else:
                (episodes_dir / "EP01.txt").write_text(normalize_episode_text(script), encoding="utf-8")

    migrated = {key: value for key, value in manifest.items() if key not in {"analysis", "script"}}
    migrated["storageVersion"] = 2
    migrated["stats"] = build_project_stats(base)
    write_json(base / "project.json", migrated)
    return migrated


def build_project_stats(base: Path) -> dict[str, Any]:
    episode_files = sorted((base / "input" / "episodes").glob("*.txt"))
    episode_texts = [path.read_text(encoding="utf-8").strip() for path in episode_files]
    episode_panel_counts = {path.stem: 0 for path in episode_files}
    total_characters = len("\n".join(text for text in episode_texts if text))
    asset_ids: set[str] = set()
    formal_catalog = read_json(base / "artifacts" / "series" / "asset-catalog.json", {})
    formal_assets = formal_catalog.get("assets") if isinstance(formal_catalog, dict) else None
    if isinstance(formal_assets, dict):
        for kind in ("characters", "scenes", "props"):
            for row in formal_assets.get(kind) or []:
                if isinstance(row, dict) and str(row.get("asset_id") or "").strip():
                    asset_ids.add(str(row["asset_id"]).strip())
    else:
        for kind in ("characters", "scenes", "props"):
            rows = read_json(base / "true_sources" / f"{kind}.json", [])
            if not isinstance(rows, list):
                continue
            for row in rows:
                if not isinstance(row, dict):
                    continue
                asset_id = str(row.get("asset_id") or row.get("id") or "").strip()
                if asset_id:
                    asset_ids.add(asset_id)

    # Keep a useful fallback for older projects that only have storyboard-design
    # artifacts, then let the formal panel documents override each episode.
    storyboard_dir = base / "artifacts" / "story_workflow" / "storyboard_design"
    for path in storyboard_dir.glob("*.json") if storyboard_dir.exists() else []:
        if path.name.endswith(".meta.json"):
            continue
        artifact = read_json(path, {})
        blocks = artifact.get("video_blocks") if isinstance(artifact, dict) else None
        episode_id = path.stem.split("_", 1)[0]
        episode_panel_counts[episode_id] = episode_panel_counts.get(episode_id, 0) + (len(blocks) if isinstance(blocks, list) else 0)

    formal_panels_dir = base / "artifacts" / "episode_panels"
    for path in formal_panels_dir.glob("*.json") if formal_panels_dir.exists() else []:
        document = read_json(path, {})
        panels = document.get("panels") if isinstance(document, dict) else None
        if isinstance(panels, list):
            episode_panel_counts[path.stem] = len(panels)

    shot_count = sum(episode_panel_counts.values())

    return {
        "episodeCount": len(episode_files),
        "assetCount": len(asset_ids),
        "shotCount": shot_count,
        "totalCharacters": total_characters,
        "episodePanelCounts": episode_panel_counts,
    }


def read_project(root_path: Path, project_id: str, include_script: bool) -> StoryboardProject:
    for project in list_projects(root_path):
        if project.projectId == project_id:
            full = read_project_by_folder(root_path, project.folderName or project.name, include_script)
            if full:
                return full
    raise FileNotFoundError("Project not found")


def delete_project(root_path: Path, project_id: str) -> None:
    project = read_project(root_path, project_id, include_script=False)
    base = project_dir(root_path, project)
    import shutil

    shutil.rmtree(base, ignore_errors=True)


def split_data_url(data_url: str) -> tuple[str, str]:
    if "," not in data_url:
        raise ValueError("Invalid image data")
    header, encoded = data_url.split(",", 1)
    if not header.startswith("data:image/"):
        raise ValueError("Only image data URLs are supported")
    return header, encoded


def suffix_from_data_url(header: str) -> str:
    mime = header.split(";", 1)[0].replace("data:", "")
    return {
        "image/jpeg": ".jpg",
        "image/jpg": ".jpg",
        "image/png": ".png",
        "image/webp": ".webp",
        "image/gif": ".gif",
    }.get(mime, ".png")


def store_project_cover(root_path: Path, project_id: str, filename: str, data_url: str) -> StoryboardProject:
    project = read_project(root_path, project_id, include_script=False)
    base = project_dir(root_path, project)
    header, encoded = split_data_url(data_url)
    suffix = Path(filename).suffix.lower() or suffix_from_data_url(header)
    target = base / "assets" / "project" / f"cover_{secrets.token_hex(4)}{suffix}"
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        target.write_bytes(base64.b64decode(encoded))
    except (binascii.Error, ValueError) as exc:
        raise ValueError("Invalid image data") from exc
    project.coverImage = project_cover_url(project_id, target.name)
    return write_project(root_path, project)


def project_cover_url(project_id: str, filename: str) -> str:
    return f"/api/projects/{project_id}/cover/{filename}"


def get_project_cover_path(root_path: Path, project_id: str, filename: str) -> Path:
    project = read_project(root_path, project_id, include_script=False)
    base = project_dir(root_path, project)
    target = (base / "assets" / "project" / Path(filename).name).resolve()
    allowed_root = (base / "assets" / "project").resolve()
    if allowed_root not in target.parents:
        raise ValueError("Invalid cover path")
    if not target.exists():
        raise FileNotFoundError("Cover not found")
    return target
