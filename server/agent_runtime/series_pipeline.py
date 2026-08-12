from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path
from typing import Any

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
        "role": "全集剧本分析师",
        "focus": "形成完整剧透式全剧梗概、创作定位、主要人物小传、融合式分集梗概和章节划分",
        "skill": "screenplay-analysis",
        "schema": "screenplay-analysis-current.schema.json",
        "artifact": "screenplay-analysis.json",
        "required_artifacts": [],
        "gate_artifacts": [],
        "style_manifest": "",
    },
    "series-direction": {
        "label": "导演定调",
        "role": "全集项目导演",
        "focus": "形成可供单集分镜直接继承的导演总指导，并选择一个合并导演方法与摄影语言的视听风格包",
        "skill": "project-direction",
        "schema": "project-direction-current.schema.json",
        "artifact": "project-direction.json",
        "required_artifacts": ["screenplay-analysis"],
        "gate_artifacts": ["screenplay-analysis"],
        "style_manifest": "manifest.json",
    },
    "series-art": {
        "label": "美术定调",
        "role": "全集项目美术指导",
        "focus": "形成项目美术总指导，并分别选择人物、场景、道具和故事板画面的可装配风格包",
        "skill": "project-art-direction",
        "schema": "project-art-direction-current.schema.json",
        "artifact": "project-art-direction.json",
        "required_artifacts": ["screenplay-analysis"],
        "gate_artifacts": ["screenplay-analysis", "project-direction"],
        "style_manifest": "art-manifest.json",
    },
    "series-assets": {
        "label": "全集资产",
        "role": "全集资产美术指导",
        "focus": "依次完成人物、场景、道具的身份归并、别名、稳定版本边界和生产设计，不处理逐场状态",
        "skill": "asset-extraction",
        "schema": "asset-extraction-candidate.schema.json",
        "artifact": "asset-catalog.json",
        "required_artifacts": ["screenplay-analysis", "project-art-direction"],
        "gate_artifacts": ["screenplay-analysis", "project-direction", "project-art-direction"],
        "style_manifest": "art-manifest.json",
    },
    "series-continuity": {
        "label": "场记顺场表",
        "role": "全集场记",
        "focus": "按场绑定正式资产与版本，记录入场状态和场内持续事件，形成唯一正式顺场表候选",
        "skill": "series-continuity",
        "schema": "series-continuity-candidate.schema.json",
        "artifact": "continuity-sheet.json",
        "required_artifacts": ["asset-catalog"],
        "gate_artifacts": ["asset-catalog"],
        "style_manifest": "",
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


def artifact_path(base: Path, artifact_name: str) -> Path:
    return base / SERIES_ARTIFACT_ROOT / ARTIFACT_FILES[artifact_name]


def stage_artifact_path(base: Path, stage: str) -> Path:
    return base / SERIES_ARTIFACT_ROOT / str(stage_config(stage)["artifact"])


def stage_meta_path(base: Path, stage: str) -> Path:
    return stage_artifact_path(base, stage).with_suffix(".meta.json")


def stage_schema(stage: str) -> dict[str, Any]:
    config = stage_config(stage)
    path = PRODUCTION_ROOT / "skills" / str(config["skill"]) / "references" / str(config["schema"])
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


def validate_stage_output(value: Any, stage: str, base: Path) -> list[str]:
    validator = Draft202012Validator(stage_schema(stage))
    errors = [
        f"{'.'.join(str(part) for part in error.absolute_path) or '$'}：{error.message}"
        for error in sorted(validator.iter_errors(value), key=lambda item: list(item.absolute_path))
    ]
    if errors or not isinstance(value, dict):
        return errors
    project = read_json(base / "project.json", {})
    if str(value.get("project_id") or "") != str(project.get("projectId") or ""):
        errors.append("project_id 与当前锁定项目不一致。")
    episode_ids = [path.stem.upper() for path in episode_paths(base)]
    if stage == "series-screenplay":
        output_ids = [str(row.get("episode_id") or "").upper() for row in value.get("episode_summaries") or []]
        if output_ids != episode_ids:
            errors.append("分集梗概必须按顺序且不重不漏地覆盖锁定剧本。")
        chapter_ids = [str(ep).upper() for row in value.get("chapters") or [] for ep in row.get("episode_ids") or []]
        if chapter_ids != episode_ids:
            errors.append("章节必须按顺序且不重不漏地覆盖锁定剧本。")
    if stage == "series-assets":
        coverage = [str(item).upper() for item in value.get("source_context", {}).get("current_coverage") or []]
        if coverage != episode_ids:
            errors.append("资产候选的 current_coverage 必须覆盖锁定的全部分集。")
    return errors


def episode_paths(base: Path) -> list[Path]:
    return sorted((base / "input" / "episodes").glob("EP*.txt"), key=lambda item: item.name)


def source_manifest_digest(base: Path) -> str:
    rows = {path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in episode_paths(base)}
    return hashlib.sha256(json.dumps(rows, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def resolve_stage_sources(base: Path, stage: str) -> list[Path]:
    config = stage_config(stage)
    scripts = episode_paths(base)
    if not scripts:
        raise ValueError("当前项目还没有可供全集分析的分集剧本。")
    missing = [name for name in config["gate_artifacts"] if not artifact_path(base, name).is_file()]
    if missing:
        labels = "、".join(ARTIFACT_FILES[name] for name in missing)
        raise ValueError(f"当前阶段缺少已确认的前置产物：{labels}")
    candidates = [base / "project.json", *scripts]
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


def render_review(stage: str, candidate_path: Path, output_path: Path, base: Path) -> str:
    config = stage_config(stage)
    script_path = PRODUCTION_ROOT / "skills" / str(config["skill"]) / "scripts" / "render_review_markdown.py"
    module = _load_module(script_path, f"series_review_{stage.replace('-', '_')}")
    candidate = read_json(candidate_path, {})
    if stage == "series-screenplay":
        lines = module.render_current(candidate)
    elif stage == "series-direction":
        manifest = read_json(PRODUCTION_ROOT / "style-library" / "manifest.json", {})
        lines = module.render_current(candidate, module.build_catalog(manifest, candidate))
    elif stage == "series-art":
        manifest = read_json(PRODUCTION_ROOT / "style-library" / "art-manifest.json", {})
        lines = module.render_current(candidate, module.build_catalog(manifest, candidate))
    elif stage == "series-assets":
        lines = module.render_candidate(candidate)
    else:
        catalog = read_json(artifact_path(base, "asset-catalog"), None)
        lines = module.render(candidate, catalog)
    text = "\n".join(lines).replace("中文审核示例", "中文审核").replace("> 示例项目：", "> 项目：")
    output_path.write_text(text, encoding="utf-8")
    return text


def materialize_stage(base: Path, stage: str, candidate_path: Path, run_id: str, confirmed_at: str) -> Path:
    candidate = read_json(candidate_path, None)
    if not isinstance(candidate, dict):
        raise ValueError("候选产物不存在或格式无效。")
    target = stage_artifact_path(base, stage)
    if stage in {"series-screenplay", "series-direction", "series-art"}:
        write_json(target, candidate)
    elif stage == "series-assets":
        write_json(target, materialize_asset_catalog(candidate, read_json(target, None), candidate_path.as_posix(), confirmed_at))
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
        "candidateRef": candidate_path.relative_to(base).as_posix(),
    })
    return target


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
                if any(row["asset_id"] == asset["asset_id"] for row in rows):
                    raise ValueError(f"资产 ID 已存在：{asset['asset_id']}")
                rows.append(asset)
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


def build_series_state(base: Path, runs: list[dict[str, Any]]) -> dict[str, Any]:
    digest = source_manifest_digest(base) if episode_paths(base) else ""
    screenplay_analysis = read_json(artifact_path(base, "screenplay-analysis"), {})
    asset_catalog = read_json(artifact_path(base, "asset-catalog"), {})
    continuity_sheet = read_json(artifact_path(base, "continuity-sheet"), {})
    chapters = screenplay_analysis.get("chapters") if isinstance(screenplay_analysis, dict) else None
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
            status = "stale" if meta.get("sourceManifestDigest") != digest else "confirmed"
        elif not ready_now:
            status = "not_ready"
        elif latest and latest.get("status") in {"queued", "running"}:
            status = "running"
        elif latest and (latest.get("status") == "execution_failed" or latest.get("validationStatus") == "failed"):
            status = "failed"
        elif latest and latest.get("status") == "completed" and latest.get("reviewStatus") != "confirmed":
            status = "awaiting_review"
        else:
            status = "ready"
        stages[stage] = {
            "status": status,
            "formal": formal,
            "artifactPath": target.relative_to(base).as_posix(),
            "confirmedAt": str(meta.get("confirmedAt") or ""),
            "latestRunId": str((latest or {}).get("runId") or ""),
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
