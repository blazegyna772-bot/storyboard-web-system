from __future__ import annotations

import json
import hashlib
from pathlib import Path
from typing import Any
import base64
import binascii
import re
import secrets
import shutil
from datetime import datetime, timezone

from server.assets.models import AssetExtractExecution, AssetExtractResult, AssetPromptGenerateResult, AssetReviewBundle
from server.image_providers.service import generate_image_bytes
from server.logs.image_tasks import upsert_image_task
from server.projects.service import list_projects, project_dir
from server.rulepacks.service import read_prompt
from server.script_check.service import read_checked_episode_texts
from server.storage.json_io import read_json, write_json
from server.llm.models import ChatMessage, LlmChatRequest
from server.llm.service import call_llm

ASSET_KINDS = ("characters", "scenes", "props")
CHAPTER_ASSET_EXTRACT_CONFIG = {
    "characters": {
        "prompt": "default:asset_extract_chapter_characters/prompt.md",
        "stage": "asset_extract_chapter_characters",
        "label": "按章角色资产提取",
        "root": "characters",
    },
    "scenes": {
        "prompt": "default:asset_extract_chapter_scenes/prompt.md",
        "stage": "asset_extract_chapter_scenes",
        "label": "按章场景资产提取",
        "root": "scenes",
    },
    "props": {
        "prompt": "default:asset_extract_chapter_props/prompt.md",
        "stage": "asset_extract_chapter_props",
        "label": "按章道具资产提取",
        "root": "props",
    },
}
CHAPTER_ASSET_KIND_ROOTS = {
    "characters": "CHAR",
    "scenes": "SCENE",
    "props": "PROP",
}
ASSET_EXTRACT_CHECKPOINT_DIR = "chapter_asset_checkpoints"
IMAGE_PRESERVED_FIELDS = {
    "selected_image",
    "image_url",
    "image_path",
    "image_updated_at",
    "image_candidates",
}
CHARACTER_PROMPT_CONFIG = {
    "prompt": "default:asset_prompt_characters/prompt.md",
    "stage": "asset_prompt_characters",
    "label": "角色视觉设计与生图提示词",
}


def empty_asset_bundle() -> AssetReviewBundle:
    return AssetReviewBundle(
        records={kind: [] for kind in ASSET_KINDS},
        trueSources={kind: [] for kind in ASSET_KINDS},
    )


def get_project_base(root_path: Path, project_id: str) -> Path:
    for project in list_projects(root_path):
        if project.projectId == project_id:
            return project_dir(root_path, project)
    raise FileNotFoundError("Project not found")


def safe_asset_filename(value: str) -> str:
    cleaned = re.sub(r'[\\/:*?"<>|\s]+', "-", value.strip())
    cleaned = re.sub(r"-+", "-", cleaned).strip("-")
    return cleaned or "asset-image"


def read_asset_bundle(root_path: Path, project_id: str) -> AssetReviewBundle:
    base = get_project_base(root_path, project_id)
    bundle = empty_asset_bundle()
    for kind in ASSET_KINDS:
        bundle.records[kind] = _read_list(base / "records" / f"{kind}_extract.json")
        bundle.trueSources[kind] = _read_list(base / "true_sources" / f"{kind}.json")
    return bundle


def write_asset_bundle(root_path: Path, project_id: str, bundle: AssetReviewBundle) -> AssetReviewBundle:
    base = get_project_base(root_path, project_id)
    normalized_records = {
        kind: _normalize_list(bundle.records.get(kind))
        for kind in ASSET_KINDS
    }
    normalized_true_sources = {
        kind: _normalize_list(bundle.trueSources.get(kind))
        for kind in ASSET_KINDS
    }
    for kind in ASSET_KINDS:
        validate_true_source_ids(kind, normalized_true_sources[kind])
    for kind in ASSET_KINDS:
        write_json(base / "records" / f"{kind}_extract.json", normalized_records[kind])
        write_json(base / "true_sources" / f"{kind}.json", normalized_true_sources[kind])
    return read_asset_bundle(root_path, project_id)


async def generate_character_asset_prompts(
    root_path: Path,
    project_id: str,
    target_version_ids: list[str] | None = None,
    feedback_by_version: dict[str, str] | None = None,
) -> AssetPromptGenerateResult:
    base = get_project_base(root_path, project_id)
    bundle = read_asset_bundle(root_path, project_id)
    character_rows = _normalize_list(bundle.trueSources.get("characters"))
    character_records = _normalize_list(bundle.records.get("characters"))
    if not character_rows:
        raise ValueError("请先完成角色资产提取")

    row_by_version = {
        str(row.get("version_id") or row.get("id") or "").strip(): row
        for row in character_rows
        if str(row.get("version_id") or row.get("id") or "").strip()
    }
    requested_ids = unique_strings(target_version_ids or [])
    target_ids = requested_ids or list(row_by_version)
    missing_ids = [version_id for version_id in target_ids if version_id not in row_by_version]
    if missing_ids:
        raise ValueError(f"目标角色版本不存在：{', '.join(missing_ids)}")
    if not target_ids:
        raise ValueError("没有可生成提示词的角色版本")

    feedback = {
        version_id: str((feedback_by_version or {}).get(version_id) or "").strip()
        for version_id in target_ids
        if str((feedback_by_version or {}).get(version_id) or "").strip()
    }
    is_revision = bool(requested_ids)
    prompt_detail = read_prompt(CHARACTER_PROMPT_CONFIG["prompt"])
    system_prompt = render_asset_prompt(
        prompt_detail["content"],
        {
            "执行模式": "重做选中角色" if is_revision else "生成全部角色提示词",
            "项目美术方案": character_art_direction_text(base),
            "角色资产真源": compact_json([character_fact_row(row) for row in character_rows]),
            "角色设计语义记录": compact_json([character_design_record(row) for row in character_records]),
            "现有角色设计结果": compact_json(character_existing_designs(character_rows, include_placeholders=is_revision)),
            "目标角色版本": compact_json([character_target_row(row_by_version[version_id]) for version_id in target_ids]),
            "用户修改意见": compact_json(feedback),
        },
    )
    response = await call_llm(
        LlmChatRequest(
            stageId=CHARACTER_PROMPT_CONFIG["stage"],
            label=CHARACTER_PROMPT_CONFIG["label"] if not is_revision else f"{CHARACTER_PROMPT_CONFIG['label']}（选中 {len(target_ids)} 项）",
            promptId=prompt_detail.get("version", {}).get("id") or CHARACTER_PROMPT_CONFIG["prompt"],
            jsonMode=True,
            messages=[
                ChatMessage(role="system", content=system_prompt),
                ChatMessage(role="user", content="请按系统提示词输出 JSON。"),
            ],
        )
    )
    generated = parse_character_prompt_results(response, target_ids, row_by_version)
    updated_at = datetime.now(timezone.utc).isoformat()
    generated_by_version = {row["version_id"]: row for row in generated}
    next_rows: list[dict[str, Any]] = []
    for row in character_rows:
        version_id = str(row.get("version_id") or row.get("id") or "")
        result = generated_by_version.get(version_id)
        if not result:
            next_rows.append(dict(row))
            continue
        next_rows.append({
            **row,
            "visual_design": result["visual_design"],
            "image_prompt": result["image_prompt"],
            "prompt_updated_at": updated_at,
        })

    validate_true_source_ids("characters", next_rows)
    write_json(base / "true_sources" / "characters.json", next_rows)
    return AssetPromptGenerateResult(
        bundle=read_asset_bundle(root_path, project_id),
        generatedVersionIds=target_ids,
    )


