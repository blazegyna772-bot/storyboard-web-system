#!/usr/bin/env python3
"""Render a series-continuity candidate as a Chinese review document."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


MODE_LABELS = {"initial": "首次全集顺场", "incremental": "新增剧本追加", "revision": "显式场记修订"}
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


def anchor_state(usage: dict[str, Any]) -> dict[str, Any]:
    anchor = usage.get("state_anchor")
    if not isinstance(anchor, dict):
        return {}
    state = anchor.get("state_delta")
    return state if isinstance(state, dict) else {}


def scene_lines(scene: dict[str, Any], assets: dict[str, str], versions: dict[str, str], action_label: str) -> list[str]:
    setting = scene["scene_setting"]
    props = scene["props"]
    held_by: dict[str, list[str]] = {}
    for prop in props:
        holder = anchor_state(prop).get("holder_asset_id")
        if holder:
            held_by.setdefault(holder, []).append(named(prop["asset_id"], assets))

    lines = [
        f"## {scene['scene_id']}｜{scene['scene_title']}",
        "",
        f"- **处理：** {action_label}",
        f"- **全局顺序：** {scene['scene_order']}",
        f"- **剧本来源：** {scene['source_ref']}，共 {scene['script_unit_count']} 个顺序单元",
        f"- **主场景：** {named(setting['asset_id'], assets)} / {named(setting['version_id'], versions)}",
        f"- **本场状态锚点：** {cell(anchor_state(setting).get('intrinsic_state'))}",
        "",
        "### 人物入场",
        "",
        "| 人物 | 入场版本 | 可见持续状态 | 入场位置 | 入场持有物 |",
        "| --- | --- | --- | --- | --- |",
    ]
    if scene["characters"]:
        for usage in scene["characters"]:
            state = anchor_state(usage)
            held = "、".join(held_by.get(usage["asset_id"], [])) or "无"
            lines.append(
                f"| {cell(named(usage['asset_id'], assets))} | {cell(named(usage['version_id'], versions))} | "
                f"{cell(state.get('intrinsic_state'))} | {cell(state.get('location'))} | {cell(held)} |"
            )
    else:
        lines.append("| 本场无人物资产 | - | - | - | - |")

    lines.extend(["", "### 道具入场", "", "| 道具 | 入场版本 | 临时状态 | 持有人 | 位置 |", "| --- | --- | --- | --- | --- |"])
    if props:
        for usage in props:
            state = anchor_state(usage)
            lines.append(
                f"| {cell(named(usage['asset_id'], assets))} | {cell(named(usage['version_id'], versions))} | "
                f"{cell(state.get('intrinsic_state'))} | {cell(named(state.get('holder_asset_id'), assets))} | {cell(state.get('location'))} |"
            )
    else:
        lines.append("| 本场无道具资产 | - | - | - | - |")

    events: list[tuple[int, str, str, dict[str, Any]]] = []
    for kind, usages in (("场景", [setting]), ("人物", scene["characters"]), ("道具", props)):
        for usage in usages:
            for event in usage["events"]:
                events.append((event["after_script_order"], kind, usage["asset_id"], event))
    events.sort(key=lambda row: (row[0], row[3]["event_id"]))
    lines.extend(["", "### 场内连续性事件", "", "| 顺序后 | 资产 | 类型 | 生效结果 | 原因 |", "| --- | --- | --- | --- | --- |"])
    if events:
        for order, kind, asset_id, event in events:
            if event["event_type"] == "version_change":
                event_type = "版本切换"
                result = named(event["version_id"], versions)
            else:
                event_type = "临时状态变化"
                result = "；".join(f"{key}={cell(value)}" for key, value in event["state_delta"].items())
            lines.append(
                f"| {order} | {cell(kind + '·' + named(asset_id, assets))} | {event_type} | {cell(result)} | {cell(event['reason'])} |"
            )
    else:
        lines.append("| - | 本场无持续事件 | - | - | - |")

    lines.extend(["", "### 依据摘录", ""])
    setting_evidence = (setting.get("state_anchor") or {}).get("evidence") or []
    if setting_evidence:
        lines.append(f"- 主场景锚点：{evidence_text(setting_evidence)}")
    for usage in scene["characters"]:
        evidence = (usage.get("state_anchor") or {}).get("evidence") or []
        if evidence:
            lines.append(f"- {named(usage['asset_id'], assets)} 锚点：{evidence_text(evidence)}")
    for usage in props:
        evidence = (usage.get("state_anchor") or {}).get("evidence") or []
        if evidence:
            lines.append(f"- {named(usage['asset_id'], assets)} 锚点：{evidence_text(evidence)}")
    for _, _, asset_id, event in events:
        lines.append(f"- {event['event_id']} · {named(asset_id, assets)}：{evidence_text(event['evidence'])}")
    lines.append("")
    return lines


def render(candidate: dict[str, Any], catalog: dict[str, Any] | None) -> list[str]:
    assets, versions = asset_names(catalog)
    source = candidate["source_context"]
    lines = [
        "# 全集场记与顺场表：中文审核页",
        "",
        "> 本页只在阻断冲突或排障时生成，展示本场版本、稀疏状态锚点和场内持续变化。",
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
            "| 稀疏状态锚点 | `state_anchor.state_delta` |",
            "| 场内顺序 | `after_script_order` |",
            "| 版本或状态事件 | `events` |",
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
