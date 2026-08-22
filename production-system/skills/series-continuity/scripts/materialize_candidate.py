"""Apply a confirmed scene-end continuity candidate to the formal sheet."""

from __future__ import annotations

import argparse
import json
from copy import deepcopy
from pathlib import Path
from typing import Any


def load_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"{path.name} 顶层必须是对象")
    return value


def write_json(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def formal_usage(usage: dict[str, Any]) -> dict[str, Any]:
    result = {"asset_id": usage["asset_id"], "version_id": usage["version_id"]}
    if isinstance(usage.get("state_at_end"), dict):
        result["state_at_end"] = deepcopy(usage["state_at_end"])
    return result


def formal_relation(relation: dict[str, Any]) -> dict[str, Any]:
    return {
        key: deepcopy(relation[key])
        for key in ("subject_asset_id", "reference_asset_id", "relation", "description")
        if key in relation
    }


def formal_scene(scene: dict[str, Any]) -> dict[str, Any]:
    result = {
        "scene_id": scene["scene_id"],
        "episode_id": scene["episode_id"],
        "scene_order": scene["scene_order"],
        "scene_title": scene["scene_title"],
        "source_ref": scene["source_ref"],
        "script_unit_count": scene["script_unit_count"],
        "time_relation": scene.get("time_relation", "unknown"),
        "scene_setting": formal_usage(scene["scene_setting"]),
        "characters": [formal_usage(row) for row in scene.get("characters", [])],
        "props": [formal_usage(row) for row in scene.get("props", [])],
    }
    if scene.get("spatial_relations"):
        result["spatial_relations"] = [formal_relation(row) for row in scene["spatial_relations"]]
    return result


def materialize(
    candidate: dict[str, Any], existing: dict[str, Any] | None, candidate_ref: str, confirmed_by: str, confirmed_at: str
) -> dict[str, Any]:
    if any(row.get("blocking") for row in candidate.get("conflicts", [])):
        raise ValueError("候选仍有阻断问题")
    mode = candidate["mode"]
    if mode == "initial":
        if existing is not None:
            raise ValueError("initial 不得覆盖已有正式场记表")
        scenes = [formal_scene(row) for row in candidate["changes"]["append_scenes"]]
        project_id = candidate["project_id"]
    else:
        if existing is None:
            raise ValueError(f"{mode} 必须提供已有正式场记表")
        if existing.get("project_id") != candidate["project_id"]:
            raise ValueError("候选与正式场记表 project_id 不一致")
        scenes = deepcopy(existing["scenes"])
        if mode == "incremental":
            existing_ids = {row["scene_id"] for row in scenes}
            appended = [formal_scene(row) for row in candidate["changes"]["append_scenes"]]
            if any(row["scene_id"] in existing_ids for row in appended):
                raise ValueError("incremental 不得覆盖已有场次")
            if scenes and appended and min(row["scene_order"] for row in appended) <= max(row["scene_order"] for row in scenes):
                raise ValueError("incremental 只能追加到现有场次之后")
            scenes.extend(appended)
        elif mode == "revision":
            replacements = {row["scene_id"]: formal_scene(row) for row in candidate["changes"]["replace_scenes"]}
            existing_ids = {row["scene_id"] for row in scenes}
            if not set(replacements).issubset(existing_ids):
                raise ValueError("revision 只能替换已有场次")
            scenes = [replacements.get(row["scene_id"], row) for row in scenes]
        else:
            raise ValueError(f"未知模式：{mode}")
        project_id = existing["project_id"]
    scenes.sort(key=lambda row: row["scene_order"])
    return {"schema_version": "0.2", "project_id": project_id, "scenes": scenes}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--candidate", type=Path, required=True)
    parser.add_argument("--existing", type=Path)
    parser.add_argument("--candidate-ref", default="")
    parser.add_argument("--confirmed-by", default="本机用户")
    parser.add_argument("--confirmed-at", required=True)
    args = parser.parse_args()
    candidate = load_json(args.candidate)
    existing = load_json(args.existing) if args.existing and args.existing.is_file() else None
    result = materialize(candidate, existing, args.candidate_ref or args.candidate.as_posix(), args.confirmed_by, args.confirmed_at)
    target = args.existing if args.existing else args.candidate.with_name("continuity-sheet.json")
    write_json(target, result)
    print(f"materialized: {target}")


if __name__ == "__main__":
    main()
