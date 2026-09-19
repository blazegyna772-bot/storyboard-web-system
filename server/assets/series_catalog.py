from __future__ import annotations

import hashlib
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from server.assets.service import ASSET_KINDS, get_project_base, store_asset_image_bytes
from server.image_providers.service import generate_image_bytes
from server.llm.models import ChatMessage, LlmChatRequest
from server.llm.service import call_llm
from server.settings.service import get_settings
from server.storage.json_io import read_json, write_json


CATALOG_RELATIVE_PATH = Path("artifacts/series/asset-catalog.json")
CATALOG_META_RELATIVE_PATH = Path("artifacts/series/asset-catalog.meta.json")


def read_series_asset_catalog(root_path: Path, project_id: str) -> dict[str, Any]:
    base = get_project_base(root_path, project_id)
    catalog_path = base / CATALOG_RELATIVE_PATH
    if not catalog_path.is_file():
        raise FileNotFoundError(catalog_path)
    catalog = read_json(catalog_path, None)
    if not isinstance(catalog, dict):
        raise ValueError("正式资产目录格式无效。")
    meta = read_json(base / CATALOG_META_RELATIVE_PATH, {})
    assets = _validate_assets(catalog.get("assets"), None)
    return {
        "schemaVersion": "series-asset-catalog-view/v1",
        "projectId": str(catalog.get("project_id") or project_id),
        "revision": int(meta.get("manualRevisionCount") or 0),
        "updatedAt": str(meta.get("lastManualRevisionAt") or catalog.get("confirmation", {}).get("confirmed_at") or ""),
        "sourceHistory": catalog.get("source_history") if isinstance(catalog.get("source_history"), list) else [],
        "confirmation": catalog.get("confirmation") if isinstance(catalog.get("confirmation"), dict) else {},
        "assets": assets,
        "counts": {
            kind: {
                "assets": len(assets[kind]),
                "versions": sum(len(row.get("versions") or []) for row in assets[kind]),
            }
            for kind in ASSET_KINDS
        },
    }


def save_series_asset_catalog(
    root_path: Path,
    project_id: str,
    assets: dict[str, list[dict[str, Any]]],
    expected_revision: int,
    change_note: str,
) -> dict[str, Any]:
    base = get_project_base(root_path, project_id)
    catalog_path = base / CATALOG_RELATIVE_PATH
    if not catalog_path.is_file():
        raise FileNotFoundError(catalog_path)
    catalog = read_json(catalog_path, None)
    if not isinstance(catalog, dict):
        raise ValueError("正式资产目录格式无效。")
    current_assets = _validate_assets(catalog.get("assets"), None)
    next_assets = _validate_assets(assets, current_assets)
    _validate_program_owned_fields(base, current_assets, next_assets)
    meta_path = base / CATALOG_META_RELATIVE_PATH
    meta = read_json(meta_path, {})
    current_revision = int(meta.get("manualRevisionCount") or 0)
    if expected_revision != current_revision:
        raise ValueError("正式资产目录已被其他修改，请刷新后再保存。")

    changed_refs = _changed_refs(current_assets, next_assets)
    if not changed_refs:
        return read_series_asset_catalog(root_path, project_id)

    now = datetime.now(timezone.utc).isoformat()
    catalog["assets"] = next_assets
    write_json(catalog_path, catalog)
    revisions = meta.get("manualRevisions") if isinstance(meta.get("manualRevisions"), list) else []
    next_revision = current_revision + 1
    revisions.append({
        "revision": next_revision,
        "changedAt": now,
        "changedBy": "本机用户",
        "changeNote": change_note.strip() or "人工修订正式资产目录",
        "changedRefs": changed_refs,
        "artifactDigest": _digest(catalog),
    })
    meta.update({
        "manualRevisionCount": next_revision,
        "lastManualRevisionAt": now,
        "manualRevisions": revisions[-100:],
    })
    write_json(meta_path, meta)
    return read_series_asset_catalog(root_path, project_id)