def store_asset_image(root_path: Path, project_id: str, kind: str, asset_id: str, filename: str, data_url: str) -> dict[str, str]:
    if kind not in ASSET_KINDS:
        raise ValueError("Unsupported asset kind")
    base = get_project_base(root_path, project_id)
    header, encoded = split_data_url(data_url)
    suffix = Path(filename).suffix.lower() or suffix_from_data_url(header)
    safe_asset_id = safe_asset_filename(asset_id or "asset")
    stored_name = f"{safe_asset_id}_{secrets.token_hex(4)}{suffix}"
    target = base / "assets" / "candidates" / kind / stored_name
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        target.write_bytes(base64.b64decode(encoded))
    except (binascii.Error, ValueError) as exc:
        raise ValueError("Invalid image data") from exc
    return {
        "id": f"IMG-{secrets.token_hex(4).upper()}",
        "label": Path(filename).stem or "导入图片",
        "url": asset_image_url(project_id, "candidates", kind, stored_name),
        "path": str(target.relative_to(base)),
    }


def store_asset_image_bytes(root_path: Path, project_id: str, kind: str, asset_id: str, filename: str, data: bytes) -> dict[str, str]:
    if kind not in ASSET_KINDS:
        raise ValueError("Unsupported asset kind")
    base = get_project_base(root_path, project_id)
    suffix = Path(filename).suffix.lower() or ".png"
    safe_asset_id = safe_asset_filename(asset_id or "asset")
    stored_name = f"{safe_asset_id}_{secrets.token_hex(4)}{suffix}"
    target = base / "assets" / "candidates" / kind / stored_name
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    return {
        "id": f"IMG-{secrets.token_hex(4).upper()}",
        "label": Path(filename).stem or "生成图片",
        "url": asset_image_url(project_id, "candidates", kind, stored_name),
        "path": str(target.relative_to(base)),
    }


async def generate_asset_image(root_path: Path, project_id: str, kind: str, asset_id: str, prompt: str) -> dict[str, Any]:
    if kind not in ASSET_KINDS:
        raise ValueError("Unsupported asset kind")
    if not asset_id.strip():
        raise ValueError("缺少资产 ID")
    if not prompt.strip():
        raise ValueError("缺少生图提示词")
    base = get_project_base(root_path, project_id)
    images = await generate_image_bytes(prompt.strip())
    candidates = []
    selected = None
    for index, image in enumerate(images):
        suffix = suffix_from_mime(image.get("mimeType", "image/png"))
        stored = store_asset_image_bytes(root_path, project_id, kind, asset_id, f"{asset_id}_generated_{index + 1}{suffix}", image["bytes"])
        candidates.append({
            "id": stored["id"],
            "label": f"生成图 {index + 1}",
            "url": stored["url"],
        })
        if index == 0:
            selected = select_asset_image(root_path, project_id, kind, asset_id, stored["url"])
    if not selected:
        raise ValueError("未生成有效图片")
    task_id = str(images[0].get("taskId") or "") if images else ""
    bundle = read_asset_bundle(root_path, project_id)
    rows = bundle.trueSources.get(kind, [])
    updated_at = datetime.now(timezone.utc).isoformat()
    for row in rows:
        if str(row.get("id") or row.get("name") or "") == asset_id:
            existing = parse_candidate_list(row.get("image_candidates"))
            row["selected_image"] = selected["url"]
            row["image_url"] = selected["url"]
            row["image_path"] = selected["path"]
            row["image_updated_at"] = updated_at
            row["image_candidates"] = json_stringify_candidates((candidates + existing)[:12])
            row["status"] = "draft"
            break
    write_json(base / "true_sources" / f"{kind}.json", rows)
    if task_id:
        upsert_image_task({
            "taskId": task_id,
            "selected": selected,
            "candidates": candidates,
            "assetId": asset_id,
            "assetKind": kind,
            "projectId": project_id,
            "message": "生图任务成功，首张已设为默认图并等待确认",
        })
    return {
        "selected": selected,
        "candidates": candidates,
        "bundle": read_asset_bundle(root_path, project_id).model_dump(),
    }


def select_asset_image(root_path: Path, project_id: str, kind: str, asset_id: str, source_path: str) -> dict[str, str]:
    if kind not in ASSET_KINDS:
        raise ValueError("Unsupported asset kind")
    base = get_project_base(root_path, project_id)
    source = resolve_project_asset_path(base, source_path)
    if "candidates" not in source.relative_to(base).parts and "selected" not in source.relative_to(base).parts:
        raise ValueError("Invalid source image path")
    suffix = source.suffix.lower() or ".jpg"
    safe_asset_id = safe_asset_filename(asset_id or source.stem)
    target = base / "assets" / "selected" / kind / f"{safe_asset_id}{suffix}"
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, target)
    return {
        "id": f"SEL-{safe_asset_id}",
        "label": safe_asset_id,
        "url": asset_image_url(project_id, "selected", kind, target.name),
        "path": str(target.relative_to(base)),
    }


def select_asset_image_and_confirm(root_path: Path, project_id: str, kind: str, asset_id: str, source_path: str) -> dict[str, Any]:
    selected = select_asset_image(root_path, project_id, kind, asset_id, source_path)
    bundle = read_asset_bundle(root_path, project_id)
    rows = bundle.trueSources.get(kind, [])
    updated_at = datetime.now(timezone.utc).isoformat()
    for row in rows:
        if str(row.get("id") or row.get("name") or "") == asset_id:
            row["selected_image"] = selected["url"]
            row["image_url"] = selected["url"]
            row["image_path"] = selected["path"]
            row["image_updated_at"] = updated_at
            row["status"] = "confirmed"
            break
    base = get_project_base(root_path, project_id)
    write_json(base / "true_sources" / f"{kind}.json", rows)
    return {
        **selected,
        "bundle": read_asset_bundle(root_path, project_id).model_dump(),
    }


def delete_asset_candidate_image(root_path: Path, project_id: str, source_path: str) -> dict[str, bool]:
    base = get_project_base(root_path, project_id)
    target = resolve_project_asset_path(base, source_path)
    relative_parts = target.relative_to(base).parts
    if len(relative_parts) < 4 or relative_parts[0] != "assets" or relative_parts[1] != "candidates":
        raise ValueError("只能删除候选图片")
    if not target.exists():
        raise FileNotFoundError("Image not found")
    target.unlink()
    return {"ok": True}


def asset_image_url(project_id: str, bucket: str, kind: str, filename: str) -> str:
    return f"/api/projects/{project_id}/assets/images/{bucket}/{kind}/{filename}"


