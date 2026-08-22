#!/usr/bin/env python3
"""Render a series-continuity candidate as a Chinese review document."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


MODE_LABELS = {"initial": "首次全集场记", "incremental": "新增剧本追加", "revision": "显式场记修订"}
CONFLICT_LABELS = {
    "missing_asset": "资产缺失",
    "missing_version": "版本缺失",
    "ambiguous_identity": "资产身份不明确",
    "ambiguous_version": "资产版本不明确",
    "continuity_break": "连续性断裂",
    "missing_scene": "场次缺失",
    "source_ambiguity": "原文依据不明确",
}


def load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def cell(value: Any) -> str:
    if value is None:
        return "无"
    text = str(value).strip()
    return (text or "无").replace("|", "\\|").replace("\n", " ")


def asset_names(catalog: dict[str, Any] | None) -> tuple[dict[str, str], dict[str, str]]:
    assets: dict[str, str] = {}
    versions: dict[str, str] = {}
    if not catalog:
        return assets, versions
    for rows in catalog.get("assets", {}).values():
        for row in rows:
            assets[row["asset_id"]] = row.get("name", row["asset_id"])
            for version in row.get("versions", []):
                versions[version["version_id"]] = version.get("name", version["version_id"])
    return assets, versions


def named(ref: str | None, names: dict[str, str]) -> str:
    if not ref:
        return "无"
    return f"{names.get(ref, ref)}（{ref}）"


def evidence_text(items: list[dict[str, Any]]) -> str:
    rendered: list[str] = []
    labels = {"screenplay": "剧本", "inherited": "继承", "manual_revision": "人工修订"}
    for item in items:
        position = item.get("scene_id") or item.get("source_ref")
        if item.get("script_order"):
            position = f"{position}#{item['script_order']}"
        quote = item.get("source_quote", "")
        detail = f"：{quote}" if quote else f"：{item['note']}"
        rendered.append(f"{labels[item['source_type']]} {position}{detail}")
    return "；".join(rendered)


def end_state(usage: dict[str, Any]) -> dict[str, Any]:
    state = usage.get("state_at_end")
    return state if isinstance(state, dict) else {}


def scene_lines(scene: dict[str, Any], assets: dict[str, str], versions: dict[str, str], action_label: str) -> list[str]:
    setting = scene["scene_setting"]
    props = scene["props"]
    held_by: dict[str, list[str]] = {}
    for prop in props:
        holder = end_state(prop).get("holder_asset_id")
        if holder:
            held_by.setdefault(holder, []).append(named(prop["asset_id"], assets))

    lines = [
        f"## {scene['scene_id']}｜{scene['scene_title']}",
        "",
        f"- **处理：** {action_label}",
        f"- **全局顺序：** {scene['scene_order']}",
        f"- **剧本来源：** {scene['source_ref']}，共 {scene['script_unit_count']} 个顺序单元",
        f"- **主场景：** {named(setting['asset_id'], assets)} / {named(setting['version_id'], versions)}",
        f"- **时间关系：** {scene.get('time_relation', 'unknown')}",
        "",
        "### 人物场末状态",
        "",
        "| 人物 | 场末版本 | 可见持续状态 | 场末位置 | 场末持有物 |",
        "| --- | --- | --- | --- | --- |",
    ]
    if scene["characters"]:
        for usage in scene["characters"]:
            state = end_state(usage)
            held = "、".join(held_by.get(usage["asset_id"], [])) or "无"
            lines.append(
                f"| {cell(named(usage['asset_id'], assets))} | {cell(named(usage['version_id'], versions))} | "
                f"{cell(state.get('intrinsic_state'))} | {cell(state.get('location'))} | {cell(held)} |"
            )
    else:
        lines.append("| 本场无人物资产 | - | - | - | - |")

    lines.extend(["", "### 道具场末状态", "", "| 道具 | 场末版本 | 场末状态 | 持有人 | 位置 |", "| --- | --- | --- | --- | --- |"])
    if props:
        for usage in props:
            state = end_state(usage)
            lines.append(
                f"| {cell(named(usage['asset_id'], assets))} | {cell(named(usage['version_id'], versions))} | "
                f"{cell(state.get('intrinsic_state'))} | {cell(named(state.get('holder_asset_id'), assets))} | {cell(state.get('location'))} |"
            )
    else:
        lines.append("| 本场无道具资产 | - | - | - | - |")

    lines.extend(["", "### 明确空间关系", "", "| 主体 | 关系 | 对象/位置 | 描述 |", "| --- | --- | --- | --- |"])
    relations = scene.get("spatial_relations") or []
    if relations:
        for relation in relations:
            reference = named(relation.get("reference_asset_id"), assets) if relation.get("reference_asset_id") else relation.get("relation", "无")
            lines.append(f"| {cell(named(relation.get('subject_asset_id'), assets))} | {cell(relation.get('relation'))} | {cell(reference)} | {cell(relation.get('description'))} |")
    else:
        lines.append("| - | 本场没有明确空间关系 | - | - |")

    lines.extend(["", "### 依据摘录", ""])
    setting_evidence = setting.get("evidence") or []
    if setting_evidence:
        lines.append(f"- 主场景场末事实：{evidence_text(setting_evidence)}")
    for usage in scene["characters"]:
        evidence = usage.get("evidence") or []
        if evidence:
            lines.append(f"- {named(usage['asset_id'], assets)} 场末事实：{evidence_text(evidence)}")
    for usage in props:
        evidence = usage.get("evidence") or []
        if evidence:
            lines.append(f"- {named(usage['asset_id'], assets)} 场末事实：{evidence_text(evidence)}")
    lines.append("")
    return lines


def render(candidate: dict[str, Any], catalog: dict[str, Any] | None) -> list[str]:
    assets, versions = asset_names(catalog)
    source = candidate["source_context"]
    lines = [
        "# 全集场记：中文审核页",
        "",
        "> 本页只在阻断冲突或排障时生成，展示本场资产、场末版本、场末事实和明确空间关系。",
        "",
        "## 本次范围",
        "",
        f"- **执行模式：** {MODE_LABELS[candidate['mode']]}",
        f"- **前情覆盖：** {'、'.join(source['prior_coverage']) or '无'}",
        f"- **本次覆盖：** {'、'.join(source['current_coverage'])}",
        f"- **预计场次：** {'、'.join(source['expected_scene_ids'])}",
        f"- **用户要求：** {source['user_requirements'] or '无额外要求'}",
        "",
    ]
    if candidate["mode"] == "revision":
        lines.extend([f"- **修订原因：** {source['revision_reason']}", ""])

    for scene in candidate["changes"]["append_scenes"]:
        lines.extend(scene_lines(scene, assets, versions, "新增场次"))
    for scene in candidate["changes"]["replace_scenes"]:
        lines.extend(scene_lines(scene, assets, versions, "替换已有场次"))

    affected = candidate["changes"]["affected_following_scene_ids"]
    lines.extend(["## 后续影响范围", "", "、".join(affected) if affected else "本次没有额外待复核的后续场次。", ""])

    lines.extend(["## 待人工处理", ""])
    if not candidate["conflicts"]:
        lines.extend(["本次没有待人工决定的连续性问题。", ""])
    for conflict in candidate["conflicts"]:
        level = "需要用户决定" if conflict["blocking"] else "非阻断记录"
        lines.extend(
            [
                f"### {conflict['conflict_id']}｜{CONFLICT_LABELS[conflict['conflict_type']]}｜{level}",
                "",
                f"- **涉及场次：** {'、'.join(conflict['scene_ids'])}",
                f"- **涉及对象：** {'、'.join(conflict['target_refs'])}",
                f"- **发现：** {conflict['finding']}",
                f"- **影响：** {conflict['impact']}",
                f"- **场记建议：** {conflict['recommendation']}",
                f"- **请你决定：** {conflict['review_question']}",
                f"- **依据：** {evidence_text(conflict['evidence'])}",
                "",
            ]
        )

    lines.extend(
        [
            "---",
            "",
            "# 程序字段对照（无需审核）",
            "",
            "| 中文栏目 | 程序字段 |",
            "| --- | --- |",
            "| 资产身份 | `asset_id` |",
            "| 本场版本 | `version_id` |",
            "| 场末状态 | `state_at_end` |",
            "| 时间关系 | `time_relation` |",
            "| 空间关系 | `spatial_relations` |",
            "| 道具持有人 | `holder_asset_id` |",
            "| 原文或继承依据 | `evidence` |",
            "",
        ]
    )
    return lines


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--candidate", type=Path, required=True)
    parser.add_argument("--asset-catalog", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    catalog = load_json(args.asset_catalog) if args.asset_catalog else None
    args.output.write_text("\n".join(render(load_json(args.candidate), catalog)), encoding="utf-8")


if __name__ == "__main__":
    main()