def delete_series_asset_item(
    root_path: Path,
    project_id: str,
    kind: str,
    asset_id: str,
    version_id: str,
    expected_revision: int,
) -> dict[str, Any]:
    if kind not in ASSET_KINDS:
        raise ValueError("不支持的资产类别。")
    base = get_project_base(root_path, project_id)
    catalog_path = base / CATALOG_RELATIVE_PATH
    catalog = read_json(catalog_path, None)
    if not isinstance(catalog, dict):
        raise FileNotFoundError(catalog_path)
    current_assets = _validate_assets(catalog.get("assets"), None)
    meta_path = base / CATALOG_META_RELATIVE_PATH
    meta = read_json(meta_path, {})
    current_revision = int(meta.get("manualRevisionCount") or 0)
    if expected_revision != current_revision:
        raise ValueError("正式资产目录已被其他修改，请刷新后再操作。")

    asset = next((row for row in current_assets[kind] if row["asset_id"] == asset_id), None)
    if asset is None:
        raise ValueError(f"正式资产目录中不存在资产：{asset_id}。")
    removed_versions: list[dict[str, Any]]
    if version_id:
        version = next((row for row in asset.get("versions") or [] if row["version_id"] == version_id), None)
        if version is None:
            raise ValueError(f"资产 {asset_id} 中不存在版本：{version_id}。")
        if len(asset.get("versions") or []) <= 1:
            raise ValueError("资产至少保留一个版本；如需移除，请删除整个资产。")
        removed_versions = [version]
        asset["versions"] = [row for row in asset["versions"] if row["version_id"] != version_id]
        changed_ref = f"{kind}/{asset_id}/{version_id}"
    else:
        removed_versions = list(asset.get("versions") or [])
        current_assets[kind] = [row for row in current_assets[kind] if row["asset_id"] != asset_id]
        changed_ref = f"{kind}/{asset_id}"

    catalog["assets"] = current_assets
    write_json(catalog_path, catalog)
    _record_manual_revision(meta_path, meta, catalog, [changed_ref], "人工删除正式资产记录")
    _remove_unreferenced_images(base, removed_versions, current_assets)
    _invalidate_asset_dependents(base, asset_id, version_id)
    return read_series_asset_catalog(root_path, project_id)


def attach_series_asset_reference_image(
    root_path: Path,
    project_id: str,
    kind: str,
    asset_id: str,
    version_id: str,
    image: dict[str, Any],
    expected_revision: int,
) -> dict[str, Any]:
    view = read_series_asset_catalog(root_path, project_id)
    if int(view["revision"]) != expected_revision:
        raise ValueError("正式资产目录已被其他修改，请刷新后再操作。")
    if kind not in ASSET_KINDS:
        raise ValueError("不支持的资产类别。")
    asset = next((row for row in view["assets"][kind] if row["asset_id"] == asset_id), None)
    if asset is None:
        raise ValueError(f"正式资产目录中不存在资产：{asset_id}。")
    version = next((row for row in asset.get("versions") or [] if row["version_id"] == version_id), None)
    if version is None:
        raise ValueError(f"资产 {asset_id} 中不存在版本：{version_id}。")
    version["reference_images"] = [image, *(version.get("reference_images") or [])]
    rule = get_settings().general.assetImageSelectionRule
    if rule == "latest" or len(version["reference_images"]) == 1:
        version["selected_reference_image"] = str(image.get("url") or image.get("path") or "")
    return save_series_asset_catalog(root_path, project_id, view["assets"], expected_revision, "导入资产参考图")


async def generate_series_asset_prompt(root_path: Path, project_id: str, kind: str, asset_id: str, version_id: str, expected_revision: int) -> dict[str, Any]:
    view, asset, version = _require_series_version(root_path, project_id, kind, asset_id, version_id, expected_revision)
    base = get_project_base(root_path, project_id)
    art = read_json(base / "artifacts" / "series" / "project-art-direction.json", {})
    kind_label = {"characters": "人物", "scenes": "场景", "props": "道具"}[kind]
    system = f"""你是资产图片提示词编译器。只输出可直接用于图片生成的中文提示词，不要标题、解释或 JSON。
以生产设计说明为核心事实，结合项目美术总指导，将当前{kind_label}资产版本编译为清晰、具体、可执行的生图提示词。不得改写资产身份，不得增加无依据剧情状态、镜头动作或临时持有关系。
项目美术总指导：
{str(art.get('art_direction_brief') or '')}
资产：{asset['name']}
版本：{version['name']}
版本简述：{str(version.get('brief_description') or '')}
生产设计说明：{str(version.get('design_description') or '')}"""
    response = await call_llm(LlmChatRequest(stageId=f"asset_image_prompt_{kind}", label=f"生成{kind_label}生图提示词", jsonMode=False, messages=[ChatMessage(role="system", content=system), ChatMessage(role="user", content="输出最终生图提示词。")]))
    prompt = str(((response.get("choices") or [{}])[0].get("message") or {}).get("content") or "").strip()
    if not prompt:
        raise ValueError("文本模型未返回生图提示词")
    version["image_prompt"] = prompt
    return save_series_asset_catalog(root_path, project_id, view["assets"], expected_revision, "生成资产生图提示词")


