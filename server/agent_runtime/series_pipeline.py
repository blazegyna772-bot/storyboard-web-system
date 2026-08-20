from __future__ import annotations

import hashlib
import importlib.util
import json
import re
from pathlib import Path
from typing import Any

import yaml
from jsonschema import Draft202012Validator

from server.storage.json_io import read_json, write_json


APP_ROOT = Path(__file__).resolve().parents[2]
PRODUCTION_ROOT = APP_ROOT / "production-system"
SERIES_ARTIFACT_ROOT = Path("artifacts/series")

SERIES_STAGE_ORDER = (
    "series-screenplay",
    "series-direction",
    "series-art",
    "series-assets",
    "series-continuity",
)

SERIES_STAGE_CONFIG: dict[str, dict[str, Any]] = {
    "series-screenplay": {
        "label": "全集剧本分析",
        "agent": "screenplay-analyst.yaml",
        "agent_mode": "series-analysis",
        "skill": "screenplay-analysis",
        "schema": "screenplay-analysis-current.schema.json",
        "artifact": "screenplay-analysis.json",
        "required_artifacts": [],
        "gate_artifacts": [],
        "style_manifest": "",
    },
    "series-direction": {
        "label": "导演定调",
        "agent": "director.yaml",
        "agent_mode": "project-direction",
        "skill": "project-direction",
        "schema": "project-direction-current.schema.json",
        "artifact": "project-direction.json",
        "required_artifacts": ["screenplay-analysis"],
        "gate_artifacts": ["screenplay-analysis"],
        "style_manifest": "",
    },
    "series-art": {
        "label": "美术定调",
        "agent": "art-director.yaml",
        "agent_mode": "project-art-direction",
        "skill": "project-art-direction",
        "schema": "project-art-direction-current.schema.json",
        "artifact": "project-art-direction.json",
        "required_artifacts": ["screenplay-analysis"],
        "gate_artifacts": ["screenplay-analysis"],
        "style_manifest": "",
    },
    "series-assets": {
        "label": "全集资产",
        "agent": "art-director.yaml",
        "agent_mode": "asset-extraction",
        "skill": "asset-extraction",
        "schema": "asset-extraction-candidate.schema.json",
        "artifact": "asset-catalog.json",
        "required_artifacts": ["screenplay-analysis", "project-art-direction"],
        "gate_artifacts": ["screenplay-analysis", "project-art-direction"],
        "style_manifest": "",
        "extra_contracts": ["extraction-rules.md"],
    },
    "series-continuity": {
        "label": "场记顺场表",
        "agent": "script-supervisor.yaml",
        "agent_mode": "series-continuity",
        "skill": "series-continuity",
        "schema": "series-continuity-candidate.schema.json",
        "artifact": "continuity-sheet.json",
        "required_artifacts": ["asset-catalog"],
        "gate_artifacts": ["asset-catalog"],
        "style_manifest": "",
        "extra_contracts": ["continuity-rules.md", "update-rules.md", "backend-consumption-contract.md"],
    },
}

ARTIFACT_FILES = {
    "screenplay-analysis": "screenplay-analysis.json",
    "project-direction": "project-direction.json",
    "project-art-direction": "project-art-direction.json",
    "asset-catalog": "asset-catalog.json",
    "continuity-sheet": "continuity-sheet.json",
}


def stage_config(stage: str) -> dict[str, Any]:
    try:
        return SERIES_STAGE_CONFIG[stage]
    except KeyError as exc:
        raise ValueError(f"不支持的全集阶段：{stage}") from exc


def stage_agent_definition(stage: str) -> dict[str, Any]:
    config = stage_config(stage)
    path = PRODUCTION_ROOT / "agents" / str(config["agent"])
    value = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"岗位定义格式无效：{path.name}")
    mode_name = str(config["agent_mode"])
    mode = (value.get("modes") or {}).get(mode_name)
    if not isinstance(mode, dict):
        raise ValueError(f"岗位 {path.name} 缺少模式：{mode_name}")
    return {"path": path, "definition": value, "modeName": mode_name, "mode": mode}


def artifact_path(base: Path, artifact_name: str) -> Path:
    return base / SERIES_ARTIFACT_ROOT / ARTIFACT_FILES[artifact_name]


def stage_artifact_path(base: Path, stage: str) -> Path:
    return base / SERIES_ARTIFACT_ROOT / str(stage_config(stage)["artifact"])


def stage_meta_path(base: Path, stage: str) -> Path:
    return stage_artifact_path(base, stage).with_suffix(".meta.json")


def stage_schema(stage: str, run_mode: str = "initial") -> dict[str, Any]:
    config = stage_config(stage)
    schema_name = str(config["schema"])
    if run_mode == "incremental" and stage == "series-screenplay":
        schema_name = "screenplay-analysis-update.schema.json"
    path = PRODUCTION_ROOT / "skills" / str(config["skill"]) / "references" / schema_name
    root = json.loads(path.read_text(encoding="utf-8"))
    return _dereference_schema(root, root, path)


