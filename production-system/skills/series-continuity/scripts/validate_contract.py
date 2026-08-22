#!/usr/bin/env python3
"""Validate series-continuity task, candidate, or formal sheet contracts."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry, Resource


SCHEMAS = {
    "task": "series-continuity-task.schema.json",
    "candidate": "series-continuity-candidate.schema.json",
    "sheet": "continuity-sheet.schema.json",
}


def load_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"{path.name} 顶层必须是对象")
    return value


def schema_registry(reference_dir: Path) -> Registry:
    registry = Registry()
    for path in reference_dir.glob("*.schema.json"):
        schema = load_json(path)
        schema_id = schema.get("$id")
        if schema_id:
            registry = registry.with_resource(schema_id, Resource.from_contents(schema))
    return registry


def asset_index(catalog: dict[str, Any]) -> tuple[dict[str, str], dict[str, tuple[str, str]]]:
    assets: dict[str, str] = {}
    versions: dict[str, tuple[str, str]] = {}
    kind_by_group = {"characters": "character", "scenes": "scene", "props": "prop"}
    for group, kind in kind_by_group.items():
        for asset in catalog.get("assets", {}).get(group, []):
            asset_id = asset["asset_id"]
            assets[asset_id] = kind
            for version in asset.get("versions", []):
                versions[version["version_id"]] = (asset_id, kind)
    return assets, versions


def all_scenes(kind: str, data: dict[str, Any]) -> list[dict[str, Any]]:
    if kind == "candidate":
        return [*data["changes"]["append_scenes"], *data["changes"]["replace_scenes"]]
    if kind == "sheet":
        return data["scenes"]
    return []


def check_usage(
    usage: dict[str, Any], expected_kind: str, scene: dict[str, Any], characters: set[str],
    assets: dict[str, str] | None, versions: dict[str, tuple[str, str]] | None
) -> None:
    asset_id = usage["asset_id"]
    version_id = usage["version_id"]
    if assets is not None:
        if assets.get(asset_id) != expected_kind:
            raise ValueError(f"{scene['scene_id']} 引用了未知或类别错误的资产 {asset_id}")
        if versions.get(version_id) != (asset_id, expected_kind):
            raise ValueError(f"{scene['scene_id']} 的版本 {version_id} 不属于 {asset_id}")
    state = usage.get("state_at_end") or {}
    for key, value in state.items():
        if isinstance(value, str) and not value.strip():
            raise ValueError(f"{scene['scene_id']} 的 {asset_id} 场末状态不能是空字符串")
    if expected_kind == "prop":
        holder = state.get("holder_asset_id")
        if holder is not None and holder not in characters:
            raise ValueError(f"{scene['scene_id']} 的 {asset_id} 持有人 {holder} 不在本场人物中")


def semantic_validate(
    kind: str, data: dict[str, Any], catalog: dict[str, Any] | None, prior_sheet: dict[str, Any] | None
) -> None:
    if kind == "task":
        return
    assets, versions = asset_index(catalog) if catalog else (None, None)
    scenes = all_scenes(kind, data)
    seen_scene_ids: set[str] = set()
    seen_orders: set[int] = set()
    for scene in scenes:
        scene_id = scene["scene_id"]
        if scene_id in seen_scene_ids:
            raise ValueError(f"场次重复：{scene_id}")
        seen_scene_ids.add(scene_id)
        if scene["scene_order"] in seen_orders:
            raise ValueError(f"scene_order 重复：{scene['scene_order']}")
        seen_orders.add(scene["scene_order"])
        if not scene_id.startswith(f"{scene['episode_id']}-SC"):
            raise ValueError(f"{scene_id} 与 episode_id 不一致")
        character_ids = [row["asset_id"] for row in scene["characters"]]
        if len(character_ids) != len(set(character_ids)):
            raise ValueError(f"{scene_id} 存在重复人物资产")
        prop_ids = [row["asset_id"] for row in scene["props"]]
        if len(prop_ids) != len(set(prop_ids)):
            raise ValueError(f"{scene_id} 存在重复道具资产")
        characters = set(character_ids)
        check_usage(scene["scene_setting"], "scene", scene, characters, assets, versions)
        for usage in scene["characters"]:
            check_usage(usage, "character", scene, characters, assets, versions)
        for usage in scene["props"]:
            check_usage(usage, "prop", scene, characters, assets, versions)
        ids_in_scene = {scene["scene_setting"]["asset_id"], *character_ids, *prop_ids}
        for relation in scene.get("spatial_relations") or []:
            if relation["subject_asset_id"] not in ids_in_scene:
                raise ValueError(f"{scene_id} 的空间关系主体不在本场资产中")
            reference = relation.get("reference_asset_id")
            if reference is not None and reference not in ids_in_scene:
                raise ValueError(f"{scene_id} 的空间关系对象不在本场资产中")
            if not str(relation.get("description") or "").strip():
                raise ValueError(f"{scene_id} 的空间关系描述不能为空")

    if kind == "candidate":
        expected = set(data["source_context"]["expected_scene_ids"])
        mode = data["mode"]
        if mode == "revision":
            expected = set(data["source_context"].get("revision_scene_ids") or [])
        if seen_scene_ids != expected:
            missing = sorted(expected - seen_scene_ids)
            extra = sorted(seen_scene_ids - expected)
            raise ValueError(f"候选场次范围不一致：缺少={missing}，越界={extra}")
        if prior_sheet:
            prior_ids = {row["scene_id"] for row in prior_sheet["scenes"]}
            append_ids = {row["scene_id"] for row in data["changes"]["append_scenes"]}
            replace_ids = {row["scene_id"] for row in data["changes"]["replace_scenes"]}
            if mode == "incremental" and prior_ids & append_ids:
                raise ValueError("incremental 不能追加已存在场次")
            if mode == "revision" and not replace_ids.issubset(prior_ids):
                raise ValueError("revision 只能替换正式表中存在的场次")
            if mode == "revision" and replace_ids != expected:
                raise ValueError("revision 必须完整覆盖 App 锁定的修订场次")
            affected = set(data["changes"].get("affected_following_scene_ids") or [])
            if mode == "revision":
                max_order = max((row["scene_order"] for row in scenes if row["scene_id"] in replace_ids), default=0)
                prior_by_id = {row["scene_id"]: row for row in prior_sheet["scenes"]}
                invalid = [scene_id for scene_id in affected if scene_id not in prior_by_id or prior_by_id[scene_id]["scene_order"] <= max_order]
                if invalid:
                    raise ValueError(f"affected_following_scene_ids 必须是修订范围之后的场次：{invalid}")

    if kind == "sheet":
        orders = [row["scene_order"] for row in scenes]
        if orders != sorted(orders):
            raise ValueError("正式场记表必须按 scene_order 排序")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--kind", choices=SCHEMAS, required=True)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--asset-catalog", type=Path)
    parser.add_argument("--prior-sheet", type=Path)
    args = parser.parse_args()

    reference_dir = Path(__file__).resolve().parent.parent / "references"
    schema = load_json(reference_dir / SCHEMAS[args.kind])
    data = load_json(args.input)
    validator = Draft202012Validator(schema, registry=schema_registry(reference_dir), format_checker=FormatChecker())
    errors = sorted(validator.iter_errors(data), key=lambda error: list(error.absolute_path))
    if errors:
        details = "\n".join(f"- {'/'.join(map(str, error.absolute_path)) or '<root>'}: {error.message}" for error in errors)
        raise SystemExit(f"结构校验失败：\n{details}")

    catalog = load_json(args.asset_catalog) if args.asset_catalog else None
    prior_sheet = load_json(args.prior_sheet) if args.prior_sheet else None
    semantic_validate(args.kind, data, catalog, prior_sheet)
    print(f"series continuity {args.kind} valid: {args.input}")


if __name__ == "__main__":
    main()