async def generate_series_asset_image(root_path: Path, project_id: str, kind: str, asset_id: str, version_id: str, expected_revision: int, preset_id: str = "") -> dict[str, Any]:
    view, _asset, version = _require_series_version(root_path, project_id, kind, asset_id, version_id, expected_revision)
    prompt = str(version.get("image_prompt") or "").strip()
    if not prompt:
        raise ValueError("当前资产版本缺少生图提示词")
    image_settings = get_settings().image
    selected_preset_id = preset_id or str(version.get("image_preset_id") or "")
    preset = next((row for row in image_settings.presets if isinstance(row, dict) and str(row.get("id") or "") == selected_preset_id), None)
    images = await generate_image_bytes(
        prompt,
        parameter_override=preset,
        task_context={
            "projectId": project_id,
            "assetKind": kind,
            "assetId": asset_id,
            "versionId": version_id,
            "message": f"正在生成资产 {asset_id} / {version_id}",
        },
    )
    now = datetime.now(timezone.utc).isoformat()
    for index, image_bytes in enumerate(images):
        mime = str(image_bytes.get("mimeType") or "image/png")
        suffix = ".jpg" if "jpeg" in mime else ".webp" if "webp" in mime else ".png"
        stored = store_asset_image_bytes(root_path, project_id, kind, asset_id, f"{asset_id}_{version_id}_{index + 1}{suffix}", image_bytes["bytes"])
        stored["added_at"] = now
        version.setdefault("reference_images", []).insert(0, stored)
        if get_settings().general.assetImageSelectionRule == "latest" or len(version["reference_images"]) == 1:
            version["selected_reference_image"] = stored.get("url") or stored.get("path") or ""
    return save_series_asset_catalog(root_path, project_id, view["assets"], expected_revision, "生成资产候选图")


def _require_series_version(root_path: Path, project_id: str, kind: str, asset_id: str, version_id: str, expected_revision: int):
    if kind not in ASSET_KINDS:
        raise ValueError("不支持的资产类别。")
    view = read_series_asset_catalog(root_path, project_id)
    if int(view["revision"]) != expected_revision:
        raise ValueError("正式资产目录已被其他修改，请刷新后再操作。")
    asset = next((row for row in view["assets"][kind] if row["asset_id"] == asset_id), None)
    if not asset:
        raise ValueError("资产不存在。")
    version = next((row for row in asset.get("versions") or [] if row["version_id"] == version_id), None)
    if not version:
        raise ValueError("资产版本不存在。")
    return view, asset, version


def flatten_series_asset_catalog(base: Path) -> list[dict[str, Any]]:
    catalog = read_json(base / CATALOG_RELATIVE_PATH, None)
    if not isinstance(catalog, dict) or not isinstance(catalog.get("assets"), dict):
        return []
    assets = _validate_assets(catalog.get("assets"), None)
    rows: list[dict[str, Any]] = []
    for kind in ASSET_KINDS:
        for asset in assets[kind]:
            for version in asset.get("versions") or []:
                selected_image = str(version.get("selected_reference_image") or "")
                if not selected_image:
                    images = version.get("reference_images") or []
                    if images and isinstance(images[0], dict):
                        selected_image = str(images[0].get("url") or images[0].get("path") or "")
                rows.append({
                    "kind": kind,
                    "assetId": asset["asset_id"],
                    "versionId": version["version_id"],
                    "name": asset["name"],
                    "displayName": asset["name"],
                    "versionName": version["name"],
                    "description": str(version.get("design_description") or version.get("brief_description") or asset.get("basic_description") or ""),
                    "referenceImage": selected_image,
                    "status": "confirmed",
                    "aliases": list(dict.fromkeys([asset["name"], *(asset.get("aliases") or [])])),
                })
    return rows