def _dereference_schema(value: Any, root: dict[str, Any], source_path: Path) -> Any:
    if isinstance(value, list):
        return [_dereference_schema(item, root, source_path) for item in value]
    if not isinstance(value, dict):
        return value
    reference = value.get("$ref")
    if reference:
        external, _, pointer = str(reference).partition("#")
        target_root = root
        target_path = source_path
        if external:
            filename = Path(external).name
            matches = list((PRODUCTION_ROOT / "skills").glob(f"*/references/{filename}"))
            if not matches:
                raise ValueError(f"无法解析 Schema 引用：{reference}")
            target_path = matches[0]
            target_root = json.loads(target_path.read_text(encoding="utf-8"))
        target: Any = target_root
        if pointer:
            for part in pointer.lstrip("/").split("/"):
                target = target[part.replace("~1", "/").replace("~0", "~")]
        resolved = _dereference_schema(target, target_root, target_path)
        siblings = {key: item for key, item in value.items() if key != "$ref"}
        return {**resolved, **_dereference_schema(siblings, root, source_path)} if siblings else resolved
    return {key: _dereference_schema(item, root, source_path) for key, item in value.items()}


def validate_stage_output(
    value: Any,
    stage: str,
    base: Path,
    run_mode: str = "initial",
    task_episode_ids: list[str] | None = None,
) -> list[str]:
    validator = Draft202012Validator(stage_schema(stage, run_mode))
    errors = [
        f"{'.'.join(str(part) for part in error.absolute_path) or '$'}：{error.message}"
        for error in sorted(validator.iter_errors(value), key=lambda item: list(item.absolute_path))
    ]
    if errors or not isinstance(value, dict):
        return errors
    project = read_json(base / "project.json", {})
    if stage not in {"series-screenplay", "series-direction", "series-art"} and str(value.get("project_id") or "") != str(project.get("projectId") or ""):
        errors.append("project_id 与当前锁定项目不一致。")
    episode_ids = [path.stem.upper() for path in episode_paths(base)]
    expected_ids = [str(value).upper() for value in (task_episode_ids or episode_ids)]
    if stage == "series-screenplay":
        output_ids = [str(row.get("episode_id") or "").upper() for row in value.get("episode_summaries") or []]
        if output_ids != expected_ids:
            errors.append("分集梗概必须按顺序且不重不漏地覆盖锁定剧本。")
        arc_episode_ids = [str(ep).upper() for row in value.get("story_arcs") or [] for ep in row.get("episode_ids") or []]
        if arc_episode_ids != episode_ids:
            errors.append("剧情篇章必须按顺序且不重不漏地覆盖当前全部剧本。")
        errors.extend(validate_screenplay_candidate_semantics(value, base, run_mode))
    if stage == "series-direction":
        errors.extend(validate_direction_candidate_references(value, base))
    if stage == "series-assets":
        coverage = [str(item).upper() for item in value.get("source_context", {}).get("current_coverage") or []]
        if coverage != expected_ids:
            errors.append("资产候选的 current_coverage 必须覆盖本次任务分集。")
        errors.extend(validate_asset_candidate_semantics(value, base))
    if stage == "series-continuity":
        errors.extend(validate_continuity_candidate_semantics(value, base))
    return errors


def validate_screenplay_candidate_semantics(value: dict[str, Any], base: Path, run_mode: str) -> list[str]:
    errors: list[str] = []
    names = [str(row.get("name") or "").strip() for row in (value.get("series_analysis") or {}).get("characters") or []]
    if len(names) != len(set(names)):
        errors.append("主要人物姓名不能重复。")
    if run_mode == "incremental" and not stage_artifact_path(base, "series-screenplay").is_file():
        errors.append("补充剧本分析缺少当前正式分析。")
    return errors


def validate_direction_candidate_references(value: dict[str, Any], base: Path) -> list[str]:
    """Validate only references the App can determine exactly."""
    analysis = read_json(artifact_path(base, "screenplay-analysis"), {})
    series_analysis = analysis.get("series_analysis") if isinstance(analysis, dict) else {}
    known_characters = {
        str(row.get("name") or "").strip()
        for row in (series_analysis or {}).get("characters") or []
        if isinstance(row, dict) and str(row.get("name") or "").strip()
    }
    known_episodes = {
        str(row.get("episode_id") or "").upper()
        for row in analysis.get("episode_summaries") or []
        if isinstance(row, dict) and str(row.get("episode_id") or "").strip()
    }
    errors: list[str] = []
    for index, row in enumerate(value.get("performance_guidance") or []):
        unknown_characters = [name for name in row.get("characters") or [] if str(name).strip() not in known_characters]
        unknown_episodes = [episode_id for episode_id in row.get("episode_ids") or [] if str(episode_id).upper() not in known_episodes]
        if unknown_characters:
            errors.append(f"performance_guidance[{index}].characters 引用了剧本分析中不存在的人物：{'、'.join(unknown_characters)}。")
        if unknown_episodes:
            errors.append(f"performance_guidance[{index}].episode_ids 引用了剧本分析中不存在的分集：{'、'.join(unknown_episodes)}。")
    return errors