def get_asset_image_path(root_path: Path, project_id: str, bucket: str, kind: str, filename: str) -> Path:
    if kind not in ASSET_KINDS:
        raise ValueError("Unsupported asset kind")
    if bucket not in ("candidates", "selected"):
        raise ValueError("Unsupported image bucket")
    base = get_project_base(root_path, project_id)
    target = (base / "assets" / bucket / kind / Path(filename).name).resolve()
    allowed_root = (base / "assets" / bucket / kind).resolve()
    if allowed_root not in target.parents:
        raise ValueError("Invalid image path")
    if not target.exists():
        raise FileNotFoundError("Image not found")
    return target


def resolve_project_asset_path(base: Path, source_path: str) -> Path:
    normalized = source_path.strip()
    if normalized.startswith("/api/projects/"):
        parts = normalized.split("/assets/images/", 1)
        if len(parts) != 2:
            raise ValueError("Invalid image url")
        bucket, kind, filename = parts[1].split("/", 2)
        return get_asset_path_from_parts(base, bucket, kind, filename)
    if normalized.startswith("assets/"):
        parts = normalized.split("/")
        if len(parts) < 4:
            raise ValueError("Invalid image path")
        return get_asset_path_from_parts(base, parts[1], parts[2], "/".join(parts[3:]))
    raise ValueError("Invalid image path")


def get_asset_path_from_parts(base: Path, bucket: str, kind: str, filename: str) -> Path:
    if bucket not in ("candidates", "selected") or kind not in ASSET_KINDS:
        raise ValueError("Invalid image path")
    target = (base / "assets" / bucket / kind / Path(filename).name).resolve()
    allowed_root = (base / "assets" / bucket / kind).resolve()
    if allowed_root not in target.parents:
        raise ValueError("Invalid image path")
    if not target.exists():
        raise FileNotFoundError("Image not found")
    return target


def split_data_url(data_url: str) -> tuple[str, str]:
    if "," not in data_url:
        return "", data_url
    header, encoded = data_url.split(",", 1)
    return header, encoded


def suffix_from_data_url(header: str) -> str:
    if "image/png" in header:
        return ".png"
    if "image/webp" in header:
        return ".webp"
    return ".jpg"


def suffix_from_mime(mime_type: str) -> str:
    if "webp" in mime_type:
        return ".webp"
    if "jpeg" in mime_type or "jpg" in mime_type:
        return ".jpg"
    return ".png"


def parse_candidate_list(value: Any) -> list[dict[str, Any]]:
    import json

    if isinstance(value, list):
        return [item for item in value if isinstance(item, dict)]
    if isinstance(value, str) and value.strip():
        try:
            parsed = json.loads(value)
            return [item for item in parsed if isinstance(item, dict)] if isinstance(parsed, list) else []
        except json.JSONDecodeError:
            return []
    return []


def json_stringify_candidates(value: list[dict[str, Any]]) -> str:
    import json

    return json.dumps(value, ensure_ascii=False)


async def extract_chapter_asset_records(
    root_path: Path,
    project_id: str,
    kind: str,
    mode: str = "preserve",
) -> AssetExtractResult:
    if kind not in ASSET_KINDS:
        raise ValueError("不支持的资产类别")
    if mode not in {"preserve", "overwrite"}:
        raise ValueError("不支持的资产提取模式")
    base = get_project_base(root_path, project_id)
    episodes = read_checked_episode_texts(base)
    if not any(episode["text"].strip() for episode in episodes):
        raise ValueError("当前项目没有可用于资产提取的剧本")
    chapter_refs = asset_chapter_refs(base, episodes)
    chapter_inputs: list[dict[str, Any]] = []
    for chapter_ref in chapter_refs:
        chapter_script = "\n\n".join(episode["text"] for episode in episodes if episode["episodeId"] in set(chapter_ref["episode_ids"]))
        if not chapter_script.strip():
            raise ValueError(f"{chapter_ref['chapter_id']} 没有可用于资产提取的剧本")
        chapter_inputs.append({
            "chapter_ref": chapter_ref,
            "script": chapter_script,
            "context": asset_chapter_context_text(
                base,
                chapter_ref["chapter_id"],
                required=True,
                expected_episode_ids=chapter_ref["episode_ids"],
            ),
        })

    existing_bundle = read_asset_bundle(root_path, project_id)
    existing_rows = existing_bundle.trueSources[kind] if mode == "preserve" else []
    result = await extract_chapter_asset_kind_chain(base, kind, chapter_inputs, existing_rows, mode)
    records = _normalize_list(result.get("records"))
    extracted_rows = _normalize_list(result.get("true_sources"))
    true_sources = merge_reviewed_true_sources(extracted_rows, existing_bundle.trueSources[kind]) if mode == "preserve" else extracted_rows
    validate_true_source_ids(kind, true_sources)

    write_json(base / "records" / f"{kind}_extract.json", records)
    write_json(base / "true_sources" / f"{kind}.json", true_sources)
    (base / "records" / "chapter_asset_extract.json").unlink(missing_ok=True)
    clear_asset_extract_checkpoints(base, (kind,))
    return AssetExtractResult(
        bundle=read_asset_bundle(root_path, project_id),
        execution=AssetExtractExecution(
            kind=kind,
            mode=mode,
            resumedChapters=_normalize_string_list(result.get("resumed_chapters")),
            executedChapters=_normalize_string_list(result.get("executed_chapters")),
        ),
    )


async def extract_chapter_asset_kind_chain(
    base: Path,
    kind: str,
    chapter_inputs: list[dict[str, Any]],
    existing_rows: list[dict[str, Any]],
    mode: str,
) -> dict[str, Any]:
    config = CHAPTER_ASSET_EXTRACT_CONFIG[kind]
    prompt_detail = read_prompt(config["prompt"])
    fingerprint = asset_extract_fingerprint(kind, prompt_detail, chapter_inputs, existing_rows, mode)
    checkpoint = read_asset_extract_checkpoint(base, kind, fingerprint, chapter_inputs)
    records = _normalize_list(checkpoint.get("records"))
    true_sources = _normalize_list(checkpoint.get("true_sources"))
    completed = [str(item) for item in checkpoint.get("completed_chapters", []) if item]
    resumed_chapters = list(completed)
    executed_chapters: list[str] = []

    for chapter_input in chapter_inputs[len(completed):]:
        chapter_ref = chapter_input["chapter_ref"]
        chapter_id = chapter_ref["chapter_id"]
        try:
            system_prompt = render_asset_prompt(
                prompt_detail["content"],
                {
                    "当前章节编号": chapter_id,
                    "当前章节剧本": chapter_input["script"],
                    "章节生产上下文": chapter_input["context"],
                    "已有资产索引": asset_registry_index_text({
                        kind: merge_asset_registry_rows(true_sources, existing_rows),
                    }),
                },
            )
            response = await call_llm(
                LlmChatRequest(
                    stageId=config["stage"],
                    label=f"{config['label']} {chapter_id}",
                    promptId=prompt_detail.get("version", {}).get("id") or config["prompt"],
                    jsonMode=True,
                    messages=[
                        ChatMessage(role="system", content=system_prompt),
                        ChatMessage(role="user", content="请按系统提示词输出 JSON。"),
                    ],
                )
            )
            chapter_records = parse_chapter_asset_records(response, chapter_id, kind)[kind]
            for record in chapter_records:
                merged = merge_chapter_asset_record(kind, record, true_sources, chapter_id, existing_rows)
                records.append(merged["record"])
                if merged["true_source"]:
                    true_sources.append(merged["true_source"])
            completed.append(chapter_id)
            executed_chapters.append(chapter_id)
            write_asset_extract_checkpoint(base, kind, fingerprint, completed, records, true_sources)
        except Exception as exc:
            raise ValueError(f"{config['label']} {chapter_id} 失败：{exc}") from exc
    return {
        "records": records,
        "true_sources": true_sources,
        "resumed_chapters": resumed_chapters,
        "executed_chapters": executed_chapters,
    }


