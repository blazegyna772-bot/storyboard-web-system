from __future__ import annotations

from typing import Any


def build_snapshot_diff(preview: dict[str, Any], host: dict[str, Any]) -> dict[str, Any]:
    """Compare a TypeTale read snapshot with the selected episode preview.

    This function is intentionally read-only. It never attempts to infer or mutate
    TypeTale project files; the returned items are only a human review surface.
    """
    normalized = normalize_host_snapshot(host)
    projects = normalized["projects"]
    connection = normalized["connection"]
    project_name = str(preview.get("project", {}).get("name") or "")
    matching = [item for item in projects if item["name"] == project_name]
    selected = next(iter(matching), None)
    episode_id = str(preview.get("selectedEpisodeId") or "")
    episode = next((item for item in preview.get("episodes", []) if item.get("episodeId") == episode_id), None)
    if episode is None and preview.get("episodes"):
        episode = preview["episodes"][0]

    expected_panels = episode.get("panels", []) if isinstance(episode, dict) else []
    actual_panels = normalized["panels"]
    expected_names = [str(item.get("paperwork") or "") for item in expected_panels]
    actual_names = [str(item.get("paperwork") or item.get("unique_name") or "") for item in actual_panels]
    differences: list[dict[str, Any]] = []
    if not selected:
        differences.append({"code": "target_project_missing", "severity": "blocker", "message": f"字字中未找到同名项目：{project_name or '未命名项目'}"})
    if selected and len(actual_panels) != len(expected_panels):
        differences.append({"code": "panel_count_changed", "severity": "warning", "message": f"panel 数量：目标 {len(expected_panels)}，字字 {len(actual_panels)}。"})
    for index, expected in enumerate(expected_names):
        if index >= len(actual_names):
            break
        if expected and actual_names[index] and expected != actual_names[index]:
            differences.append({"code": "panel_text_changed", "severity": "warning", "panelIndex": index + 1, "message": f"第 {index + 1} 个 panel 文案已变化。"})
    return {
        "mode": "preview_only",
        "connection": connection,
        "targetProject": selected,
        "summary": {
            "projectFound": bool(selected),
            "expectedPanelCount": len(expected_panels),
            "actualPanelCount": len(actual_panels),
            "differenceCount": len(differences),
        },
        "differences": differences,
        "snapshot": normalized,
    }


def normalize_host_snapshot(host: Any) -> dict[str, Any]:
    source = host if isinstance(host, dict) else {}
    return {
        "connection": source.get("connection") if isinstance(source.get("connection"), dict) else {},
        "projects": normalize_list(source.get("projects"), ("projects", "data")),
        "panels": normalize_list(source.get("panels"), ("panels", "data")),
        "entities": {
            key: normalize_list((source.get("entities") or {}).get(key), ("entities", "data"))
            for key in ("character", "location", "item")
        },
    }


def normalize_list(value: Any, keys: tuple[str, ...]) -> list[dict[str, Any]]:
    if isinstance(value, dict):
        for key in keys:
            if isinstance(value.get(key), list):
                value = value[key]
                break
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, dict)]