def screenplay_source_refs(value: Any) -> list[str]:
    refs: list[str] = []
    if isinstance(value, dict):
        source_ref = value.get("source_ref")
        if isinstance(source_ref, str) and source_ref and source_ref not in refs:
            refs.append(source_ref)
        for child in value.values():
            for ref in screenplay_source_refs(child):
                if ref not in refs:
                    refs.append(ref)
    elif isinstance(value, list):
        for child in value:
            for ref in screenplay_source_refs(child):
                if ref not in refs:
                    refs.append(ref)
    return refs


def formal_episode_ids(base: Path, stage: str) -> list[str]:
    current = read_json(stage_artifact_path(base, stage), {})
    if not isinstance(current, dict):
        return []
    if stage == "series-screenplay":
        return [
            str(row.get("episode_id") or "").upper()
            for row in current.get("episode_summaries") or []
            if str(row.get("episode_id") or "").strip()
        ]
    if stage == "series-art":
        result: list[str] = []
        for snapshot in current.get("source_history") or []:
            for episode_id in snapshot.get("episode_ids") or []:
                normalized = str(episode_id).upper()
                if normalized and normalized not in result:
                    result.append(normalized)
        return result
    if stage == "series-assets":
        result = []
        for snapshot in current.get("source_history") or []:
            for episode_id in snapshot.get("episode_ids") or []:
                normalized = str(episode_id).upper()
                if normalized and normalized not in result:
                    result.append(normalized)
        return result
    if stage == "series-continuity":
        return list(dict.fromkeys(str(row.get("episode_id") or "").upper() for row in current.get("scenes") or []))
    return []


def resolve_run_scope(base: Path, stage: str) -> dict[str, Any]:
    all_ids = [path.stem.upper() for path in episode_paths(base)]
    if stage in {"series-direction", "series-art"}:
        mode = "formal_revision" if stage_artifact_path(base, stage).is_file() else "initial"
        return {"mode": mode, "priorEpisodeIds": [], "taskEpisodeIds": all_ids}
    prior_ids = formal_episode_ids(base, stage)
    current_ids = [episode_id for episode_id in all_ids if episode_id not in set(prior_ids)]
    if not stage_artifact_path(base, stage).is_file():
        return {"mode": "initial", "priorEpisodeIds": [], "taskEpisodeIds": all_ids}
    if not prior_ids:
        return {"mode": "formal_revision", "priorEpisodeIds": [], "taskEpisodeIds": all_ids}
    if current_ids:
        return {"mode": "incremental", "priorEpisodeIds": prior_ids, "taskEpisodeIds": current_ids}
    return {"mode": "formal_revision", "priorEpisodeIds": prior_ids, "taskEpisodeIds": all_ids}


def validate_asset_candidate_semantics(value: dict[str, Any], base: Path) -> list[str]:
    errors: list[str] = []
    source_context = value.get("source_context") or {}
    prior_coverage = [str(item) for item in source_context.get("prior_coverage") or []]
    current_coverage = [str(item) for item in source_context.get("current_coverage") or []]
    formal_revision = bool(prior_coverage) and prior_coverage == current_coverage
    existing = read_json(artifact_path(base, "asset-catalog"), {})
    known_assets: dict[str, str] = {}
    known_versions: set[str] = set()
    for group in ("characters", "scenes", "props"):
        for asset in (existing.get("assets") or {}).get(group, []) if isinstance(existing, dict) else []:
            asset_id = str(asset.get("asset_id") or "")
            if asset_id:
                known_assets[asset_id] = group
            known_versions.update(str(row.get("version_id") or "") for row in asset.get("versions") or [])
    new_asset_ids: set[str] = set()
    new_version_ids: set[str] = set()
    for group in ("characters", "scenes", "props"):
        for change in (value.get("changes") or {}).get(group, []):
            action = str(change.get("action") or "")
            if action == "create_asset":
                asset = change.get("asset") or {}
                asset_id = str(asset.get("asset_id") or "")
                replaces_existing = formal_revision and known_assets.get(asset_id) == group
                if (asset_id in known_assets and not replaces_existing) or asset_id in new_asset_ids:
                    errors.append(f"资产 ID 重复：{asset_id}。")
                new_asset_ids.add(asset_id)
                for version in asset.get("versions") or []:
                    version_id = str(version.get("version_id") or "")
                    replaces_version = replaces_existing and version_id in known_versions
                    if (version_id in known_versions and not replaces_version) or version_id in new_version_ids:
                        errors.append(f"资产版本 ID 重复：{version_id}。")
                    new_version_ids.add(version_id)
            else:
                target_id = str(change.get("target_asset_id") or "")
                if known_assets.get(target_id) != group:
                    errors.append(f"{action} 引用了不存在或类别错误的资产：{target_id}。")
                if action == "create_version":
                    version_id = str((change.get("version") or {}).get("version_id") or "")
                    if version_id in known_versions or version_id in new_version_ids:
                        errors.append(f"资产版本 ID 重复：{version_id}。")
                    new_version_ids.add(version_id)
    errors.extend(validate_asset_source_references(value, base))
    return errors


