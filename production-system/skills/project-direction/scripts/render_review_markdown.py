from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


def load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def source_locations(items: list[dict[str, Any]]) -> str:
    if not items:
        return "未提供具体位置"
    rendered: list[str] = []
    for item in items:
        parts = [item.get("source_ref", "")]
        if item.get("episode_id"):
            parts.append(item["episode_id"])
        if item.get("scene_id"):
            parts.append(item["scene_id"])
        rendered.append(" / ".join(part for part in parts if part))
    return "；".join(rendered)


def build_catalog(manifest: dict[str, Any], current: dict[str, Any]) -> dict[str, str]:
    catalog = {item["package_id"]: item["name"] for item in manifest["packages"]}
    for item in current["custom_style_packages"]:
        catalog[item["package_id"]] = item["name"]
    return catalog


def package_name(package_ref: str, catalog: dict[str, str]) -> str:
    if package_ref not in catalog:
        raise ValueError(f"Unknown style package reference: {package_ref}")
    return f"{catalog[package_ref]}（{package_ref}）"


def render_issues(issues: list[dict[str, Any]]) -> list[str]:
    if not issues:
        return ["本次没有待核问题。", ""]
    lines: list[str] = []
    for index, issue in enumerate(issues, start=1):
        lines.extend(
            [
                f"### 问题 {index}｜{issue['scope']}",
                "",
                f"**发现了什么：** {issue['description']}",
                "",
                f"**会影响什么：** {issue['impact']}",
                "",
                f"**请你确认：** {issue['review_question']}",
                "",
                f"**原文位置：** {source_locations(issue['source_locations'])}",
                "",
            ]
        )
    return lines


def render_selection(selection: dict[str, Any], catalog: dict[str, str]) -> list[str]:
    return [
        f"**当前采用：** {package_name(selection['package_ref'], catalog)}",
        "",
        f"**本项目补充：** {selection['project_adjustment'] or '无额外调整'}",
        "",
    ]


def render_current(current: dict[str, Any], catalog: dict[str, str]) -> list[str]:
    source = current["source_history"][-1]
    lines = [
        f"# 《{current['series_title']}》全集导演定调：中文审核示例",
        "",
        "> 这是供单集分镜导演直接继承的项目导演总指导和导演视听风格，不是分镜稿，也不包含美术、资产、计时或视频参数。",
        "",
        "## 分析范围与用户要求",
        "",
        f"- **覆盖分集：** {source['episode_ids'][0]} 至 {source['episode_ids'][-1]}（共 {len(source['episode_ids'])} 集）",
        f"- **用户要求：** {source['user_requirements'] or '未提交额外要求，由导演依据剧本分析'}",
        "",
        "## 项目导演总指导",
        "",
        current["direction_brief"],
        "",
        "## 当前导演视听风格包",
        "",
    ]
    lines.extend(render_selection(current["style_selection"], catalog))

    lines.extend(["## 项目专用风格包", ""])
    if not current["custom_style_packages"]:
        lines.extend(["本项目没有创建专用风格包，直接使用公共包和项目调整。", ""])
    for package in current["custom_style_packages"]:
        source_refs = "、".join(package_name(ref, catalog) for ref in package["source_package_refs"]) if package["source_package_refs"] else "不依赖公共包"
        lines.extend(
            [
                f"### {package['name']}（{package['package_id']}）",
                "",
                f"**参考公共包：** {source_refs}",
                "",
                package["package_content"],
                "",
            ]
        )
    lines.extend(["## 待核问题", ""])
    lines.extend(render_issues(current["issues"]))
    return lines


