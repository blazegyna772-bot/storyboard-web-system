#!/usr/bin/env python3
"""Apply a confirmed series-continuity candidate to the formal sheet."""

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


def formal_event(event: dict[str, Any]) -> dict[str, Any]:
    keys = ("event_id", "after_script_order", "event_type", "version_id", "state_delta")
    return {key: deepcopy(event[key]) for key in keys if key in event}


def formal_usage(usage: dict[str, Any]) -> dict[str, Any]:
    return {
        "asset_id": usage["asset_id"],
        "start_version_id": usage["start_version_id"],
        "start_state": deepcopy(usage["start_state"]),
        "events": [formal_event(event) for event in usage.get("events", [])],
    }


def formal_scene(scene: dict[str, Any]) -> dict[str, Any]:
    return {
        "scene_id": scene["scene_id"],
        "episode_id": scene["episode_id"],
        "scene_order": scene["scene_order"],
        "scene_title": scene["scene_title"],
        "script_unit_count": scene["script_unit_count"],
        "scene_setting": formal_usage(scene["scene_setting"]),
        "characters": [formal_usage(row) for row in scene.get("characters", [])],
        "props": [formal_usage(row) for row in scene.get("props", [])],
    }


def materialize(
    candidate: dict[str, Any], existing: dict[str, Any] | None, candidate_ref: str, confirmed_by: str, confirmed_at: str
) -> dict[str, Any]:
    if not candidate["verification"]["ready_for_confirmation"]:
        raise ValueError("候选尚未标记为可确认")
    if any(row["blocking"] for row in candidate["conflicts"]):
        raise ValueError("候选仍有阻断问题")

    mode = candidate["mode"]
    if mode == "initial":
        if existing is not None:
            raise ValueError("initial 不得覆盖已有正式顺场表")
        result = {
            "schema_version": "0.1",
            "project_id": candidate["project_id"],
            "scenes": [formal_scene(row) for row in candidate["changes"]["append_scenes"]],
        }
        return result

    if existing is None:
        raise ValueError(f"{mode} 必须提供已有正式顺场表")
    if existing.get("project_id") != candidate["project_id"]:
        raise ValueError("候选与正式顺场表 project_id 不一致")
    result = {
        "schema_version": "0.1",
        "project_id": existing["project_id"],
        "scenes": [formal_scene(row) for row in existing["scenes"]],
    }

    if mode == "incremental":
        existing_ids = {row["scene_id"] for row in result["scenes"]}
        appended = candidate["changes"]["append_scenes"]
        if any(row["scene_id"] in existing_ids for row in appended):
            raise ValueError("incremental 不得覆盖已有场次")
        if result["scenes"] and appended and min(row["scene_order"] for row in appended) <= max(row["scene_order"] for row in result["scenes"]):
            raise ValueError("incremental 只能追加到现有场次之后")
        result["scenes"].extend(formal_scene(row) for row in appended)
    elif mode == "revision":
        replacements = {row["scene_id"]: row for row in candidate["changes"]["replace_scenes"]}
        existing_ids = {row["scene_id"] for row in result["scenes"]}
        if not set(replacements).issubset(existing_ids):
            raise ValueError("revision 只能替换已有场次")
        result["scenes"] = [formal_scene(replacements.get(row["scene_id"], row)) for row in result["scenes"]]
    else:
        raise ValueError(f"未知模式：{mode}")

    return result


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--candidate", type=Path, required=True)
    parser.add_argument("--existing", type=Path)
    parser.add_argument("--candidate-ref")
    parser.add_argument("--confirmed-by", required=True)
    parser.add_argument("--confirmed-at", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    candidate = load_json(args.candidate)
    existing = load_json(args.existing) if args.existing else None
    candidate_ref = args.candidate_ref or args.candidate.as_posix()
    result = materialize(candidate, existing, candidate_ref, args.confirmed_by, args.confirmed_at)
    write_json(args.output, result)
    print(f"continuity sheet materialized: mode={candidate['mode']}, output={args.output}")


if __name__ == "__main__":
    main()
