#!/usr/bin/env python3
"""Render screenplay-analysis JSON artifacts as a Chinese review document."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


AFFILIATION_LABELS = {
    "family": "家族/亲属",
    "faction": "阵营/组织",
    "other": "其他重要归属",
}

SERIES_FIELD_LABELS = {
    "full_story_synopsis": "完整全剧剧情梗概",
    "core_conflict": "核心矛盾",
    "themes": "全剧主题",
    "creative_positioning": "创作定位",
}


def load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def locations(items: list[dict[str, Any]]) -> str:
    result: list[str] = []
    for item in items:
        episode = item.get("episode_id") or "全剧"
        scene = item.get("scene_id")
        value = f"{episode} {scene}" if scene else episode
        if value not in result:
            result.append(value)
    return "、".join(result) if result else "未提供"


def render_positioning(positioning: dict[str, Any]) -> list[str]:
    return [
        f"**目标受众：** {positioning['target_audience']}",
        "",
        f"**类型与叙事调性：** {'、'.join(positioning['genre_tone_tags'])}",
        "",
        f"**世界观背景：** {positioning['world_background']}",
        "",
    ]


def render_world_rule(rule: dict[str, Any], heading_level: int = 3) -> list[str]:
    heading = "#" * heading_level
    return [
        f"{heading} {rule['name']}",
        "",
        f"**规则内容：** {rule['description']}",
        "",
        f"**对剧情的影响：** {rule['story_impact']}",
        "",
        f"**核对位置：** {locations(rule.get('source_locations', []))}",
        "",
    ]


def render_character(character: dict[str, Any], heading_level: int = 3) -> list[str]:
    heading = "#" * heading_level
    identity = character["basic_identity"]
    aliases = "、".join(character["aliases"]) or "无"
    lines = [
        f"{heading} {character['name']}",
        "",
        f"**别名：** {aliases}",
        "",
        f"**人物定位：** {character['story_positioning']}",
        "",
        f"**基本身份：** 性别：{identity['gender']}；外表年龄：{identity['apparent_age']}；实际年龄：{identity['actual_age']}；身份：{identity['species_or_identity']}；职业或地位：{identity['occupation_or_status']}",
        "",
        f"**性格标签：** {'、'.join(character['personality_tags'])}",
        "",
        f"**人物小传：** {character['profile']}",
        "",
        "**重要家族与阵营：**",
        "",
    ]
    affiliations = character.get("affiliations", [])
    if not affiliations:
        lines.append("- 无需单独记录的重要家族或阵营归属。")
    for affiliation in affiliations:
        label = AFFILIATION_LABELS[affiliation["affiliation_type"]]
        lines.append(f"- {label}｜{affiliation['name']}：{affiliation['summary']}")

    lines.extend(
        [
            "",
            f"**核对位置：** {locations(character.get('source_locations', []))}",
            "",
        ]
    )
    return lines


def render_episode(episode: dict[str, Any], heading_level: int = 3) -> list[str]:
    heading = "#" * heading_level
    title = f"｜{episode['title']}" if episode.get("title") else ""
    return [
        f"{heading} {episode['episode_id']}{title}",
        "",
        episode["synopsis"],
        "",
    ]


def render_chapter(chapter: dict[str, Any]) -> list[str]:
    chapter_id = str(chapter["chapter_id"])
    ordinal = chapter_id[3:].lstrip("0") if chapter_id.startswith("ARC") else chapter_id
    return [
        f"### 剧情阶段 {ordinal or '0'}｜{chapter['title']}",
        "",
        f"**包含分集：** {'、'.join(chapter['episode_ids'])}",
        "",
        chapter["summary"],
        "",
    ]


def render_issues(issues: list[dict[str, Any]]) -> list[str]:
    if not issues:
        return ["当前没有未解决问题。", ""]
    lines: list[str] = []
    for issue in issues:
        lines.extend(
            [
                f"- **{issue['scope']}：** {issue['description']}（核对位置：{locations(issue.get('source_locations', []))}）"
            ]
        )
    lines.append("")
    return lines


def render_current(current: dict[str, Any]) -> list[str]:
    analysis = current["series_analysis"]
    latest_source = current["source_history"][-1]
    lines = [
        "# 全集剧本分析：中文审核示例",
        "",
        f"> 示例项目：《{current['series_title']}》。这是程序结构化结果的人类阅读版；审核正文即可，不需要查看 JSON 或英文字段。",
        "",
        "## 本次分析范围",
        "",
        f"- **覆盖分集：** {'、'.join(latest_source['episode_ids'])}",
        f"- **用户要求：** {latest_source['project_requirements'] or '无额外要求'}",
        f"- **章节最小建议字数：** {latest_source['settings']['chapter_min_chars']}",
        "",
        "## 完整全剧剧情梗概",
        "",
        analysis["full_story_synopsis"],
        "",
        "## 核心矛盾与主题",
        "",
        f"**核心矛盾：** {analysis['core_conflict']}",
        "",
        f"**全剧主题：** {'、'.join(analysis['themes']) or '暂未归纳'}",
        "",
        "## 创作定位",
        "",
    ]
    lines.extend(render_positioning(analysis["creative_positioning"]))
    lines.extend(["## 必要世界规则", ""])
    if not analysis["world_rules"]:
        lines.extend(["本项目没有需要单独说明的特殊世界规则。", ""])
    for rule in analysis["world_rules"]:
        lines.extend(render_world_rule(rule))
    lines.extend(["## 主要人物设定", ""])
    for character in analysis["characters"]:
        lines.extend(render_character(character))
    lines.extend(["## 分集梗概", ""])
    for episode in current["episode_summaries"]:
        lines.extend(render_episode(episode))
    lines.extend(["## 章节划分", ""])
    for chapter in current["chapters"]:
        lines.extend(render_chapter(chapter))
    lines.extend(["## 待核问题", ""])
    lines.extend(render_issues(current["issues"]))
    return lines


def render_text_update(label: str, change: dict[str, Any]) -> list[str]:
    return [
        f"### {label}",
        "",
        f"**原结论：** {change['prior_content']}",
        "",
        f"**建议合并后：** {change['proposed_content']}",
        "",
        f"**为什么建议修改：** {change['reason']}",
        "",
        f"**新增依据位置：** {locations(change['source_locations'])}",
        "",
    ]


def render_update(update: dict[str, Any]) -> list[str]:
    source = update["current_source"]
    lines = [
        "# 新增剧本更新：中文审核示例",
        "",
        "> 本节只演示新增剧本的继承式更新。只有用户确认的修改才会合并；未列出的旧结论保持不变。",
        "",
        "## 本次新增范围",
        "",
        f"- **新增分集：** {'、'.join(source['episode_ids'])}",
        f"- **本轮要求：** {source['project_requirements'] or '无额外要求'}",
        "",
        "## 建议更新的全剧结论",
        "",
    ]
    updates = update["series_analysis_updates"]
    if not updates:
        lines.extend(["本次新增剧本没有改变已经确认的全剧结论。", ""])
    for field, change in updates.items():
        label = SERIES_FIELD_LABELS[field]
        if field == "themes":
            lines.extend(
                [
                    f"### {label}",
                    "",
                    f"**原结论：** {'、'.join(change['prior_items'])}",
                    "",
                    f"**建议合并后：** {'、'.join(change['proposed_items'])}",
                    "",
                    f"**为什么建议修改：** {change['reason']}",
                    "",
                    f"**新增依据位置：** {locations(change['source_locations'])}",
                    "",
                ]
            )
        elif field == "creative_positioning":
            lines.extend([f"### {label}", "", "**原结论：**", ""])
            lines.extend(render_positioning(change["prior_content"]))
            lines.extend(["**建议合并后：**", ""])
            lines.extend(render_positioning(change["proposed_content"]))
            lines.extend(
                [
                    f"**为什么建议修改：** {change['reason']}",
                    "",
                    f"**新增依据位置：** {locations(change['source_locations'])}",
                    "",
                ]
            )
        else:
            lines.extend(render_text_update(label, change))

    lines.extend(["## 世界规则更新", ""])
    if not update["world_rule_updates"]:
        lines.extend(["本次没有新增或需要修订的世界规则。", ""])
    for item in update["world_rule_updates"]:
        action = "新增规则" if item["update_type"] == "new_rule" else "修订已有规则"
        lines.extend([f"### {item['rule_name']}｜{action}", "", f"**更新原因：** {item['reason']}", ""])
        lines.extend(render_world_rule(item["proposed_rule"], heading_level=4))

    lines.extend(["## 人物更新", ""])
    if not update["character_updates"]:
        lines.extend(["本次没有新增人物，也没有既有人物需要更新。", ""])
    for item in update["character_updates"]:
        action = "新增人物" if item["update_type"] == "new_character" else "更新既有人物"
        lines.extend([f"### {item['character_name']}｜{action}", "", f"**更新原因：** {item['reason']}", ""])
        lines.extend(render_character(item["proposed_character"], heading_level=4))

    lines.extend(["## 新增分集梗概", ""])
    for episode in update["episode_summaries"]:
        lines.extend(render_episode(episode))
    lines.extend(["## 新增章节", ""])
    for chapter in update["chapter_additions"]:
        lines.extend(render_chapter(chapter))

    lines.extend(["## 必须由用户确认的前情冲突", ""])
    if not update["conflicts_with_prior"]:
        lines.extend(["本次没有发现新增剧本与已有结论冲突。", ""])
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
                f"**新增依据位置：** {locations(conflict['new_evidence'])}",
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
        "| 完整全剧剧情梗概 | `full_story_synopsis` |",
        "| 核心矛盾 | `core_conflict` |",
        "| 全剧主题 | `themes` |",
        "| 创作定位 | `creative_positioning` |",
        "| 必要世界规则 | `world_rules` |",
        "| 人物设定 | `characters` |",
        "| 人物小传 | `profile` |",
        "| 家族与阵营 | `affiliations` |",
        "| 分集梗概 | `episode_summaries[].synopsis` |",
        "| 章节 | `chapters` |",
        "| 与旧结论冲突 | `conflicts_with_prior` |",
        "",
    ]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--current", type=Path, required=True)
    parser.add_argument("--update", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    lines = render_current(load_json(args.current))
    lines.extend(["---", ""])
    lines.extend(render_update(load_json(args.update)))
    lines.extend(["---", ""])
    lines.extend(render_field_mapping())
    args.output.write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    main()