def validate_asset_source_references(value: dict[str, Any], base: Path) -> list[str]:
    """Validate only source locations that can be resolved exactly by the App."""
    errors: list[str] = []
    known_episodes = {path.stem.upper(): path for path in episode_paths(base)}
    known_scenes = {
        row["scene_id"]: row
        for row in normalized_scene_manifest(base)
    }

    def validate_location(location: Any, label: str) -> None:
        if not isinstance(location, dict):
            return
        source_ref = str(location.get("source_ref") or "").replace("\\", "/")
        relative = Path(source_ref)
        if not source_ref or relative.is_absolute() or ".." in relative.parts:
            errors.append(f"{label} 的 source_ref 不是有效的项目内相对路径。")
            return
        target = (base / relative).resolve()
        try:
            target.relative_to(base.resolve())
        except ValueError:
            errors.append(f"{label} 的 source_ref 超出项目目录。")
            return
        if not target.is_file():
            errors.append(f"{label} 引用了不存在的来源文件：{source_ref}。")
        episode_id = str(location.get("episode_id") or "").upper()
        scene_id = str(location.get("scene_id") or "").upper()
        if episode_id and episode_id not in known_episodes:
            errors.append(f"{label} 引用了不存在的分集：{episode_id}。")
        if source_ref.startswith("artifacts/script_check/episodes/"):
            source_episode_id = relative.stem.upper()
            if episode_id and episode_id != source_episode_id:
                errors.append(f"{label} 的 episode_id 与来源文件不一致。")
        if scene_id:
            scene = known_scenes.get(scene_id)
            if scene is None:
                errors.append(f"{label} 引用了不存在的规范场次：{scene_id}。")
            elif episode_id and scene["episode_id"] != episode_id:
                errors.append(f"{label} 的 scene_id 与 episode_id 不一致。")

    for group in ("characters", "scenes", "props"):
        for change_index, change in enumerate((value.get("changes") or {}).get(group) or []):
            action = str(change.get("action") or "")
            subject = change.get("asset") if action == "create_asset" else change.get("version") if action == "create_version" else None
            prefix = f"{group}[{change_index}]"
            if isinstance(subject, dict):
                validate_location(subject.get("first_seen"), f"{prefix}.first_seen")
                for source_index, source in enumerate(subject.get("sources") or []):
                    validate_location((source or {}).get("location"), f"{prefix}.sources[{source_index}]")
                for version_index, version in enumerate(subject.get("versions") or []):
                    validate_location(version.get("first_seen"), f"{prefix}.versions[{version_index}].first_seen")
                    for source_index, source in enumerate(version.get("sources") or []):
                        validate_location((source or {}).get("location"), f"{prefix}.versions[{version_index}].sources[{source_index}]")
            for location_index, location in enumerate(change.get("source_locations") or []):
                validate_location(location, f"{prefix}.source_locations[{location_index}]")
    for conflict_index, conflict in enumerate(value.get("conflicts") or []):
        for location_index, location in enumerate(conflict.get("source_locations") or []):
            validate_location(location, f"conflicts[{conflict_index}].source_locations[{location_index}]")
    return errors


def validate_continuity_candidate_semantics(value: dict[str, Any], base: Path) -> list[str]:
    if not isinstance(value.get("source_context"), dict) or not isinstance(value.get("changes"), dict):
        return []
    errors: list[str] = []
    current_ids = [str(item).upper() for item in (value.get("source_context") or {}).get("current_coverage") or []]
    expected_rows = normalized_scene_manifest(base, current_ids)
    expected_ids = [row["scene_id"] for row in expected_rows]
    declared_ids = [str(item) for item in (value.get("source_context") or {}).get("expected_scene_ids") or []]
    if declared_ids != expected_ids:
        errors.append("顺场候选的 expected_scene_ids 与程序从锁定剧本生成的规范场次清单不一致。")
    scenes = [*(value.get("changes") or {}).get("append_scenes", []), *(value.get("changes") or {}).get("replace_scenes", [])]
    by_id = {str(row.get("scene_id") or ""): row for row in scenes}
    for expected in expected_rows:
        actual = by_id.get(expected["scene_id"])
        if actual is None:
            continue
        for key in ("episode_id", "scene_order", "source_ref", "script_unit_count"):
            if actual.get(key) != expected[key]:
                errors.append(f"{expected['scene_id']} 的 {key} 未原样使用程序锁定的规范场次数据。")
    module_path = PRODUCTION_ROOT / "skills" / "series-continuity" / "scripts" / "validate_contract.py"
    module = _load_module(module_path, "series_continuity_validator")
    catalog = read_json(artifact_path(base, "asset-catalog"), None)
    prior_sheet = read_json(artifact_path(base, "continuity-sheet"), None)
    try:
        module.semantic_validate("candidate", value, catalog, prior_sheet)
    except (KeyError, TypeError, ValueError) as exc:
        errors.append(f"顺场表业务校验失败：{exc}")
    return errors