def asset_extract_fingerprint(
    kind: str,
    prompt_detail: dict[str, Any],
    chapter_inputs: list[dict[str, Any]],
    existing_rows: list[dict[str, Any]],
    mode: str,
) -> str:
    payload = {
        "kind": kind,
        "mode": mode,
        "prompt_version": str(prompt_detail.get("version", {}).get("id") or ""),
        "prompt": str(prompt_detail.get("content") or ""),
        "chapters": [
            {
                "chapter_id": item["chapter_ref"]["chapter_id"],
                "episode_ids": item["chapter_ref"]["episode_ids"],
                "script": item["script"],
                "context": item["context"],
            }
            for item in chapter_inputs
        ],
        "existing_index": [compact_asset_registry_row(row, kind) for row in existing_rows],
    }
    source = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(source.encode("utf-8")).hexdigest()


def asset_extract_checkpoint_path(base: Path, kind: str) -> Path:
    return base / "records" / ASSET_EXTRACT_CHECKPOINT_DIR / f"{kind}.json"


def read_asset_extract_checkpoint(
    base: Path,
    kind: str,
    fingerprint: str,
    chapter_inputs: list[dict[str, Any]],
) -> dict[str, Any]:
    checkpoint = read_json(asset_extract_checkpoint_path(base, kind), {})
    if not isinstance(checkpoint, dict) or checkpoint.get("fingerprint") != fingerprint:
        return {}
    completed = checkpoint.get("completed_chapters")
    if not isinstance(completed, list):
        return {}
    expected = [item["chapter_ref"]["chapter_id"] for item in chapter_inputs[:len(completed)]]
    if completed != expected:
        return {}
    return checkpoint


def write_asset_extract_checkpoint(
    base: Path,
    kind: str,
    fingerprint: str,
    completed: list[str],
    records: list[dict[str, Any]],
    true_sources: list[dict[str, Any]],
) -> None:
    write_json(asset_extract_checkpoint_path(base, kind), {
        "fingerprint": fingerprint,
        "completed_chapters": completed,
        "records": records,
        "true_sources": true_sources,
    })


def clear_asset_extract_checkpoints(base: Path, kinds: tuple[str, ...] = ASSET_KINDS) -> None:
    for kind in kinds:
        path = asset_extract_checkpoint_path(base, kind)
        if path.exists():
            path.unlink()


def _normalize_string_list(value: Any) -> list[str]:
    return [str(item) for item in value] if isinstance(value, list) else []