def render_update(update: dict[str, Any], catalog: dict[str, str]) -> list[str]:
    source = update["current_source"]
    lines = [
        "# 新增剧本后的导演方案更新：中文审核示例",
        "",
        "> 本节只显示新增剧本确实带来的变化。未列出的旧导演结论和风格包保持不变。示例中的 EP41 为虚构内容，不属于用户原稿。",
        "",
        "## 本次新增范围",
        "",
        f"- **新增分集：** {'、'.join(source['episode_ids'])}",
        f"- **本轮要求：** {source['user_requirements'] or '无额外要求'}",
        "",
        "## 项目导演总指导更新",
        "",
    ]
    brief_update = update["direction_brief_update"]
    if brief_update is None:
        lines.extend(["新增剧本没有改变已确认的项目导演总论。", ""])
    else:
        lines.extend(
            [
                "### 原结论",
                "",
                brief_update["prior_content"],
                "",
                "### 建议合并后的完整结论",
                "",
                brief_update["proposed_content"],
                "",
                f"**为什么建议修改：** {brief_update['reason']}",
                "",
                f"**新增依据位置：** {source_locations(brief_update['source_locations'])}",
                "",
            ]
        )

    lines.extend(["## 导演视听风格包更新", ""])
    style_update = update["style_selection_update"]
    if style_update is None:
        lines.extend(["当前导演视听风格包保持不变，不因新增剧本重新选择。", ""])
    else:
        lines.extend(["### 原选择", ""])
        lines.extend(render_selection(style_update["prior_selection"], catalog))
        lines.extend(["### 建议选择", ""])
        lines.extend(render_selection(style_update["proposed_selection"], catalog))
        lines.extend(
            [
                f"**为什么建议修改：** {style_update['reason']}",
                "",
                f"**新增依据位置：** {source_locations(style_update['source_locations'])}",
                "",
            ]
        )

    lines.extend(["## 项目专用风格包更新", ""])
    if not update["custom_style_package_updates"]:
        lines.extend(["本次不新增、也不修改项目专用风格包。", ""])
    for item in update["custom_style_package_updates"]:
        action = "新增" if item["update_type"] == "new_package" else "修订"
        package = item["proposed_package"]
        lines.extend(
            [
                f"### {action}｜{package['name']}（{package['package_id']}）",
                "",
                package["package_content"],
                "",
                f"**原因：** {item['reason']}",
                "",
                f"**新增依据位置：** {source_locations(item['source_locations'])}",
                "",
            ]
        )

    lines.extend(["## 必须由用户决定的前情冲突", ""])
    if not update["conflicts_with_prior"]:
        lines.extend(["本次没有发现新增剧本与已有导演结论冲突。", ""])
    for index, conflict in enumerate(update["conflicts_with_prior"], start=1):
        lines.extend(
            [
                f"### 冲突 {index}",
                "",
                f"**发现了什么：** {conflict['description']}",
                "",
                f"**会影响什么：** {conflict['impact']}",
                "",
                f"**Agent 建议：** {conflict['suggested_resolution']}",
                "",
                f"**请你决定：** {conflict['review_question']}",
                "",
                f"**新增依据位置：** {source_locations(conflict['new_evidence'])}",
                "",
            ]
        )
    lines.extend(["## 本次其他待核问题", ""])
    lines.extend(render_issues(update["issues"]))
    return lines


def render_field_mapping() -> list[str]:
    return [
        "# 程序字段对照（无需审核）",
        "",
        "| 中文栏目 | 程序字段 |",
        "| --- | --- |",
        "| 项目导演总指导 | `direction_brief` |",
        "| 当前导演视听风格包 | `style_selection` |",
        "| 项目专用风格包 | `custom_style_packages` |",
        "| 导演总论更新 | `direction_brief_update` |",
        "| 导演视听风格包更新 | `style_selection_update` |",
        "| 与旧结论冲突 | `conflicts_with_prior` |",
        "",
    ]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--current", type=Path, required=True)
    parser.add_argument("--update", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    current = load_json(args.current)
    update = load_json(args.update)
    catalog = build_catalog(load_json(args.manifest), current)
    lines = render_current(current, catalog)
    lines.extend(["---", ""])
    lines.extend(render_update(update, catalog))
    lines.extend(["---", ""])
    lines.extend(render_field_mapping())
    args.output.write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    main()