def episode_paths(base: Path) -> list[Path]:
    def episode_key(path: Path) -> tuple[int, str]:
        match = re.search(r"(\d+)", path.stem)
        return (int(match.group(1)) if match else 10**9, path.name.upper())

    return sorted((base / "artifacts" / "script_check" / "episodes").glob("EP*.txt"), key=episode_key)


def normalize_story_arcs(story_arcs: list[dict[str, Any]], episode_ids: list[str]) -> list[dict[str, Any]]:
    canonical = [str(episode_id).upper() for episode_id in episode_ids]
    positions = {episode_id: index for index, episode_id in enumerate(canonical)}
    normalized: list[dict[str, Any]] = []
    for row in story_arcs:
        ids = [str(value).upper() for value in row.get("episode_ids") or []]
        ids.sort(key=lambda episode_id: (positions.get(episode_id, len(canonical)), episode_id))
        normalized.append({
            "title": str(row.get("title") or "").strip(),
            "episode_ids": ids,
            "synopsis": str(row.get("synopsis") or "").strip(),
        })
    normalized.sort(key=lambda row: min((positions.get(value, len(canonical)) for value in row["episode_ids"]), default=len(canonical)))
    for index, row in enumerate(normalized, start=1):
        row["arc_id"] = f"ARC{index:02d}"
    return normalized


def normalized_scene_manifest(base: Path, episode_ids: list[str] | None = None) -> list[dict[str, Any]]:
    selected = set(str(value).upper() for value in (episode_ids or []))
    rows: list[dict[str, Any]] = []
    scene_order = 0
    header_re = re.compile(r"^\s*(\d+)-(\d+)\s+【(内|外)\s+(.+)\s+(日|夜)】\s*$")
    for path in episode_paths(base):
        episode_id = path.stem.upper()
        text = path.read_text(encoding="utf-8", errors="replace")
        episode_number = int(re.sub(r"\D", "", episode_id))
        lines = text.splitlines()
        matches: list[tuple[int, re.Match[str]]] = []
        suspicious: list[int] = []
        for line_number, line in enumerate(lines):
            match = header_re.fullmatch(line)
            if match:
                matches.append((line_number, match))
            elif re.match(r"^\s*\d+\s*[-－—]\s*\d+", line):
                suspicious.append(line_number + 1)
        if suspicious:
            raise ValueError(f"{episode_id} 存在未按正式格式解析的疑似场次标题：第 {', '.join(map(str, suspicious))} 行。")
        if not matches:
            raise ValueError(f"{episode_id} 没有可解析的正式场次标题。")
        local_numbers = [int(match.group(2)) for _, match in matches]
        if any(int(match.group(1)) != episode_number for _, match in matches):
            raise ValueError(f"{episode_id} 的场次标题集号与文件集号不一致。")
        if local_numbers != list(range(1, len(local_numbers) + 1)):
            raise ValueError(f"{episode_id} 的场号必须从 1 开始连续且不重复。")
        for index, (line_number, match) in enumerate(matches):
            scene_order += 1
            if selected and episode_id not in selected:
                continue
            end_line = matches[index + 1][0] if index + 1 < len(matches) else len(lines)
            units = [line.strip() for line in lines[line_number + 1:end_line] if line.strip()]
            rows.append({
                "scene_id": f"{episode_id}-SC{int(match.group(2)):02d}",
                "episode_id": episode_id,
                "scene_order": scene_order,
                "scene_title": f"{match.group(1)}-{match.group(2)} 【{match.group(3)} {match.group(4).strip()} {match.group(5)}】",
                "source_ref": f"artifacts/script_check/episodes/{path.name}",
                "script_unit_count": max(1, len(units)),
            })
    return rows