def merge_reviewed_true_sources(
    extracted_rows: list[dict[str, Any]],
    existing_rows: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    existing_by_version = {
        str(row.get("version_id") or row.get("id") or ""): row
        for row in existing_rows
        if str(row.get("version_id") or row.get("id") or "")
    }
    merged_rows: list[dict[str, Any]] = []
    used_versions: set[str] = set()
    for row in extracted_rows:
        version_id = str(row.get("version_id") or row.get("id") or "")
        previous = existing_by_version.get(version_id)
        merged = dict(row)
        if previous:
            for field in IMAGE_PRESERVED_FIELDS:
                if field in previous:
                    merged[field] = previous[field]
        merged_rows.append(merged)
        used_versions.add(version_id)
    for row in existing_rows:
        version_id = str(row.get("version_id") or row.get("id") or "")
        if version_id in used_versions:
            continue
        merged_rows.append(dict(row))
    return merged_rows


def merge_asset_registry_rows(
    extracted_rows: list[dict[str, Any]],
    existing_rows: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    merged = [dict(row) for row in extracted_rows]
    seen_versions = {
        str(row.get("version_id") or row.get("id") or "")
        for row in merged
        if str(row.get("version_id") or row.get("id") or "")
    }
    for row in existing_rows:
        version_id = str(row.get("version_id") or row.get("id") or "")
        if version_id and version_id not in seen_versions:
            merged.append(dict(row))
            seen_versions.add(version_id)
    return merged


def validate_true_source_ids(kind: str, rows: list[dict[str, Any]]) -> None:
    seen_versions: set[str] = set()
    for index, row in enumerate(rows, 1):
        legacy_id = str(row.get("id") or "").strip()
        asset_id = str(row.get("asset_id") or legacy_id).strip()
        version_id = str(row.get("version_id") or row.get("id") or "").strip()
        if not asset_id or not version_id:
            raise ValueError(f"{asset_kind_cn(kind)}真源第 {index} 项缺少 asset_id 或 version_id")
        if version_id in seen_versions:
            raise ValueError(f"{asset_kind_cn(kind)}真源出现重复 version_id：{version_id}")
        seen_versions.add(version_id)
        row["id"] = version_id
        row["asset_id"] = asset_id
        row["version_id"] = version_id


def render_asset_prompt(template: str, variables: dict[str, str]) -> str:
    rendered = template
    for key, value in variables.items():
        rendered = rendered.replace("{{" + key + "}}", value)
    return rendered


def character_art_direction_text(base: Path) -> str:
    project = read_json(base / "project.json", {})
    story_map = read_json(base / "artifacts" / "story_workflow" / "story_map.json", {})
    options = project.get("options") if isinstance(project, dict) and isinstance(project.get("options"), dict) else {}
    story_map = story_map if isinstance(story_map, dict) else {}
    return compact_json({
        "project_options": {
            "genre_profile": str(options.get("genreProfile") or ""),
            "director_profile": str(options.get("directorProfile") or ""),
            "aspect_ratio": str(options.get("aspectRatio") or ""),
            "content_type": str(options.get("contentType") or ""),
            "selected_style_package": str(options.get("stylePackage") or options.get("stylePack") or ""),
        },
        "series_analysis": {
            "genre_analysis": str(story_map.get("genre_analysis") or ""),
            "world_setting_analysis": str(story_map.get("world_setting_analysis") or ""),
            "art_direction_analysis": str(story_map.get("art_direction_analysis") or ""),
            "director_direction_analysis": str(story_map.get("director_direction_analysis") or ""),
            "style_pack_guidance": str(story_map.get("style_pack_guidance") or ""),
        },
    })


def character_fact_row(row: dict[str, Any]) -> dict[str, str]:
    fields = (
        "asset_id",
        "version_id",
        "name",
        "base_name",
        "version_name",
        "appearance",
        "outfit",
        "first_seen",
        "trigger",
        "appearance_source",
        "plot_source",
        "evidence",
        "aliases",
        "continuity",
    )
    return compact_fields(row, fields)


def character_design_record(row: dict[str, Any]) -> dict[str, str]:
    fields = (
        "chapter_id",
        "action",
        "asset_id",
        "version_id",
        "display_name",
        "name",
        "version_of",
        "version_name",
        "appearance",
        "outfit",
        "trigger",
        "design_context",
        "appearance_source",
        "plot_source",
        "evidence",
    )
    return compact_fields(row, fields)


def character_existing_designs(rows: list[dict[str, Any]], include_placeholders: bool) -> list[dict[str, str]]:
    designs: list[dict[str, str]] = []
    for row in rows:
        visual_design = str(row.get("visual_design") or "").strip()
        image_prompt = str(row.get("image_prompt") or "").strip()
        if not visual_design and not (include_placeholders and image_prompt):
            continue
        designs.append(compact_fields(row, (
            "asset_id",
            "version_id",
            "name",
            "version_name",
            "visual_design",
            "image_prompt",
        )))
    return designs


def character_target_row(row: dict[str, Any]) -> dict[str, str]:
    return compact_fields(row, ("asset_id", "version_id", "name", "base_name", "version_name"))


def compact_fields(row: dict[str, Any], fields: tuple[str, ...]) -> dict[str, str]:
    return {
        field: str(row.get(field) or "").strip()
        for field in fields
        if str(row.get(field) or "").strip()
    }


def compact_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def unique_strings(values: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        normalized = str(value or "").strip()
        if not normalized or normalized in seen:
            continue
        seen.add(normalized)
        result.append(normalized)
    return result


def parse_character_prompt_results(
    response: dict[str, Any],
    target_ids: list[str],
    row_by_version: dict[str, dict[str, Any]],
) -> list[dict[str, str]]:
    content = response.get("choices", [{}])[0].get("message", {}).get("content", "")
    if not isinstance(content, str):
        raise ValueError("角色提示词结果缺少文本内容")
    content = content.strip()
    fenced = re.search(r"```(?:json)?\s*(.*?)```", content, flags=re.DOTALL)
    if fenced:
        content = fenced.group(1).strip()
    parsed = json.loads(content)
    rows = parsed.get("characters") if isinstance(parsed, dict) else None
    if not isinstance(rows, list):
        raise ValueError("角色提示词结果缺少 characters 数组")

    target_set = set(target_ids)
    seen: set[str] = set()
    normalized: list[dict[str, str]] = []
    for index, row in enumerate(rows, 1):
        if not isinstance(row, dict):
            raise ValueError(f"角色提示词第 {index} 项必须是对象")
        version_id = str(row.get("version_id") or "").strip()
        asset_id = str(row.get("asset_id") or "").strip()
        visual_design = str(row.get("visual_design") or "").strip()
        image_prompt = str(row.get("image_prompt") or "").strip()
        if version_id not in target_set:
            raise ValueError(f"角色提示词输出了非目标版本：{version_id or '空 ID'}")
        if version_id in seen:
            raise ValueError(f"角色提示词重复输出版本：{version_id}")
        expected_asset_id = str(row_by_version[version_id].get("asset_id") or "").strip()
        if asset_id != expected_asset_id:
            raise ValueError(f"角色提示词 {version_id} 的 asset_id 不匹配")
        if not visual_design or not image_prompt:
            raise ValueError(f"角色提示词 {version_id} 缺少 visual_design 或 image_prompt")
        seen.add(version_id)
        normalized.append({
            "asset_id": asset_id,
            "version_id": version_id,
            "visual_design": visual_design,
            "image_prompt": image_prompt,
        })
    missing = [version_id for version_id in target_ids if version_id not in seen]
    if missing:
        raise ValueError(f"角色提示词缺少目标版本：{', '.join(missing)}")
    return normalized


def infer_asset_base_name(name: str) -> str:
    return re.split(r"[-－—_/（(]", name.strip(), maxsplit=1)[0].strip()


def asset_chapter_refs(base: Path, episodes: list[dict[str, str]]) -> list[dict[str, Any]]:
    story_map = read_json(base / "artifacts" / "story_workflow" / "story_map.json", {})
    chapter_map = story_map.get("chapter_map") if isinstance(story_map, dict) else []
    if not isinstance(chapter_map, list) or not chapter_map:
        raise ValueError("请先完成当前版全剧生产定位和生产章节划分")
    refs: list[dict[str, Any]] = []
    valid_episode_ids = {episode["episodeId"] for episode in episodes}
    for index, item in enumerate(chapter_map):
        if not isinstance(item, dict):
            raise ValueError(f"生产章节第 {index + 1} 项格式无效")
        chapter_id = normalize_chapter_id(item.get("chapter_id") or index + 1)
        episode_range = str(item.get("episode_range") or "")
        declared_episode_ids = declared_episode_ids_from_range(episode_range)
        unknown_episode_ids = [episode_id for episode_id in declared_episode_ids if episode_id not in valid_episode_ids]
        if unknown_episode_ids:
            raise ValueError(f"{chapter_id} 包含当前剧本不存在的集数：{', '.join(unknown_episode_ids)}")
        episode_ids = episode_ids_from_range(episode_range, episodes)
        if not episode_ids:
            raise ValueError(f"{chapter_id} 没有有效的集数范围")
        refs.append({"chapter_id": chapter_id, "episode_ids": episode_ids, "episode_range": episode_range})
    chapter_ids = [ref["chapter_id"] for ref in refs]
    expected_chapter_ids = [f"chapter_{index:02d}" for index in range(1, len(refs) + 1)]
    if chapter_ids != expected_chapter_ids:
        raise ValueError("生产章节编号必须从 chapter_01 开始连续且不能重复")
    expected_ids = [episode["episodeId"] for episode in episodes]
    actual_ids = [episode_id for ref in refs for episode_id in ref["episode_ids"]]
    duplicates = sorted({episode_id for episode_id in actual_ids if actual_ids.count(episode_id) > 1})
    missing = [episode_id for episode_id in expected_ids if episode_id not in actual_ids]
    if duplicates:
        raise ValueError(f"生产章节存在重复集数：{', '.join(duplicates)}")
    if missing:
        raise ValueError(f"生产章节遗漏集数：{', '.join(missing)}")
    if actual_ids != expected_ids:
        raise ValueError("生产章节集数顺序与剧本真源不一致")
    return refs


def asset_chapter_context_text(
    base: Path,
    chapter_id: str,
    required: bool = False,
    expected_episode_ids: list[str] | None = None,
) -> str:
    normalized_chapter_id = normalize_chapter_id(chapter_id)
    number = marker_number(normalized_chapter_id) or 1
    path = base / "artifacts" / "story_workflow" / "chapter_summary" / f"chapter_summary_{number:02d}.json"
    if required and not path.exists():
        raise ValueError(f"请先生成 {normalized_chapter_id} 的章节生产上下文")
    output = read_json(path, {})
    if not isinstance(output, dict):
        if required:
            raise ValueError(f"{normalized_chapter_id} 的章节生产上下文格式无效")
        return "未找到本章生产上下文。"
    output_chapter_id = str(output.get("chapter_id") or "").strip()
    if required and normalize_chapter_id(output_chapter_id) != normalized_chapter_id:
        raise ValueError(f"{normalized_chapter_id} 的章节生产上下文编号不匹配")
    if required and expected_episode_ids is not None:
        output_episode_ids = declared_episode_ids_from_range(str(output.get("episode_range") or ""))
        if output_episode_ids != expected_episode_ids:
            raise ValueError(f"{normalized_chapter_id} 的章节生产上下文集数范围不匹配")
    production_context = output.get("production_context")
    if not isinstance(production_context, list):
        if required:
            raise ValueError(f"{normalized_chapter_id} 缺少 production_context")
        return "未找到本章生产上下文。"
    for index, item in enumerate(production_context, 1):
        if not isinstance(item, dict) or not all(str(item.get(field) or "").strip() for field in ("target", "scope", "note")):
            raise ValueError(f"{normalized_chapter_id} 的 production_context 第 {index} 项格式无效")
        if expected_episode_ids is not None:
            scope_episode_ids = declared_episode_ids_from_range(str(item.get("scope") or ""))
            if not scope_episode_ids or any(episode_id not in expected_episode_ids for episode_id in scope_episode_ids):
                raise ValueError(f"{normalized_chapter_id} 的 production_context 第 {index} 项范围无效")
    if not production_context:
        return "本章没有需要额外继承的生产上下文。"
    return json.dumps({"production_context": production_context}, ensure_ascii=False, separators=(",", ":"))


def normalize_chapter_id(value: Any) -> str:
    number = marker_number(str(value or "1")) or 1
    return f"chapter_{number:02d}"


def episode_ids_from_range(episode_range: str, episodes: list[dict[str, str]]) -> list[str]:
    declared_ids = declared_episode_ids_from_range(episode_range)
    valid_ids = {episode["episodeId"] for episode in episodes}
    return [episode_id for episode_id in declared_ids if episode_id in valid_ids]


def declared_episode_ids_from_range(episode_range: str) -> list[str]:
    if not episode_range:
        return []
    numbers = [marker_number(match.group(1)) for match in re.finditer(r"(?:EP|第)?\s*([0-9０-９一二三四五六七八九十百零〇两]+)", episode_range, re.I)]
    numbers = [number for number in numbers if number > 0]
    if not numbers:
        return []
    start, end = (numbers[0], numbers[-1]) if len(numbers) > 1 else (numbers[0], numbers[0])
    if start > end:
        start, end = end, start
    return [f"EP{number:02d}" for number in range(start, end + 1)]


def marker_number(value: str) -> int:
    raw = str(value or "").strip()
    if not raw:
        return 0
    normalized_digits = raw.translate(str.maketrans("０１２３４５６７８９", "0123456789"))
    digit_match = re.search(r"\d+", normalized_digits)
    if digit_match:
        return int(digit_match.group(0))
    numerals = {"零": 0, "〇": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
    if "十" in raw:
        left, _, right = raw.partition("十")
        tens = numerals.get(left, 1) if left else 1
        ones = numerals.get(right, 0) if right else 0
        return tens * 10 + ones
    return numerals.get(raw, 0)


def infer_asset_version_label(name: str, base_name: str) -> str:
    if base_name and name.startswith(base_name):
        return name[len(base_name):].lstrip("-_ /").strip()
    return ""


def parse_chapter_asset_records(response: dict[str, Any], chapter_id: str, target_kind: str | None = None) -> dict[str, list[dict[str, Any]]]:
    content = response.get("choices", [{}])[0].get("message", {}).get("content", "")
    if not isinstance(content, str):
        return {kind: [] for kind in ASSET_KINDS}
    content = content.strip()
    fenced = re.search(r"```(?:json)?\s*(.*?)```", content, flags=re.DOTALL)
    if fenced:
        content = fenced.group(1).strip()
    parsed = json.loads(content)
    if not isinstance(parsed, dict):
        raise ValueError(f"{chapter_id} 资产提取结果必须是 JSON 对象")
    if target_kind:
        if target_kind not in parsed or not isinstance(parsed.get(target_kind), list):
            raise ValueError(f"{chapter_id} 资产提取结果缺少 {target_kind} 数组")
        return {
            kind: normalize_chapter_asset_rows(parsed.get(kind), kind, chapter_id) if kind == target_kind else []
            for kind in ASSET_KINDS
        }
    return {
        "characters": normalize_chapter_asset_rows(parsed.get("characters"), "characters", chapter_id),
        "scenes": normalize_chapter_asset_rows(parsed.get("scenes"), "scenes", chapter_id),
        "props": normalize_chapter_asset_rows(parsed.get("props"), "props", chapter_id),
    }


def normalize_chapter_asset_rows(rows: Any, kind: str, chapter_id: str) -> list[dict[str, Any]]:
    if not isinstance(rows, list):
        raise ValueError(f"{chapter_id} 的 {kind} 必须是数组")
    normalized: list[dict[str, Any]] = []
    for index, row in enumerate(rows, 1):
        if not isinstance(row, dict):
            raise ValueError(f"{chapter_id} 的 {kind} 第 {index} 项必须是对象")
        action = str(row.get("action") or "create_asset").strip()
        if action not in {"use_existing", "create_asset", "create_version"}:
            raise ValueError(f"{chapter_id} 的 {kind} 第 {index} 项 action 无效：{action}")
        display_name = str(row.get("display_name") or row.get("name") or "").strip()
        if not display_name:
            raise ValueError(f"{chapter_id} 的 {kind} 第 {index} 项缺少 name")
        base = {
            "chapter_id": chapter_id,
            "kind": kind,
            "action": action,
            "display_name": display_name,
            "asset_id": str(row.get("asset_id") or "").strip(),
            "version_id": str(row.get("version_id") or "").strip(),
            "version_name": str(row.get("version_name") or "默认版").strip() or "默认版",
            "asset_note": limit_text(row.get("asset_note"), 40),
            "version_note": limit_text(row.get("version_note"), 40),
            "evidence": limit_text(row.get("evidence"), 60),
            "aliases": normalize_aliases(row.get("aliases")),
        }
        if kind == "characters":
            base.update({
                "name": display_name,
                "version_of": str(row.get("version_of") or row.get("base_name") or infer_asset_base_name(display_name)),
                "appearance": str(row.get("appearance") or ""),
                "outfit": str(row.get("outfit") or ""),
                "first_seen": str(row.get("first_seen") or ""),
                "trigger": str(row.get("trigger") or ""),
                "appearance_source": str(row.get("appearance_source") or ""),
                "plot_source": str(row.get("plot_source") or ""),
                "design_context": str(row.get("design_context") or ""),
            })
        elif kind == "scenes":
            base.update({
                "name": display_name,
                "visual_description": str(row.get("visual_description") or row.get("description") or ""),
                "fixed_elements": str(row.get("fixed_elements") or ""),
                "first_seen": str(row.get("first_seen") or ""),
                "state_trigger": str(row.get("state_trigger") or ""),
                "visual_source": str(row.get("visual_source") or ""),
                "plot_source": str(row.get("plot_source") or ""),
            })
        else:
            base.update({
                "name": display_name,
                "appearance": str(row.get("appearance") or row.get("description") or ""),
                "holder_or_location": str(row.get("holder_or_location") or ""),
                "state_changes": str(row.get("state_changes") or ""),
                "first_seen": str(row.get("first_seen") or ""),
                "plot_role": str(row.get("plot_role") or ""),
                "appearance_source": str(row.get("appearance_source") or ""),
                "plot_source": str(row.get("plot_source") or ""),
            })
        normalized.append(base)
    return normalized


def merge_chapter_asset_record(
    kind: str,
    record: dict[str, Any],
    rows: list[dict[str, Any]],
    chapter_id: str,
    identity_rows: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    identity_rows = identity_rows or []
    action = str(record.get("action") or "create_asset")
    asset_id = str(record.get("asset_id") or "").strip()
    version_id = str(record.get("version_id") or "").strip()
    display_name = str(record.get("display_name") or "").strip()
    if action == "use_existing":
        if not asset_id or not version_id:
            raise ValueError(f"{chapter_id} 的 {display_name} 使用已有版本时必须填写 asset_id 和 version_id")
        existing_version = find_asset_row(rows, asset_id, version_id) or find_asset_row(identity_rows, asset_id, version_id)
        if not existing_version:
            raise ValueError(f"{chapter_id} 的 {display_name} 引用了不存在的版本 {asset_id}/{version_id}")
        already_collected = find_asset_row(rows, asset_id, version_id)
        return {
            "record": {
                **record,
                "asset_id": str(existing_version.get("asset_id") or ""),
                "version_id": str(existing_version.get("version_id") or existing_version.get("id") or ""),
            },
            "true_source": None if already_collected else build_chapter_true_source(
                kind,
                record,
                str(existing_version.get("asset_id") or ""),
                str(existing_version.get("version_id") or existing_version.get("id") or ""),
                chapter_id,
            ),
        }

    existing_asset = find_asset_row(rows, asset_id, "") if asset_id else None
    if not existing_asset and asset_id:
        existing_asset = find_asset_row(identity_rows, asset_id, "")
    if action == "create_version" and not existing_asset and kind == "characters":
        base_name = str(record.get("version_of") or infer_asset_base_name(display_name))
        existing_asset = find_asset_row_by_base_name(rows, base_name) or find_asset_row_by_base_name(identity_rows, base_name)
    if action == "create_version" and not existing_asset and kind in {"scenes", "props"}:
        aliases = str(record.get("aliases") or "")
        existing_asset = find_asset_row_by_display_name(rows, display_name, aliases) or find_asset_row_by_display_name(identity_rows, display_name, aliases)
    if action == "create_version":
        if not existing_asset:
            raise ValueError(f"{chapter_id} 的 {display_name} 新增版本时没有可继承的基础资产")
        asset_id = str(existing_asset.get("asset_id") or existing_asset.get("id") or asset_id)
        previous_version = find_previous_version_identity(kind, record, identity_rows, asset_id)
        version_id = str(previous_version.get("version_id") or previous_version.get("id") or "") if previous_version else ""
    else:
        if asset_id or version_id:
            raise ValueError(f"{chapter_id} 的新资产 {display_name} 不得自行填写 asset_id 或 version_id")
        if kind == "characters":
            duplicate_character = find_asset_row_by_base_name(rows, str(record.get("version_of") or infer_asset_base_name(display_name)))
            if duplicate_character:
                raise ValueError(f"{chapter_id} 的角色 {display_name} 已存在，应使用已有版本或新增版本")
        previous_asset = find_previous_asset_identity(kind, record, identity_rows)
        if previous_asset:
            asset_id = str(previous_asset.get("asset_id") or previous_asset.get("id") or "")
            previous_version = find_previous_version_identity(kind, record, identity_rows, asset_id)
            version_id = str(previous_version.get("version_id") or previous_version.get("id") or "") if previous_version else ""
    if not asset_id:
        asset_name = str(record.get("version_of") or display_name) if kind == "characters" else display_name
        asset_id = build_stable_asset_id(CHAPTER_ASSET_KIND_ROOTS[kind], asset_name, record, rows + identity_rows)
    if not version_id:
        version_id = next_version_id(asset_id, rows + identity_rows)
    if find_asset_row(rows, asset_id, version_id):
        raise ValueError(f"{chapter_id} 的 {display_name} 生成了重复版本 {version_id}")
    true_source = build_chapter_true_source(kind, record, asset_id, version_id, chapter_id)
    return {"record": {**record, "asset_id": asset_id, "version_id": version_id}, "true_source": true_source}


def build_chapter_true_source(kind: str, record: dict[str, Any], asset_id: str, version_id: str, chapter_id: str) -> dict[str, str]:
    display_name = str(record.get("display_name") or "")
    version_name = str(record.get("version_name") or "默认版")
    asset_note = str(record.get("asset_note") or "")
    version_note = str(record.get("version_note") or "")
    evidence = str(record.get("evidence") or "")
    first_seen = str(record.get("first_seen") or chapter_id)
    row = {
        "id": version_id,
        "asset_id": asset_id,
        "version_id": version_id,
        "name": display_name,
        "version_name": version_name,
        "description": asset_note,
        "version_note": version_note,
        "aliases": str(record.get("aliases") or ""),
        "first_seen": first_seen,
        "evidence": evidence,
        "image_prompt": "，".join(item for item in [display_name, asset_note, version_note] if item),
        "continuity": "保持资产与版本识别说明一致。",
        "status": "draft",
    }
    if kind == "characters":
        appearance = str(record.get("appearance") or version_note or asset_note)
        outfit = str(record.get("outfit") or "")
        row["base_name"] = str(record.get("version_of") or infer_asset_base_name(display_name) or display_name)
        row["appearance"] = appearance
        row["outfit"] = outfit
        row["trigger"] = str(record.get("trigger") or "")
        row["appearance_source"] = str(record.get("appearance_source") or "")
        row["plot_source"] = str(record.get("plot_source") or "")
        row["description"] = asset_note or appearance
        row["image_prompt"] = "，".join(item for item in [display_name, appearance, outfit] if item)
        row["continuity"] = "保持同一版本的年龄感、发型、脸型、服装结构和关键配饰一致。"
    elif kind == "scenes":
        visual_description = str(record.get("visual_description") or asset_note)
        fixed_elements = str(record.get("fixed_elements") or version_note)
        row["description"] = visual_description
        row["fixed_elements"] = fixed_elements
        row["state_trigger"] = str(record.get("state_trigger") or "")
        row["visual_source"] = str(record.get("visual_source") or "")
        row["plot_source"] = str(record.get("plot_source") or "")
        row["image_prompt"] = "，".join(item for item in [display_name, visual_description, fixed_elements] if item)
        row["continuity"] = "保持空间结构、固定陈设、光源方向和可复用角度一致。"
    else:
        appearance = str(record.get("appearance") or version_note or asset_note)
        state_changes = str(record.get("state_changes") or version_note)
        row["description"] = "，".join(item for item in [appearance, state_changes] if item)
        row["appearance"] = appearance
        row["holder_or_location"] = str(record.get("holder_or_location") or "")
        row["state_changes"] = state_changes
        row["plot_role"] = str(record.get("plot_role") or "")
        row["appearance_source"] = str(record.get("appearance_source") or "")
        row["plot_source"] = str(record.get("plot_source") or "")
        row["image_prompt"] = "，".join(item for item in [display_name, appearance] if item)
        row["continuity"] = "保持外观、材质、尺寸、持有人和状态变化一致。"
    return row


def find_asset_row(rows: list[dict[str, Any]], asset_id: str, version_id: str) -> dict[str, Any] | None:
    for row in rows:
        row_asset_id = str(row.get("asset_id") or row.get("id") or "")
        row_version_id = str(row.get("version_id") or row.get("id") or "")
        if asset_id and row_asset_id != asset_id:
            continue
        if version_id and row_version_id != version_id:
            continue
        return row
    return None


def find_asset_row_by_base_name(rows: list[dict[str, Any]], base_name: str) -> dict[str, Any] | None:
    normalized = normalize_asset_name(base_name)
    if not normalized:
        return None
    for row in rows:
        row_base = normalize_asset_name(str(row.get("base_name") or infer_asset_base_name(str(row.get("name") or ""))))
        if row_base == normalized:
            return row
    return None


def find_asset_row_by_display_name(rows: list[dict[str, Any]], display_name: str, aliases: str) -> dict[str, Any] | None:
    candidates = {normalize_asset_name(display_name)}
    candidates.update(normalize_asset_name(item) for item in normalize_aliases(aliases).split(",") if item)
    candidates = {item for item in candidates if item}
    if not candidates:
        return None
    for row in rows:
        row_names = {normalize_asset_name(str(row.get("name") or ""))}
        row_names.update(normalize_asset_name(item) for item in normalize_aliases(row.get("aliases")).split(",") if item)
        if candidates & {item for item in row_names if item}:
            return row
    return None


def find_previous_asset_identity(kind: str, record: dict[str, Any], rows: list[dict[str, Any]]) -> dict[str, Any] | None:
    if kind == "characters":
        return find_asset_row_by_base_name(rows, str(record.get("version_of") or infer_asset_base_name(str(record.get("display_name") or ""))))
    target = normalize_asset_name(record.get("display_name") or record.get("name"))
    if not target:
        return None
    for row in rows:
        if normalize_asset_name(row.get("name") or row.get("display_name")) == target:
            return row
    return None


def find_previous_version_identity(
    kind: str,
    record: dict[str, Any],
    rows: list[dict[str, Any]],
    asset_id: str,
) -> dict[str, Any] | None:
    target_version = normalize_version_name(record.get("version_name") or "默认版")
    for row in rows:
        row_asset_id = str(row.get("asset_id") or row.get("id") or "")
        if row_asset_id != asset_id:
            continue
        base_name = str(row.get("base_name") or "") if kind == "characters" else str(row.get("name") or "")
        row_version = str(row.get("version_name") or infer_asset_version_label(str(row.get("name") or ""), base_name) or "默认版")
        if normalize_version_name(row_version) == target_version:
            return row
    return None


def build_stable_asset_id(prefix: str, asset_name: str, record: dict[str, Any], rows: list[dict[str, Any]]) -> str:
    normalized_name = normalize_asset_name(asset_name) or "ASSET"
    slug = re.sub(r"[^0-9A-Za-z\u4e00-\u9fff]+", "", normalized_name).upper()[:18] or "ASSET"
    identity_hint = "|".join([
        prefix,
        normalized_name,
        str(record.get("first_seen") or ""),
    ])
    digest = hashlib.sha1(identity_hint.encode("utf-8")).hexdigest()[:6].upper()
    candidate = f"{prefix}-{slug}-{digest}"
    existing_ids = {str(row.get("asset_id") or row.get("id") or "") for row in rows}
    if candidate not in existing_ids:
        return candidate
    suffix = 2
    while f"{candidate}-{suffix}" in existing_ids:
        suffix += 1
    return f"{candidate}-{suffix}"


def normalize_asset_name(value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    text = re.split(r"[-－—_/（(]", text, maxsplit=1)[0].strip()
    text = re.sub(r"(完整版|完整状态|破碎版|碎裂版|修复版|默认版|郡主装|常服|村姑装|华服|新衣服|房间|厢房)$", "", text).strip()
    return re.sub(r"[\s,，、：:]+", "", text)


def normalize_version_name(value: Any) -> str:
    return re.sub(r"[\s,，、：:_\-/]+", "", str(value or "默认版").strip()) or "默认版"


def next_version_id(asset_id: str, rows: list[dict[str, Any]]) -> str:
    highest = 0
    for row in rows:
        if str(row.get("asset_id") or row.get("id") or "") == asset_id:
            version_id = str(row.get("version_id") or row.get("id") or "")
            match = re.search(r"_v(\d+)$", version_id, re.I)
            highest = max(highest, int(match.group(1)) if match else 1)
    return f"{asset_id}_v{highest + 1:02d}"


def asset_registry_index_text(true_sources: dict[str, list[dict[str, Any]]]) -> str:
    index = {kind: [compact_asset_registry_row(row, kind) for row in rows] for kind, rows in true_sources.items()}
    if not any(index.values()):
        return "空资产索引。本章出现的有效资产需要创建新资产。"
    return json.dumps(index, ensure_ascii=False, separators=(",", ":"))


def compact_asset_registry_row(row: dict[str, Any], kind: str) -> dict[str, str]:
    item = {
        "asset_id": str(row.get("asset_id") or row.get("id") or ""),
        "display_name": str(row.get("name") or ""),
        "category": asset_kind_cn(kind),
        "version_id": str(row.get("version_id") or row.get("id") or ""),
        "version_name": str(row.get("version_name") or infer_asset_version_label(str(row.get("name") or ""), str(row.get("base_name") or "")) or "默认版"),
        "asset_note": str(row.get("description") or row.get("appearance") or ""),
        "version_note": str(row.get("version_note") or row.get("fixed_elements") or row.get("state_changes") or ""),
        "first_seen": str(row.get("first_seen") or ""),
        "aliases": str(row.get("aliases") or ""),
    }
    return {key: value for key, value in item.items() if value}


def asset_kind_cn(kind: str) -> str:
    return {"characters": "角色", "scenes": "场景", "props": "物品"}.get(kind, kind)


def limit_text(value: Any, max_length: int) -> str:
    text = str(value or "").strip()
    return text[:max_length]


def normalize_aliases(value: Any) -> str:
    if isinstance(value, list):
        return ",".join(str(item) for item in value if item)
    return str(value or "")


def _read_list(path: Path) -> list[dict[str, Any]]:
    parsed = read_json(path, [])
    return _normalize_list(parsed)


def _normalize_list(value: Any) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, dict)]
