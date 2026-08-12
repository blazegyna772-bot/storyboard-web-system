from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from server.assets.service import ASSET_KINDS, get_project_base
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
                for key in ("brief_description", "design_description", "version_trigger", "selected_reference_image"):
                    if key in version:
                        version[key] = str(version.get(key) or "").strip()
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