def source_manifest_digest(base: Path) -> str:
    rows = {path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in episode_paths(base)}
    return hashlib.sha256(json.dumps(rows, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def resolve_stage_sources(base: Path, stage: str, task_episode_ids: list[str] | None = None) -> list[Path]:
    config = stage_config(stage)
    scripts = episode_paths(base)
    if not scripts:
        raise ValueError("当前项目还没有可供全集分析的分集剧本。")
    missing = [name for name in config["gate_artifacts"] if not artifact_path(base, name).is_file()]
    if missing:
        labels = "、".join(ARTIFACT_FILES[name] for name in missing)
        raise ValueError(f"当前阶段缺少已确认的前置产物：{labels}")
    digest = source_manifest_digest(base)
    coverage_bound_artifacts = {"screenplay-analysis", "asset-catalog", "continuity-sheet"}
    stale = [
        name for name in config["gate_artifacts"]
        if name in coverage_bound_artifacts
        if stage_meta_path(base, next(stage_name for stage_name, row in SERIES_STAGE_CONFIG.items() if row["artifact"] == ARTIFACT_FILES[name])).is_file()
        and read_json(stage_meta_path(base, next(stage_name for stage_name, row in SERIES_STAGE_CONFIG.items() if row["artifact"] == ARTIFACT_FILES[name])), {}).get("sourceManifestDigest") != digest
    ]
    if stale:
        labels = "、".join(ARTIFACT_FILES[name] for name in stale)
        raise ValueError(f"前置产物尚未继承本次新增剧本，请先更新并确认：{labels}")
    if stage in {"series-direction", "series-art"}:
        if stage == "series-art":
            project = read_json(base / "project.json", {})
            if not str((project.get("options") or {}).get("visualStandard") or ""):
                raise ValueError("请先在项目设置中选择项目视觉制式。")
            candidates = [base / "project.json", artifact_path(base, "screenplay-analysis")]
        else:
            candidates = [artifact_path(base, "screenplay-analysis")]
        current = stage_artifact_path(base, stage)
        if current.is_file():
            candidates.append(current)
        return candidates
    if stage == "series-screenplay":
        selected = set(str(value).upper() for value in (task_episode_ids or []))
        task_scripts = [path for path in scripts if not selected or path.stem.upper() in selected]
        current = stage_artifact_path(base, stage)
        return [*task_scripts, *([current] if current.is_file() else [])]
    if stage == "series-assets":
        project = read_json(base / "project.json", {})
        if not str((project.get("options") or {}).get("visualStandard") or ""):
            raise ValueError("请先在项目设置中选择项目视觉制式。")
    selected = set(str(value).upper() for value in (task_episode_ids or []))
    task_scripts = [path for path in scripts if not selected or path.stem.upper() in selected]
    candidates = [base / "project.json", *task_scripts]
    candidates.extend(artifact_path(base, name) for name in config["required_artifacts"])
    current = stage_artifact_path(base, stage)
    if current.is_file() and current not in candidates:
        candidates.append(current)
    return [path for path in candidates if path.is_file()]


def contract_payload(stage: str) -> str:
    config = stage_config(stage)
    skill_root = PRODUCTION_ROOT / "skills" / str(config["skill"])
    files = [
        skill_root / "SKILL.md",
        skill_root / "references" / "task-contract.md",
        skill_root / "references" / "output-contract.md",
        skill_root / "references" / "field-writing-guide.md",
    ]
    files.extend(skill_root / "references" / str(name) for name in config.get("extra_contracts") or [])
    sections = []
    for path in files:
        if path.is_file():
            sections.append(f"## {path.name}\n\n{path.read_text(encoding='utf-8')}")
    manifest_name = str(config.get("style_manifest") or "")
    if manifest_name:
        manifest_path = PRODUCTION_ROOT / "style-library" / manifest_name
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        sections.append(f"## 公共风格库 {manifest_name}\n\n```json\n{json.dumps(manifest, ensure_ascii=False, indent=2)}\n```")
        for package in manifest.get("packages") or []:
            package_path = PRODUCTION_ROOT / "style-library" / str(package.get("path") or "")
            if package_path.is_file():
                sections.append(f"### {package.get('name')}（{package.get('package_id')}）\n\n{package_path.read_text(encoding='utf-8')}")
    return "\n\n".join(sections)


def materialize_stage(base: Path, stage: str, candidate_path: Path, run_id: str, confirmed_at: str) -> Path:
    candidate = read_json(candidate_path, None)
    if not isinstance(candidate, dict):
        raise ValueError("候选产物不存在或格式无效。")
    target = stage_artifact_path(base, stage)
    if stage == "series-screenplay":
        if candidate.get("artifact_type") == "incremental_candidate":
            write_json(target, materialize_series_update(stage, read_json(target, None), candidate))
        else:
            write_json(target, {key: value for key, value in candidate.items() if key != "artifact_type"})
    elif stage == "series-direction":
        write_json(target, candidate)
    elif stage == "series-art":
        write_json(target, candidate)
    elif stage == "series-assets":
        write_json(target, materialize_asset_catalog(candidate, read_json(target, None), candidate_path.relative_to(base).as_posix(), confirmed_at))
    elif stage == "series-continuity":
        module_path = PRODUCTION_ROOT / "skills" / "series-continuity" / "scripts" / "materialize_candidate.py"
        module = _load_module(module_path, "series_continuity_materializer")
        existing = read_json(target, None)
        result = module.materialize(candidate, existing, candidate_path.as_posix(), "本机用户", confirmed_at)
        write_json(target, result)
    meta_path = stage_meta_path(base, stage)
    previous_meta = read_json(meta_path, {})
    previous_history = previous_meta.get("revisionHistory") if isinstance(previous_meta.get("revisionHistory"), list) else []
    if target.is_file() and previous_meta.get("runId") and previous_meta.get("runId") != run_id:
        previous_history.append({
            "runId": previous_meta.get("runId"),
            "confirmedAt": previous_meta.get("confirmedAt", ""),
            "candidateRef": previous_meta.get("candidateRef", ""),
        })
    write_json(meta_path, {
        **previous_meta,
        "schemaVersion": "series-artifact-meta/v1",
        "stage": stage,
        "runId": run_id,
        "revision": len(previous_history),
        "revisionHistory": previous_history[-100:],
        "confirmedAt": confirmed_at,
        "sourceManifestDigest": source_manifest_digest(base),
        "sourceArtifactDigests": {
            name: hashlib.sha256(artifact_path(base, name).read_bytes()).hexdigest()
            for name in stage_config(stage).get("required_artifacts") or []
            if artifact_path(base, name).is_file()
        },
        "candidateRef": candidate_path.relative_to(base).as_posix(),
    })
    return target


def materialize_series_update(stage: str, current: dict[str, Any] | None, update: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(current, dict):
        raise ValueError("增量更新缺少当前正式产物。")
    result = json.loads(json.dumps(current, ensure_ascii=False))
    if stage == "series-screenplay":
        summaries = {str(row.get("episode_id") or "").upper(): row for row in result.get("episode_summaries") or []}
        for row in update.get("episode_summaries") or []:
            summaries[str(row.get("episode_id") or "").upper()] = json.loads(json.dumps(row, ensure_ascii=False))
        return {
            "schema_version": "series-screenplay-analysis/v2",
            "series_analysis": json.loads(json.dumps(update["series_analysis"], ensure_ascii=False)),
            "episode_summaries": list(summaries.values()),
            "story_arcs": json.loads(json.dumps(update["story_arcs"], ensure_ascii=False)),
        }
    return result


def apply_package_updates(current: list[dict[str, Any]], updates: list[dict[str, Any]]) -> list[dict[str, Any]]:
    packages = {str(row.get("package_id") or ""): row for row in current}
    for change in updates:
        package = json.loads(json.dumps(change["proposed_package"], ensure_ascii=False))
        packages[str(package["package_id"])] = package
    return list(packages.values())


def materialize_asset_catalog(candidate: dict[str, Any], existing: dict[str, Any] | None, candidate_ref: str, confirmed_at: str) -> dict[str, Any]:
    mode = str(candidate.get("mode") or "initial")
    if mode == "incremental" and not existing:
        raise ValueError("增量资产候选缺少已有正式资产目录。")
    result = json.loads(json.dumps(existing, ensure_ascii=False)) if existing else {
        "schema_version": "0.1",
        "project_id": candidate["project_id"],
        "source_history": [],
        "assets": {"characters": [], "scenes": [], "props": []},
        "confirmation": {"status": "confirmed", "confirmed_by": "本机用户", "confirmed_at": confirmed_at},
    }
    source = candidate["source_context"]
    prior_coverage = [str(item) for item in source.get("prior_coverage") or []]
    current_coverage = [str(item) for item in source.get("current_coverage") or []]
    formal_revision = bool(prior_coverage) and prior_coverage == current_coverage
    result["source_history"].append({
        "episode_ids": source["current_coverage"],
        "screenplay_files": source["screenplay_files"],
        "applied_candidate_ref": candidate_ref,
    })
    for kind in ("characters", "scenes", "props"):
        rows = result["assets"][kind]
        for change in candidate["changes"][kind]:
            action = change["action"]
            if action == "create_asset":
                asset = change["asset"]
                existing_index = next((index for index, row in enumerate(rows) if row["asset_id"] == asset["asset_id"]), None)
                if existing_index is not None and not formal_revision:
                    raise ValueError(f"资产 ID 已存在：{asset['asset_id']}")
                if existing_index is None:
                    rows.append(asset)
                else:
                    rows[existing_index] = asset
                continue
            target = next((row for row in rows if row["asset_id"] == change["target_asset_id"]), None)
            if target is None:
                raise ValueError(f"资产候选引用了不存在的资产：{change['target_asset_id']}")
            if action == "add_aliases":
                target["aliases"] = list(dict.fromkeys([*target.get("aliases", []), *change["aliases"]]))
            elif action == "create_version":
                version = change["version"]
                if any(row["version_id"] == version["version_id"] for row in target.get("versions", [])):
                    raise ValueError(f"资产版本 ID 已存在：{version['version_id']}")
                target.setdefault("versions", []).append(version)
    result["confirmation"] = {"status": "confirmed", "confirmed_by": "本机用户", "confirmed_at": confirmed_at}
    return result


def continuity_default_state(asset_id: str) -> dict[str, Any]:
    if asset_id.startswith("CHAR-"):
        return {"intrinsic_state": "", "location": ""}
    if asset_id.startswith("PROP-"):
        return {"intrinsic_state": "", "holder_asset_id": None, "location": ""}
    return {"intrinsic_state": ""}


def compile_continuity_view(sheet: dict[str, Any]) -> dict[str, Any]:
    """Replay sparse formal facts into a complete read-only scene view."""
    states: dict[str, dict[str, Any]] = {}

    compiled_scenes: list[dict[str, Any]] = []
    for scene in sorted(sheet.get("scenes") or [], key=lambda row: int(row.get("scene_order") or 0)):
        # Capture start state before events mutate the carried state.
        def compile_scene_usage(usage: dict[str, Any]) -> dict[str, Any]:
            asset_id = str(usage.get("asset_id") or "")
            start_state = json.loads(json.dumps(states.get(asset_id, continuity_default_state(asset_id)), ensure_ascii=False))
            legacy_state = usage.get("start_state")
            if isinstance(legacy_state, dict):
                start_state.update(json.loads(json.dumps(legacy_state, ensure_ascii=False)))
            anchor = usage.get("state_anchor")
            delta = anchor.get("state_delta") if isinstance(anchor, dict) else None
            if isinstance(delta, dict):
                start_state.update(json.loads(json.dumps(delta, ensure_ascii=False)))
            events = json.loads(json.dumps(usage.get("events") or [], ensure_ascii=False))
            end_state = json.loads(json.dumps(start_state, ensure_ascii=False))
            for event in events:
                if event.get("event_type") == "state_change" and isinstance(event.get("state_delta"), dict):
                    end_state.update(event["state_delta"])
            states[asset_id] = end_state
            return {
                "asset_id": asset_id,
                "start_version_id": str(usage.get("version_id") or usage.get("start_version_id") or ""),
                "start_state": start_state,
                "events": events,
            }

        compiled_scenes.append({
            "scene_id": scene.get("scene_id"),
            "episode_id": scene.get("episode_id"),
            "scene_order": scene.get("scene_order"),
            "scene_title": scene.get("scene_title"),
            "script_unit_count": scene.get("script_unit_count"),
            "scene_setting": compile_scene_usage(scene.get("scene_setting") or {}),
            "characters": [compile_scene_usage(row) for row in scene.get("characters") or []],
            "props": [compile_scene_usage(row) for row in scene.get("props") or []],
        })
    return {
        "schema_version": sheet.get("schema_version", "0.1"),
        "project_id": sheet.get("project_id", ""),
        "scenes": compiled_scenes,
    }


def build_series_state(base: Path, runs: list[dict[str, Any]]) -> dict[str, Any]:
    digest = source_manifest_digest(base) if episode_paths(base) else ""
    screenplay_analysis = read_json(artifact_path(base, "screenplay-analysis"), {})
    asset_catalog = read_json(artifact_path(base, "asset-catalog"), {})
    continuity_sheet = read_json(artifact_path(base, "continuity-sheet"), {})
    chapters = screenplay_analysis.get("story_arcs") if isinstance(screenplay_analysis, dict) else None
    catalog_assets = asset_catalog.get("assets") if isinstance(asset_catalog, dict) else None
    scenes = continuity_sheet.get("scenes") if isinstance(continuity_sheet, dict) else None
    formal_asset_count = 0
    if isinstance(catalog_assets, dict):
        formal_asset_count = sum(
            len(catalog_assets.get(kind) or [])
            for kind in ("characters", "scenes", "props")
            if isinstance(catalog_assets.get(kind) or [], list)
        )
    stages: dict[str, Any] = {}
    for stage in SERIES_STAGE_ORDER:
        stage_runs = [row for row in runs if row.get("stage") == stage]
        latest = stage_runs[0] if stage_runs else None
        target = stage_artifact_path(base, stage)
        meta = read_json(stage_meta_path(base, stage), {})
        formal = target.is_file()
        try:
            resolve_stage_sources(base, stage)
            ready_now = True
        except ValueError:
            ready_now = False
        if formal:
            dependencies = meta.get("sourceArtifactDigests") if isinstance(meta.get("sourceArtifactDigests"), dict) else {}
            dependency_changed = bool(dependencies) and any(
                artifact_path(base, name).is_file()
                and dependencies.get(name) != hashlib.sha256(artifact_path(base, name).read_bytes()).hexdigest()
                for name in stage_config(stage).get("required_artifacts") or []
            )
            update_suggested = stage in {"series-direction", "series-art"} and dependency_changed
            if stage in {"series-direction", "series-art"}:
                needs_update = False
            else:
                needs_update = meta.get("sourceManifestDigest") != digest or dependency_changed
            status = "stale" if needs_update else "confirmed"
        elif not ready_now:
            update_suggested = False
            status = "not_ready"
        elif latest and latest.get("status") in {"queued", "running"}:
            update_suggested = False
            status = "running"
        elif latest and (latest.get("status") == "execution_failed" or latest.get("validationStatus") == "failed"):
            update_suggested = False
            status = "failed"
        elif latest and latest.get("status") == "completed" and latest.get("reviewStatus") != "confirmed":
            update_suggested = False
            status = "awaiting_review"
        else:
            update_suggested = False
            status = "ready"
        stages[stage] = {
            "status": status,
            "formal": formal,
            "artifactPath": target.relative_to(base).as_posix(),
            "confirmedAt": str(meta.get("confirmedAt") or ""),
            "latestRunId": str((latest or {}).get("runId") or ""),
            "updateSuggested": update_suggested,
        }
    episodes = episode_paths(base)
    return {
        "schemaVersion": "series-pipeline-state/v1",
        "source": {
            "episodeIds": [path.stem.upper() for path in episodes],
            "episodeCount": len(episodes),
            "characterCount": sum(len(path.read_text(encoding="utf-8", errors="replace")) for path in episodes),
            "manifestDigest": digest,
            "chapterCount": len(chapters) if isinstance(chapters, list) else 0,
            "sceneCount": len(scenes) if isinstance(scenes, list) else 0,
            "assetCount": formal_asset_count,
        },
        "stages": stages,
        "complete": all(stages[stage]["status"] == "confirmed" for stage in SERIES_STAGE_ORDER),
    }


def _load_module(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"无法加载生产脚本：{path.name}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module