def _validate_assets(value: Any, current: dict[str, list[dict[str, Any]]] | None) -> dict[str, list[dict[str, Any]]]:
    if not isinstance(value, dict):
        raise ValueError("正式资产目录缺少 assets。")
    result: dict[str, list[dict[str, Any]]] = {}
    all_asset_ids: set[str] = set()
    all_version_ids: set[str] = set()
    for kind in ASSET_KINDS:
        rows = value.get(kind)
        if not isinstance(rows, list):
            raise ValueError(f"正式资产目录缺少 {kind} 列表。")
        normalized: list[dict[str, Any]] = []
        for raw in rows:
            if not isinstance(raw, dict):
                raise ValueError(f"{kind} 中存在无效资产。")
            asset = json.loads(json.dumps(raw, ensure_ascii=False))
            asset_id = str(asset.get("asset_id") or "").strip()
            name = str(asset.get("name") or "").strip()
            if not asset_id or not name:
                raise ValueError(f"{kind} 资产必须包含 asset_id 和 name。")
            if asset_id in all_asset_ids:
                raise ValueError(f"资产 ID 重复：{asset_id}")
            all_asset_ids.add(asset_id)
            aliases = asset.get("aliases") or []
            if not isinstance(aliases, list):
                raise ValueError(f"资产 {asset_id} 的 aliases 必须是列表。")
            asset["aliases"] = list(dict.fromkeys(str(item).strip() for item in aliases if str(item).strip() and str(item).strip() != name))
            asset["name"] = name
            asset["basic_description"] = str(asset.get("basic_description") or "").strip()
            versions = asset.get("versions")
            if not isinstance(versions, list) or not versions:
                raise ValueError(f"资产 {asset_id} 至少需要一个版本。")
            for version in versions:
                if not isinstance(version, dict):
                    raise ValueError(f"资产 {asset_id} 包含无效版本。")
                version_id = str(version.get("version_id") or "").strip()
                version_name = str(version.get("name") or "").strip()
                if not version_id or not version_name:
                    raise ValueError(f"资产 {asset_id} 的版本必须包含 version_id 和 name。")
                if version_id in all_version_ids:
                    raise ValueError(f"资产版本 ID 重复：{version_id}")
                all_version_ids.add(version_id)
                version["name"] = version_name
                for key in ("brief_description", "design_description", "version_trigger", "image_prompt", "image_preset_id", "selected_reference_image"):
                    if key in version:
                        version[key] = str(version.get(key) or "").strip()
                version.setdefault("image_prompt", "")
                images = version.get("reference_images")
                if images is not None and not isinstance(images, list):
                    raise ValueError(f"资产版本 {version_id} 的 reference_images 必须是列表。")
            normalized.append(asset)
        result[kind] = normalized
    if current is not None:
        old_assets = {(kind, row["asset_id"]) for kind in ASSET_KINDS for row in current[kind]}
        new_assets = {(kind, row["asset_id"]) for kind in ASSET_KINDS for row in result[kind]}
        old_versions = {(kind, row["asset_id"], version["version_id"]) for kind in ASSET_KINDS for row in current[kind] for version in row.get("versions") or []}
        new_versions = {(kind, row["asset_id"], version["version_id"]) for kind in ASSET_KINDS for row in result[kind] for version in row.get("versions") or []}
        if old_assets != new_assets or old_versions != new_versions:
            raise ValueError("当前页面只允许修订资产内容，不允许新增、删除或更改资产及版本 ID。")
    return result


def _validate_program_owned_fields(
    base: Path,
    current: dict[str, list[dict[str, Any]]],
    next_assets: dict[str, list[dict[str, Any]]],
) -> None:
    current_by_id = {row["asset_id"]: row for kind in ASSET_KINDS for row in current[kind]}
    seen_image_ids: set[str] = set()
    for kind in ASSET_KINDS:
        for asset in next_assets[kind]:
            previous_asset = current_by_id[asset["asset_id"]]
            previous_versions = {row["version_id"]: row for row in previous_asset.get("versions") or []}
            for version in asset.get("versions") or []:
                previous = previous_versions[version["version_id"]]
                old_images = previous.get("reference_images") or []
                new_images = version.get("reference_images") or []
                old_by_id = {str(image.get("id") or ""): image for image in old_images if isinstance(image, dict)}
                new_by_id = {str(image.get("id") or ""): image for image in new_images if isinstance(image, dict)}
                for image_id, old_image in old_by_id.items():
                    if new_by_id.get(image_id) != old_image:
                        raise ValueError("已登记参考图的 ID、文件名、路径和关联不允许修改或移除；删除整个资产或版本时才会清理。")
                for image in new_images:
                    if not isinstance(image, dict):
                        raise ValueError(f"资产版本 {version['version_id']} 包含无效参考图。")
                    image_id = str(image.get("id") or "").strip()
                    if not image_id or image_id in seen_image_ids:
                        raise ValueError("参考图 ID 不能为空或重复。")
                    seen_image_ids.add(image_id)
                    if image_id not in old_by_id:
                        _validate_new_reference_image(base, kind, asset["asset_id"], image)
                selected = str(version.get("selected_reference_image") or "")
                allowed = {
                    str(image.get(field) or "")
                    for image in new_images
                    if isinstance(image, dict)
                    for field in ("url", "path")
                    if str(image.get(field) or "")
                }
                if selected and selected not in allowed:
                    raise ValueError(f"资产版本 {version['version_id']} 的正式参考图不在当前候选图中。")


