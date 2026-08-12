from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


SCOPE_LABELS = {
    "character_asset": "人物资产生图",
    "scene_asset": "场景资产生图",
    "prop_asset": "道具资产生图",
    "storyboard_visual": "故事板图片与视频画面",
}


def load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def source_locations(items: list[dict[str, Any]]) -> str:
    if not items:
        return "未提供具体位置"
    rendered: list[str] = []
    for item in items:
        parts = [item.get("source_ref", ""), item.get("episode_id", ""), item.get("scene_id", "")]
        rendered.append(" / ".join(part for part in parts if part))
    return "；".join(rendered)


def build_catalog(manifest: dict[str, Any], current: dict[str, Any]) -> dict[str, dict[str, str]]:
    catalog: dict[str, dict[str, str]] = {}
    for item in manifest["packages"]:
        if item.get("scope") in SCOPE_LABELS:
            catalog[item["package_id"]] = {"name": item["name"], "scope": item["scope"]}
    for item in current["custom_style_packages"]:
        catalog[item["package_id"]] = {"name": item["name"], "scope": item["scope"]}
    return catalog


def package_name(package_ref: str, scope: str, catalog: dict[str, dict[str, str]]) -> str:
    package = catalog.get(package_ref)
    if package is None:
        raise ValueError(f"Unknown art style package reference: {package_ref}")
    if package["scope"] != scope:
        raise ValueError(f"Package scope mismatch: {package_ref} is {package['scope']}, expected {scope}")
    return f"{package['name']}（{package_ref}）"


def render_selection(scope: str, selection: dict[str, Any], catalog: dict[str, dict[str, str]]) -> list[str]:
    refs = "、".join(selection["reference_image_refs"]) or "暂未配置"
    return [
        f"### {SCOPE_LABELS[scope]}",
        "",
        f"**当前采用：** {package_name(selection['package_ref'], scope, catalog)}",
        "",
        f"**本项目追加关键词：** {selection['project_keywords'] or '无，直接使用风格包'}",
        "",
        f"**风格参考图：** {refs}",
        "",
    ]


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


def render_current(current: dict[str, Any], catalog: dict[str, dict[str, str]]) -> list[str]:
    source = current["source_history"][-1]
    lines = [
        f"# 《{current['series_title']}》全集美术定调：中文审核示例",
        "",
        "> 这是后续资产提取和单集画面共同继承的项目美术总指导，以及四类可独立装配的风格选择；不是资产清单，也不是具体图片或视频提示词。",
        "",
        "## 分析范围与用户要求",
        "",
        f"- **覆盖分集：** {source['episode_ids'][0]} 至 {source['episode_ids'][-1]}（共 {len(source['episode_ids'])} 集）",
        f"- **锁定项目参数：** {source['project_parameters_ref']}",
        f"- **用户要求：** {source['user_requirements'] or '未提交额外要求，由美术指导依据剧本分析'}",
        "",
        "## 项目美术总指导",
        "",
        current["art_direction_brief"],
        "",
        "## 四类当前风格选择",
        "",
    ]
    for scope in SCOPE_LABELS:
        lines.extend(render_selection(scope, current["style_selections"][scope], catalog))

    lines.extend(["## 项目专用美术包", ""])
    if not current["custom_style_packages"]:
        lines.extend(["本项目没有创建专用美术包，四类均直接使用公共包和项目关键词。", ""])
    for package in current["custom_style_packages"]:
        source_refs = "、".join(
            package_name(ref, package["scope"], catalog) for ref in package["source_package_refs"]
        ) or "不依赖公共包"
        lines.extend(
            [
                f"### {package['name']}（{package['package_id']}）",
                "",
                f"**适用范围：** {SCOPE_LABELS[package['scope']]}",
                "",
                f"**参考公共包：** {source_refs}",
                "",
                f"**设计规则：** {package['design_rules']}",
                "",
                f"**可直接装配的风格表达：** {package['prompt_prefix']}",
                "",
                f"**避免：** {package['avoid']}",
                "",
            ]
        )
    lines.extend(["## 待核问题", ""])
    lines.extend(render_issues(current["issues"]))
    return lines


def render_update(update: dict[str, Any], catalog: dict[str, dict[str, str]]) -> list[str]:
    source = update["current_source"]
    lines = [
        "# 新增剧本后的美术方案更新：中文审核示例",
        "",
        "> 本节只显示新增剧本确实带来的变化。未列出的旧美术结论和四类风格选择保持不变；示例中的 EP41 为虚构扩展示范。",
        "",
        "## 本次新增范围",
        "",
        f"- **新增分集：** {'、'.join(source['episode_ids'])}",
        f"- **本轮要求：** {source['user_requirements'] or '无额外要求'}",
        "",
        "## 项目美术总指导更新",
        "",
    ]
    brief = update["art_direction_brief_update"]
    if brief is None:
        lines.extend(["新增剧本没有改变已确认的项目美术总指导。", ""])
    else:
        lines.extend(
            [
                "### 原结论",
                "",
                brief["prior_content"],
                "",
                "### 建议合并后的完整结论",
                "",
                brief["proposed_content"],
                "",
                f"**为什么建议修改：** {brief['reason']}",
                "",
                f"**新增依据位置：** {source_locations(brief['source_locations'])}",
                "",
            ]
        )

    lines.extend(["## 四类风格选择更新", ""])
    if not update["style_selection_updates"]:
        lines.extend(["四类当前风格选择全部保持不变，不因新增剧本重新选包。", ""])
    for item in update["style_selection_updates"]:
        scope = item["scope"]
        lines.extend([f"### {SCOPE_LABELS[scope]}", "", "**原选择**", ""])
        lines.extend(render_selection(scope, item["prior_selection"], catalog)[2:])
        lines.extend(["**建议选择**", ""])
        lines.extend(render_selection(scope, item["proposed_selection"], catalog)[2:])
        lines.extend(
            [
                f"**为什么建议修改：** {item['reason']}",
                "",
                f"**新增依据位置：** {source_locations(item['source_locations'])}",
                "",
            ]
        )

    lines.extend(["## 项目专用美术包更新", ""])
    if not update["custom_style_package_updates"]:
        lines.extend(["本次不新增、也不修改项目专用美术包。", ""])
    for item in update["custom_style_package_updates"]:
        package = item["proposed_package"]
        action = "新增" if item["update_type"] == "new_package" else "修订"
        lines.extend(
            [
                f"### {action}｜{package['name']}（{package['package_id']}）",
                "",
                f"**适用范围：** {SCOPE_LABELS[package['scope']]}",
                "",
                f"**设计规则：** {package['design_rules']}",
                "",
                f"**可直接装配的风格表达：** {package['prompt_prefix']}",
                "",
                f"**避免：** {package['avoid']}",
                "",
                f"**原因：** {item['reason']}",
                "",
                f"**新增依据位置：** {source_locations(item['source_locations'])}",
                "",
            ]
        )

    lines.extend(["## 必须由用户决定的前情冲突", ""])
    if not update["conflicts_with_prior"]:
        lines.extend(["本次没有发现新增剧本与已有美术结论冲突。", ""])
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
                f"**新增依据：** {source_locations(conflict['new_evidence'])}",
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
        "| 项目美术总指导 | `art_direction_brief` |",
        "| 四类当前风格选择 | `style_selections` |",
        "| 本项目追加关键词 | `project_keywords` |",
        "| 风格参考图 | `reference_image_refs` |",
        "| 项目专用美术包 | `custom_style_packages` |",
        "| 美术总指导更新 | `art_direction_brief_update` |",
        "| 四类风格选择更新 | `style_selection_updates` |",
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
