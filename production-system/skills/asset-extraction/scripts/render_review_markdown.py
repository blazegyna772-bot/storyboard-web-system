#!/usr/bin/env python3
"""Render an asset-extraction candidate as a Chinese review document."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


KIND_LABELS = {"characters": "人物", "scenes": "场景", "props": "道具"}
TYPE_LABELS = {"character": "人物", "scene": "场景", "prop": "道具"}
ACTION_LABELS = {"create_asset": "新建资产", "add_aliases": "补充别名", "create_version": "新增版本"}
SOURCE_LABELS = {"explicit": "剧本明确", "certain_inference": "确定性推断", "art_design": "美术设计补足"}


def load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def location(item: dict[str, Any]) -> str:
    parts = [item.get("episode_id", ""), item.get("scene_id", "")]
    position = " ".join(part for part in parts if part)
    source_ref = item.get("source_ref", "")
    return f"{position}（{source_ref}）" if position else source_ref


def render_sources(items: list[dict[str, Any]]) -> list[str]:
    lines: list[str] = []
    for item in items:
        label = SOURCE_LABELS[item["source_type"]]
        lines.append(f"- {label}｜{location(item['location'])}：{item['note']}")
    return lines or ["- 未提供依据。"]


def render_version(version: dict[str, Any], heading_level: int = 4) -> list[str]:
    heading = "#" * heading_level
    lines = [
        f"{heading} {version['name']}（{version['version_id']}）",
        "",
        f"**首次出现：** {location(version['first_seen'])}",
        "",
        f"**为什么单独建版：** {version['version_trigger'] or '初始默认形态'}",
        "",
        f"**快速识别：** {version['brief_description']}",
        "",
        f"**完整生产设计：** {version['design_description']}",
        "",
    ]
    views = version.get("production_views")
    if views:
        lines.extend(["**人物生产视图：**", ""])
        if views.get("selection_closeup"):
            lines.append(f"- 近景选角：{views['selection_closeup']}")
        if views.get("full_body_reference"):
            lines.append(f"- 全身定妆：{views['full_body_reference']}")
        lines.append("")
    lines.extend(["**依据：**", "", *render_sources(version["sources"]), ""])
    return lines


def render_asset(asset: dict[str, Any], heading_level: int = 3) -> list[str]:
    heading = "#" * heading_level
    aliases = "、".join(asset["aliases"]) or "无"
    lines = [
        f"{heading} {asset['name']}（{asset['asset_id']}）",
        "",
        f"**别名：** {aliases}",
        "",
        f"**跨版本稳定身份：** {asset['basic_description']}",
        "",
        f"**首次出现：** {location(asset['first_seen'])}",
        "",
        "**资产身份依据：**",
        "",
        *render_sources(asset["sources"]),
        "",
        "**版本：**",
        "",
    ]
    for version in asset["versions"]:
        lines.extend(render_version(version, heading_level + 1))
    return lines


def render_change(change: dict[str, Any]) -> list[str]:
    action = change["action"]
    if action == "create_asset":
        lines = [f"**处理：** {ACTION_LABELS[action]}。{change['reason']}", ""]
        lines.extend(render_asset(change["asset"], 3))
        return lines
    if action == "add_aliases":
        positions = "、".join(location(item) for item in change["source_locations"])
        return [
            f"### {change['target_asset_id']}｜补充别名",
            "",
            f"**新增别名：** {'、'.join(change['aliases'])}",
            "",
            f"**判断理由：** {change['reason']}",
            "",
            f"**核对位置：** {positions}",
            "",
        ]
    lines = [
        f"### {change['target_asset_id']}｜新增版本",
        "",
        f"**判断理由：** {change['reason']}",
        "",
    ]
    lines.extend(render_version(change["version"], 4))
    return lines


def render_candidate(candidate: dict[str, Any]) -> list[str]:
    source = candidate["source_context"]
    mode = "首次全集提取" if candidate["mode"] == "initial" else "新增剧本继承"
    lines = [
        "# 全集资产提取：中文审核页",
        "",
        "> 只审核本页的资产身份、别名、版本边界和生产描述。确认后程序才会写入正式资产目录；逐场使用和状态不在本页处理。",
        "",
        "## 本次范围",
        "",
        f"- **执行模式：** {mode}",
        f"- **前情覆盖：** {'、'.join(source['prior_coverage']) or '无'}",
        f"- **本次剧本：** {'、'.join(source['current_coverage'])}",
        f"- **用户要求：** {source['user_requirements'] or '无额外要求'}",
        "",
    ]
    for kind, label in KIND_LABELS.items():
        changes = candidate["changes"][kind]
        lines.extend([f"## {label}资产变更", ""])
        if not changes:
            lines.extend([f"本次没有需要写入正式目录的{label}资产变更。", ""])
        for change in changes:
            lines.extend(render_change(change))

    lines.extend(["## 必须由用户决定的冲突", ""])
    conflicts = candidate["conflicts"]
    if not conflicts:
        lines.extend(["本次没有发现需要人工决定的资产冲突。", ""])
    for conflict in conflicts:
        positions = "、".join(location(item) for item in conflict["source_locations"])
        lines.extend(
            [
                f"### {conflict['conflict_id']}｜{TYPE_LABELS[conflict['asset_type']]}",
                "",
                f"**涉及对象：** {'、'.join(conflict['target_refs'])}",
                "",
                f"**发现了什么：** {conflict['finding']}",
                "",
                f"**会影响什么：** {conflict['impact']}",
                "",
                f"**Agent 建议：** {conflict['recommendation']}",
                "",
                f"**请你决定：** {conflict['review_question']}",
                "",
                f"**核对位置：** {positions}",
                "",
            ]
        )

    verification = candidate["verification"]
    lines.extend(
        [
            "## 完成性核验",
            "",
            "- 已分别完成人物、场景、道具三个分类 Session。",
            "- 已在独立总核验 Session 中重新读取剧本并核对身份、别名、版本和跨类别混入。",
            f"- **核验备注：** {verification['notes'] or '无'}",
            "",
            "---",
            "",
            "# 程序字段对照（无需审核）",
            "",
            "| 中文栏目 | 程序字段 |",
            "| --- | --- |",
            "| 正式名称 | `name` |",
            "| 别名 | `aliases` |",
            "| 跨版本稳定身份 | `basic_description` |",
            "| 快速识别 | `brief_description` |",
            "| 完整生产设计 | `design_description` |",
            "| 建版原因 | `version_trigger` |",
            "| 依据 | `sources` |",
            "| 人工冲突 | `conflicts` |",
            "",
        ]
    )
    return lines


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--candidate", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.write_text("\n".join(render_candidate(load_json(args.candidate))), encoding="utf-8")


if __name__ == "__main__":
    main()