def _validate_new_reference_image(base: Path, kind: str, asset_id: str, image: dict[str, Any]) -> None:
    relative_text = str(image.get("path") or "").replace("\\", "/")
    relative = Path(relative_text)
    expected_root = (base / "assets" / "candidates" / kind).resolve()
    target = (base / relative).resolve()
    try:
        target.relative_to(expected_root)
    except ValueError as exc:
        raise ValueError("新增参考图必须使用 App 为当前资产生成的候选图路径。") from exc
    if not target.is_file() or not target.name.startswith(f"{asset_id}_"):
        raise ValueError("新增参考图文件不存在，或不属于当前资产。")
    if target.name not in str(image.get("url") or ""):
        raise ValueError("新增参考图 URL 与程序生成的文件路径不一致。")


def _record_manual_revision(
    meta_path: Path,
    meta: dict[str, Any],
    catalog: dict[str, Any],
    changed_refs: list[str],
    change_note: str,
) -> None:
    now = datetime.now(timezone.utc).isoformat()
    current_revision = int(meta.get("manualRevisionCount") or 0)
    revisions = meta.get("manualRevisions") if isinstance(meta.get("manualRevisions"), list) else []
    next_revision = current_revision + 1
    revisions.append({
        "revision": next_revision,
        "changedAt": now,
        "changedBy": "本机用户",
        "changeNote": change_note,
        "changedRefs": changed_refs,
        "artifactDigest": _digest(catalog),
    })
    meta.update({
        "manualRevisionCount": next_revision,
        "lastManualRevisionAt": now,
        "manualRevisions": revisions[-100:],
    })
    write_json(meta_path, meta)


def _remove_unreferenced_images(base: Path, removed_versions: list[dict[str, Any]], assets: dict[str, list[dict[str, Any]]]) -> None:
    retained = {
        str(image.get("path") or "").replace("\\", "/")
        for kind in ASSET_KINDS
        for asset in assets[kind]
        for version in asset.get("versions") or []
        for image in version.get("reference_images") or []
        if isinstance(image, dict) and image.get("path")
    }
    for version in removed_versions:
        for image in version.get("reference_images") or []:
            if not isinstance(image, dict):
                continue
            relative_text = str(image.get("path") or "").replace("\\", "/")
            if not relative_text or relative_text in retained:
                continue
            target = (base / Path(relative_text)).resolve()
            try:
                target.relative_to((base / "assets").resolve())
            except ValueError:
                continue
            target.unlink(missing_ok=True)


def _invalidate_asset_dependents(base: Path, asset_id: str, version_id: str) -> None:
    for filename, list_key in (("asset_usage.json", "assignments"), ("asset_states.json", "events")):
        path = base / filename
        document = read_json(path, None)
        if not isinstance(document, dict) or not isinstance(document.get(list_key), list):
            continue
        document[list_key] = [
            row for row in document[list_key]
            if not (
                str(row.get("assetId") or row.get("asset_id") or "") == asset_id
                and (not version_id or str(row.get("versionId") or row.get("version_id") or "") == version_id)
            )
        ]
        write_json(path, document)
    for path in (
        base / "artifacts" / "series" / "continuity-sheet.json",
        base / "artifacts" / "series" / "continuity-sheet.meta.json",
    ):
        path.unlink(missing_ok=True)
    snapshot_root = base / "artifacts" / "episode_assets"
    if snapshot_root.is_dir():
        shutil.rmtree(snapshot_root)


def _changed_refs(current: dict[str, list[dict[str, Any]]], next_assets: dict[str, list[dict[str, Any]]]) -> list[str]:
    changed: list[str] = []
    for kind in ASSET_KINDS:
        old_by_id = {row["asset_id"]: row for row in current[kind]}
        for row in next_assets[kind]:
            if old_by_id.get(row["asset_id"]) != row:
                changed.append(f"{kind}/{row['asset_id']}")
    return changed


def _digest(value: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
