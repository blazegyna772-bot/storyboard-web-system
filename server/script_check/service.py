from __future__ import annotations

import hashlib
import re
import unicodedata
from collections import Counter
from datetime import datetime, timezone
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

from server.llm.models import ChatMessage, LlmChatRequest
from server.llm.service import call_llm
from server.logs.service import append_llm_log
from server.projects.service import project_dir, read_project, require_active_root
from server.rulepacks.service import read_active_prompt_by_path
from server.script_check.models import ScriptFormatCheckResult, ScriptFormatEpisodeResult
from server.storage.json_io import read_json, write_json


PROMPT_PATH = "script_check/prompt.md"
EPISODE_HEADING_RE = re.compile(
    r"^\s*第\s*[0-9０-９一二三四五六七八九十百零〇两]+\s*集"
    r"(?:\s*[:：—-]\s*.*|\s+.*)?\s*$"
)
EPISODE_NUMBER_RE = re.compile(r"第\s*([0-9０-９一二三四五六七八九十百零〇两]+)\s*集")
EPISODE_LABEL_RE = re.compile(r"^第\s*[0-9０-９一二三四五六七八九十百零〇两]+\s*集$")
CAST_LINE_RE = re.compile(r"^\s*人物\s*[：:]\s*(.+)$")
PARENTHETICAL_RE = re.compile(r"[（(]([^）)]*)[）)]")
NON_DIALOGUE_LABEL_RE = re.compile(r"^(?:人物|场景数|时长|情绪定位|核心冲突|钩子)$")
EPISODE_METADATA_LABEL_RE = re.compile(r"(?:场景数|时长|情绪定位|核心冲突|钩子)\s*[：:]")
SCENE_CANDIDATE_RE = re.compile(r"^\s*\d+\s*-\s*\d+")
SCENE_REFERENCE_RE = re.compile(r"(?<!\d)\d+\s*-\s*\d+(?!\d)")
SCENE_FORMAT_RE = re.compile(r"^\s*\d+-\d+\s+【(?:内|外)\s+.+\s+(?:日|夜)】\s*$")
SCRIPT_CHECK_ARTIFACT_PATH = Path("artifacts") / "script_check"
CHECKED_SCRIPT_EPISODES_PATH = SCRIPT_CHECK_ARTIFACT_PATH / "episodes"


async def check_script_format(script: str) -> ScriptFormatCheckResult:
    normalized = remove_blank_lines(script)
    if not normalized:
        raise ValueError("剧本为空，无法执行格式化校检。")
    sources = [
        {"episodeId": f"EP{index:02d}", "title": text.split("\n", 1)[0], "text": text}
        for index, text in enumerate(split_script_episodes(normalized), start=1)
    ]
    return await format_episode_sources(sources)


async def check_project_script_format(project_id: str) -> ScriptFormatCheckResult:
    sources = read_source_episodes(resolve_project_base(project_id))
    if not sources:
        raise ValueError("当前项目没有已确认的分集稿。")
    return await format_episode_sources(sources)


async def format_episode_sources(sources: list[dict[str, str]]) -> ScriptFormatCheckResult:
    prompt, prompt_id = read_active_prompt_by_path(PROMPT_PATH)
    episodes: list[ScriptFormatEpisodeResult] = []
    for index, source in enumerate(sources, start=1):
        episodes.append(await format_episode_source(
            source,
            prompt,
            prompt_id,
            f"剧本格式化校检 {index}/{len(sources)}",
        ))

    validation_issues = [f"{episode.episodeId} 程序检查不通过" for episode in episodes if episode.status == "fail"]
    result = ScriptFormatCheckResult(
        status="fail" if validation_issues else "pass",
        validationIssues=validation_issues,
        sourceMode="formatted",
        originalScript="\n".join(episode.originalScript for episode in episodes),
        formattedScript="\n".join(episode.formattedScript for episode in episodes),
        promptId=prompt_id,
        episodes=episodes,
    )
    append_llm_log({
        "level": "warning" if validation_issues else "success",
        "stageId": "script_check",
        "label": "剧本格式化校检",
        "promptId": prompt_id,
        "message": "剧本校检完成",
        "detail": f"{len(episodes)} 集完整格式稿，{sum(episode.changed for episode in episodes)} 集有改动，{len(validation_issues)} 集程序检查不通过。",
    })
    return result


async def retry_project_script_episode(project_id: str, episode_id: str) -> ScriptFormatEpisodeResult:
    sources = read_source_episodes(resolve_project_base(project_id))
    source = next((item for item in sources if item["episodeId"] == episode_id), None)
    if source is None:
        raise FileNotFoundError(f"未找到分集 {episode_id}。")
    prompt, prompt_id = read_active_prompt_by_path(PROMPT_PATH)
    return await format_episode_source(source, prompt, prompt_id, f"剧本格式化校检 {episode_id} 重试")


async def format_episode_source(
    source: dict[str, str],
    prompt: str,
    prompt_id: str,
    label: str,
) -> ScriptFormatEpisodeResult:
    formatted = source["text"]
    llm_error = ""
    try:
        response = await call_llm(
            LlmChatRequest(
                stageId="script_check",
                label=label,
                promptId=prompt_id,
                jsonMode=False,
                temperature=0,
                maxTokens=12000,
                messages=[
                    ChatMessage(role="system", content=prompt.replace("{{分集剧本}}", source["text"])),
                    ChatMessage(role="user", content="请输出当前集完整的格式化剧本正文。"),
                ],
            )
        )
        formatted = extract_formatted_script(response)
    except Exception as exc:
        llm_error = readable_error(exc)
        append_llm_log({
            "level": "error",
            "stageId": "script_check",
            "label": label,
            "promptId": prompt_id,
            "message": "本集校检未完成，已保留原文并继续",
            "detail": llm_error,
        })

    issues = inspect_formatted_episode(source["text"], formatted)
    if llm_error:
        issues.insert(0, "LLM 输出异常")
    return ScriptFormatEpisodeResult(
        episodeId=source["episodeId"],
        title=source["title"],
        status="fail" if issues else "pass",
        changed=formatted != source["text"],
        validationIssues=issues,
        llmError=llm_error,
        originalScript=source["text"],
        formattedScript=formatted,
    )


def extract_formatted_script(response: dict[str, Any]) -> str:
    choices = response.get("choices")
    if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
        raise ValueError("LLM 响应中没有可读取的校检稿。")
    choice = choices[0]
    if str(choice.get("finish_reason") or "") == "length":
        raise ValueError("模型输出达到上限，当前集已保留原文。")
    message = choice.get("message") if isinstance(choice.get("message"), dict) else {}
    content = message.get("content")
    if not isinstance(content, str) or not content.strip():
        raise ValueError("LLM 未返回完整校检稿。")
    cleaned = content.strip()
    if cleaned.startswith("```"):
        lines = cleaned.split("\n")
        lines = lines[1:]
        if lines and lines[-1].strip().startswith("```"):
            lines.pop()
        cleaned = "\n".join(lines).strip()
    cleaned = remove_blank_lines(cleaned)
    if not cleaned:
        raise ValueError("LLM 校检稿为空。")
    return cleaned


def inspect_formatted_episode(source: str, formatted: str) -> list[str]:
    issues: list[str] = []
    if not formatted.strip():
        return ["校检稿为空"]

    source_number = episode_number(source)
    formatted_number = episode_number(formatted)
    if source_number and formatted_number != source_number:
        issues.append("分集标题缺失或集号变化")
    elif formatted_number and not episode_number_uses_arabic_digits(formatted):
        issues.append("分集集号未使用阿拉伯数字")
    source_title = episode_title_name(source)
    if source_title and episode_title_name(formatted) != source_title:
        issues.append("分集集名缺失或变化")

    source_size = len(non_whitespace_text(script_content_without_metadata(source)))
    formatted_size = len(non_whitespace_text(script_content_without_metadata(formatted)))
    if source_size and not 0.65 <= formatted_size / source_size <= 1.5:
        issues.append("校检稿篇幅异常")

    if has_new_duplicate_lines(source, formatted):
        issues.append("校检稿出现新增重复段落")

    if not dialogue_is_preserved(source, formatted):
        issues.append("台词文字、顺序或说话人发生变化")

    scene_lines = [line.strip() for line in formatted.split("\n") if SCENE_CANDIDATE_RE.match(line)]
    source_scene_count = len(SCENE_REFERENCE_RE.findall(source))
    if len(scene_lines) < source_scene_count:
        issues.append("校检稿场次数量减少")
    if any(not SCENE_FORMAT_RE.fullmatch(line) for line in scene_lines):
        issues.append("场次标题格式不合规")

    speakers = dialogue_speakers(source, formatted, extract_cast_names(source))
    if any(not dialogue_line_has_valid_format(line, speakers) for line in formatted.split("\n")):
        issues.append("台词、动作或 OS/VO 行格式不合规")
    return list(dict.fromkeys(issues))


def dialogue_is_preserved(source: str, formatted: str) -> bool:
    speakers = dialogue_speakers(source, formatted, extract_cast_names(source))
    before = dialogue_content_sequence(source, speakers)
    after = dialogue_content_sequence(formatted, speakers)
    if len(before) != len(after):
        return False
    for source_item, formatted_item in zip(before, after):
        if source_item[0] != formatted_item[0]:
            return False
        if not dialogue_text_matches(source_item[1], formatted_item[1]):
            return False
    return True


def dialogue_content_sequence(text: str, speakers: list[str]) -> list[tuple[str, str]]:
    sequence: list[tuple[str, str]] = []
    for speaker, _, content in extract_dialogue_sequence(text, speakers):
        if sequence and sequence[-1][0] == speaker:
            sequence[-1] = (speaker, sequence[-1][1] + content)
        else:
            sequence.append((speaker, content))
    return sequence


def dialogue_text_matches(source: str, formatted: str) -> bool:
    left = strip_punctuation(source)
    right = strip_punctuation(formatted)
    if left == right:
        return True
    matcher = SequenceMatcher(a=left, b=right, autojunk=False)
    changed_characters = sum(
        max(left_end - left_start, right_end - right_start)
        for tag, left_start, left_end, right_start, right_end in matcher.get_opcodes()
        if tag != "equal"
    )
    text_length = max(len(left), len(right))
    typo_allowance = max(1, round(text_length * 0.02))
    if text_length >= 20:
        typo_allowance = max(2, typo_allowance)
    return changed_characters <= typo_allowance


def dialogue_line_has_valid_format(line: str, speakers: list[str]) -> bool:
    stripped = line.strip()
    if not stripped:
        return True
    marker = find_dialogue_marker(stripped, speakers)
    if marker is None:
        return not bool(re.search(r"(?i)(?:OS|VO)\s*[：:]", stripped))
    speaker, _, colon_position = marker
    prefix = stripped[:colon_position]
    pattern = rf"^{re.escape(speaker)}(?:[（(][^）)]+[）)])?(?:\s+(?:OS|VO))?$"
    if not re.fullmatch(pattern, prefix, flags=re.I):
        return False
    content = stripped[colon_position + 1:]
    return not bool(re.match(r"\s*[（(]\s*(?:OS|VO)\s*[）)]", content, flags=re.I))


def strip_punctuation(value: str) -> str:
    return "".join(character for character in value if not character.isspace() and not unicodedata.category(character).startswith("P"))


def non_whitespace_text(value: str) -> str:
    return re.sub(r"\s+", "", value)


def script_content_without_metadata(value: str) -> str:
    content_lines: list[str] = []
    for line in normalize_newlines(value).split("\n"):
        stripped = line.strip()
        if EPISODE_METADATA_LABEL_RE.match(stripped):
            continue
        if EPISODE_HEADING_RE.fullmatch(stripped):
            metadata_match = EPISODE_METADATA_LABEL_RE.search(stripped)
            if metadata_match:
                stripped = stripped[:metadata_match.start()].rstrip()
        content_lines.append(stripped)
    return "\n".join(content_lines)


def episode_number(value: str) -> int | None:
    match = EPISODE_NUMBER_RE.search(value)
    if not match:
        return None
    token = re.sub(r"\s+", "", match.group(1)).translate(str.maketrans("０１２３４５６７８９", "0123456789"))
    if token.isdigit():
        return int(token)
    return chinese_number_value(token)


def episode_number_uses_arabic_digits(value: str) -> bool:
    match = EPISODE_NUMBER_RE.search(value)
    return bool(match and re.fullmatch(r"[0-9]+", re.sub(r"\s+", "", match.group(1))))


def episode_title_name(value: str) -> str:
    heading = next((line.strip() for line in normalize_newlines(value).split("\n") if EPISODE_HEADING_RE.fullmatch(line)), "")
    number_match = EPISODE_NUMBER_RE.search(heading)
    if not number_match:
        return ""
    remainder = re.sub(r"^[\s:：—-]+", "", heading[number_match.end():])
    metadata_match = EPISODE_METADATA_LABEL_RE.search(remainder)
    if metadata_match:
        remainder = remainder[:metadata_match.start()]
    return strip_punctuation(remainder)


def chinese_number_value(value: str) -> int | None:
    digits = {"零": 0, "〇": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
    units = {"十": 10, "百": 100}
    if not value or any(character not in digits and character not in units for character in value):
        return None
    if not any(character in units for character in value):
        return int("".join(str(digits[character]) for character in value))
    total = 0
    current = 0
    for character in value:
        if character in digits:
            current = digits[character]
        else:
            total += (current or 1) * units[character]
            current = 0
    return total + current


def has_new_duplicate_lines(source: str, formatted: str) -> bool:
    source_counts = Counter(normalized_duplicate_line(line) for line in source.split("\n"))
    formatted_counts = Counter(normalized_duplicate_line(line) for line in formatted.split("\n"))
    return any(
        line and len(line) >= 8 and count > max(1, source_counts.get(line, 0))
        for line, count in formatted_counts.items()
    )


def normalized_duplicate_line(value: str) -> str:
    return re.sub(r"\s+", "", value.strip())


def split_script_episodes(script: str) -> list[str]:
    lines = script.split("\n")
    starts = [index for index, line in enumerate(lines) if EPISODE_HEADING_RE.fullmatch(line)]
    if not starts or starts[0] != 0:
        starts.insert(0, 0)
    return [
        "\n".join(lines[start: starts[index + 1] if index + 1 < len(starts) else len(lines)])
        for index, start in enumerate(starts)
    ]


def normalize_newlines(value: str) -> str:
    return value.replace("\r\n", "\n").replace("\r", "\n")


def remove_blank_lines(value: str) -> str:
    return "\n".join(line for line in normalize_newlines(value).split("\n") if line.strip()).strip("\n")


def extract_cast_names(script: str) -> list[str]:
    cast_names: list[str] = []
    for line in normalize_newlines(script).split("\n"):
        match = CAST_LINE_RE.fullmatch(line)
        if not match:
            continue
        for name in re.split(r"[、,，/／]", match.group(1)):
            normalized_name = name.strip()
            if normalized_name and normalized_name not in cast_names:
                cast_names.append(normalized_name)
    return sorted(cast_names, key=len, reverse=True)


def dialogue_speakers(source_text: str, replacement: str, cast_names: list[str]) -> list[str]:
    speakers = list(cast_names)
    for line in normalize_newlines(replacement).split("\n"):
        stripped = line.strip()
        if not stripped or stripped.startswith("△"):
            continue
        colon_position = first_colon_position(stripped)
        if colon_position < 0:
            continue
        prefix = stripped[:colon_position].strip()
        if is_non_dialogue_label(prefix):
            continue
        prefix = re.sub(r"\s+(?:OS|VO)$", "", prefix, flags=re.I)
        prefix = re.sub(r"[（(][^）)]+[）)]$", "", prefix).strip()
        if prefix and len(prefix) <= 24 and not any(prefix.startswith(name) for name in speakers):
            speakers.append(prefix)
    return sorted(speakers, key=len, reverse=True)


def extract_dialogue_sequence(text: str, speakers: list[str]) -> list[tuple[str, str, str]]:
    sequence: list[tuple[str, str, str]] = []
    for line in normalize_newlines(text).split("\n"):
        stripped = line.strip()
        if not stripped:
            continue
        marker = find_dialogue_marker(stripped, speakers)
        if marker is None:
            if sequence and is_dialogue_continuation(stripped, speakers):
                previous = sequence[-1]
                sequence[-1] = (previous[0], previous[1], previous[2] + canonical_dialogue_text(stripped))
            continue
        speaker, speaker_end, colon_position = marker
        descriptor = stripped[speaker_end:colon_position]
        mode_match = re.search(r"(?i)(OS|VO)\s*$", descriptor)
        leading_mode = None if mode_match else re.match(r"\s*[（(]\s*(OS|VO)\s*[）)]", stripped[colon_position + 1:], flags=re.I)
        mode = (mode_match or leading_mode).group(1).upper() if mode_match or leading_mode else "DIALOGUE"
        content = stripped[colon_position + 1:]
        if leading_mode:
            content = content[leading_mode.end():]
        content = content.split("△", 1)[0]
        content = PARENTHETICAL_RE.sub("", content)
        item = (speaker, mode, canonical_dialogue_text(content))
        if sequence and sequence[-1][:2] == item[:2]:
            previous = sequence[-1]
            sequence[-1] = (previous[0], previous[1], previous[2] + item[2])
        else:
            sequence.append(item)
    return sequence


def find_dialogue_marker(line: str, speakers: list[str]) -> tuple[str, int, int] | None:
    colon_position = first_colon_position(line)
    if colon_position < 0:
        return None
    prefix = line[:colon_position].strip()
    if is_non_dialogue_label(prefix):
        return None
    matches: list[tuple[int, int, str]] = []
    for speaker in speakers:
        for match in re.finditer(re.escape(speaker), line[:colon_position]):
            matches.append((match.start(), match.end(), speaker))
    if not matches:
        return None
    _, speaker_end, speaker = max(matches, key=lambda item: (item[0], len(item[2])))
    return speaker, speaker_end, colon_position


def is_non_dialogue_label(prefix: str) -> bool:
    return bool(NON_DIALOGUE_LABEL_RE.fullmatch(prefix) or EPISODE_LABEL_RE.fullmatch(prefix))


def is_dialogue_continuation(line: str, speakers: list[str]) -> bool:
    if line.startswith("△") or EPISODE_HEADING_RE.fullmatch(line) or SCENE_CANDIDATE_RE.match(line):
        return False
    if any(line.startswith(speaker) for speaker in speakers):
        return False
    return not re.match(r"^\s*(?:人物|场景数|时长|情绪定位|核心冲突|钩子)\s*[：:]", line)


def first_colon_position(value: str) -> int:
    positions = [position for marker in ("：", ":") if (position := value.find(marker)) >= 0]
    return min(positions) if positions else -1


def canonical_dialogue_text(value: str) -> str:
    return re.sub(r"\s+", "", value)


def readable_error(error: Exception) -> str:
    detail = getattr(error, "detail", None)
    return str(detail if detail is not None else error) or error.__class__.__name__


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def resolve_project_base(project_id: str) -> Path:
    root = require_active_root()
    project = read_project(root, project_id, include_script=False)
    return project_dir(root, project)


def read_source_episodes(base: Path) -> list[dict[str, str]]:
    episodes_dir = base / "input" / "episodes"
    episodes = []
    for path in sorted(episodes_dir.glob("*.txt"), key=lambda item: item.name):
        text = remove_blank_lines(path.read_text(encoding="utf-8"))
        if text:
            episodes.append({"episodeId": path.stem, "title": text.split("\n", 1)[0].strip() or path.stem, "text": text})
    return episodes


def combine_source_episodes(sources: list[dict[str, str]]) -> tuple[str, dict[str, tuple[int, int]]]:
    ranges: dict[str, tuple[int, int]] = {}
    current_line = 1
    for source in sources:
        line_count = len(source["text"].split("\n"))
        ranges[source["episodeId"]] = (current_line, current_line + line_count - 1)
        current_line += line_count
    return "\n".join(source["text"] for source in sources), ranges


def adopt_project_script_format(project_id: str, episode_drafts: list[dict[str, str]], prompt_id: str = "") -> ScriptFormatCheckResult:
    base = resolve_project_base(project_id)
    sources = read_source_episodes(base)
    if not sources:
        raise ValueError("当前项目没有已确认的分集稿。")
    drafts_by_id = {str(draft.get("episodeId") or ""): draft for draft in episode_drafts}
    source_ids = {source["episodeId"] for source in sources}
    if "" in drafts_by_id or set(drafts_by_id) != source_ids or len(drafts_by_id) != len(episode_drafts):
        raise ValueError("校检稿与已确认分集不一致，已拒绝落盘。")

    episodes = [
        build_reviewed_episode(
            source,
            str(drafts_by_id[source["episodeId"]].get("script") or ""),
            llm_error=str(drafts_by_id[source["episodeId"]].get("llmError") or ""),
        )
        for source in sources
    ]
    result = build_project_result(episodes, prompt_id=prompt_id, saved_at=now_iso())
    persist_project_result(base, result)
    append_llm_log({
        "level": "success",
        "stageId": "script_check",
        "label": "采用剧本校检稿",
        "promptId": prompt_id,
        "message": "校检稿已确认为剧本真源",
        "detail": f"{len(episodes)} 集已写入统一剧本真源目录。",
    })
    return result


def use_source_episodes_as_truth(project_id: str) -> ScriptFormatCheckResult:
    base = resolve_project_base(project_id)
    sources = read_source_episodes(base)
    if not sources:
        raise ValueError("当前项目没有已确认的分集稿。")
    episodes = [
        ScriptFormatEpisodeResult(
            episodeId=source["episodeId"], title=source["title"], status="pass", changed=False,
            originalScript=source["text"], formattedScript=source["text"],
            sourceMode="original", checkPerformed=False,
        )
        for source in sources
    ]
    result = build_project_result(episodes, source_mode="original", check_performed=False, saved_at=now_iso())
    persist_project_result(base, result)
    append_llm_log({
        "level": "info", "stageId": "script_check", "label": "跳过剧本格式化校检",
        "message": "已沿用原始分集稿", "detail": f"{len(episodes)} 集已复制到统一剧本真源目录，未调用 LLM。",
    })
    return result


def load_project_script_check(project_id: str) -> ScriptFormatCheckResult | None:
    return load_project_result_from_base(resolve_project_base(project_id))


def save_project_script_draft(project_id: str, episode_id: str, script: str) -> ScriptFormatCheckResult:
    base = resolve_project_base(project_id)
    current = load_project_result_from_base(base)
    if current is None:
        raise FileNotFoundError("当前项目还没有可编辑的校检稿。")
    matched = next((episode for episode in current.episodes if episode.episodeId == episode_id), None)
    if matched is None:
        raise FileNotFoundError(f"未找到分集 {episode_id}。")
    replacement = build_reviewed_episode(
        {"episodeId": matched.episodeId, "title": matched.title, "text": matched.originalScript},
        script,
        manually_edited=True,
    )
    current.episodes[current.episodes.index(matched)] = replacement
    updated = build_project_result(
        current.episodes,
        prompt_id=current.promptId,
        source_mode="formatted",
        check_performed=current.checkPerformed,
        saved_at=now_iso(),
    )
    persist_project_result(base, updated)
    return updated


def build_reviewed_episode(
    source: dict[str, str],
    script: str,
    manually_edited: bool = False,
    llm_error: str = "",
) -> ScriptFormatEpisodeResult:
    formatted = remove_blank_lines(script)
    if not formatted:
        raise ValueError(f"{source['episodeId']} 校检稿不能为空。")
    issues = inspect_formatted_episode(source["text"], formatted)
    if llm_error:
        issues.insert(0, "LLM 输出异常")
    return ScriptFormatEpisodeResult(
        episodeId=source["episodeId"], title=source["title"], status="fail" if issues else "pass",
        changed=formatted != source["text"], validationIssues=issues,
        llmError=llm_error, originalScript=source["text"], formattedScript=formatted, manuallyEdited=manually_edited,
    )


def build_project_result(
    episodes: list[ScriptFormatEpisodeResult],
    prompt_id: str = "",
    source_mode: str = "formatted",
    check_performed: bool = True,
    saved_at: str = "",
) -> ScriptFormatCheckResult:
    validation_issues = [f"{episode.episodeId} 程序检查不通过" for episode in episodes if episode.status == "fail"]
    return ScriptFormatCheckResult(
        status="fail" if validation_issues else "pass", validationIssues=validation_issues,
        sourceMode="original" if source_mode == "original" else "formatted", checkPerformed=check_performed,
        originalScript="\n".join(episode.originalScript for episode in episodes),
        formattedScript="\n".join(episode.formattedScript for episode in episodes),
        promptId=prompt_id, savedAt=saved_at, episodes=episodes,
    )


def source_hash(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def persist_project_result(base: Path, result: ScriptFormatCheckResult) -> None:
    artifact_dir = base / SCRIPT_CHECK_ARTIFACT_PATH
    drafts_dir = base / CHECKED_SCRIPT_EPISODES_PATH
    drafts_dir.mkdir(parents=True, exist_ok=True)
    expected_files = set()
    episode_metadata = []
    for episode in result.episodes:
        filename = f"{episode.episodeId}.txt"
        expected_files.add(filename)
        target = drafts_dir / filename
        temporary = target.with_suffix(".txt.tmp")
        truth_text = episode.formattedScript if episode.sourceMode == "formatted" else episode.originalScript
        temporary.write_text(remove_blank_lines(truth_text), encoding="utf-8")
        temporary.replace(target)
        episode_metadata.append({
            "episodeId": episode.episodeId, "title": episode.title, "status": episode.status,
            "changed": episode.changed, "validationIssues": episode.validationIssues, "llmError": episode.llmError,
            "sourceHash": source_hash(episode.originalScript), "manuallyEdited": episode.manuallyEdited,
            "sourceMode": episode.sourceMode, "checkPerformed": episode.checkPerformed,
        })
    for stale_path in drafts_dir.glob("*.txt"):
        if stale_path.name not in expected_files:
            stale_path.unlink()
    write_json(artifact_dir / "result.json", {
        "status": result.status, "validationIssues": result.validationIssues,
        "sourceMode": result.sourceMode, "checkPerformed": result.checkPerformed,
        "promptId": result.promptId, "savedAt": result.savedAt, "episodes": episode_metadata,
    })


def load_project_result_from_base(base: Path) -> ScriptFormatCheckResult | None:
    artifact_dir = base / SCRIPT_CHECK_ARTIFACT_PATH
    metadata = read_json(artifact_dir / "result.json", None)
    if not isinstance(metadata, dict) or not isinstance(metadata.get("episodes"), list):
        return None
    sources = read_source_episodes(base)
    metadata_by_id = {str(item.get("episodeId")): item for item in metadata["episodes"] if isinstance(item, dict) and item.get("episodeId")}
    if len(metadata_by_id) != len(sources):
        return None
    source_mode = "original" if metadata.get("sourceMode") == "original" else "formatted"
    episodes: list[ScriptFormatEpisodeResult] = []
    for source in sources:
        item = metadata_by_id.get(source["episodeId"])
        draft_path = base / CHECKED_SCRIPT_EPISODES_PATH / f"{source['episodeId']}.txt"
        if not item or item.get("sourceHash") != source_hash(source["text"]) or not draft_path.exists():
            return None
        formatted = remove_blank_lines(draft_path.read_text(encoding="utf-8"))
        episode_source_mode = "original" if item.get("sourceMode", source_mode) == "original" else "formatted"
        episode_check_performed = item.get("checkPerformed", metadata.get("checkPerformed")) is not False
        llm_error = str(item.get("llmError") or "")
        issues = inspect_formatted_episode(source["text"], formatted) if episode_check_performed else []
        if llm_error and episode_check_performed:
            issues.insert(0, "LLM 输出异常")
        episodes.append(ScriptFormatEpisodeResult(
            episodeId=source["episodeId"], title=str(item.get("title") or source["title"]),
            status="fail" if issues else "pass", changed=bool(item.get("changed", formatted != source["text"])),
            validationIssues=issues, llmError=llm_error,
            originalScript=source["text"], formattedScript=formatted,
            manuallyEdited=bool(item.get("manuallyEdited")),
            sourceMode=episode_source_mode, checkPerformed=episode_check_performed,
        ))
    aggregate_source_mode = "original" if all(episode.sourceMode == "original" for episode in episodes) else "formatted"
    return build_project_result(
        episodes, prompt_id=str(metadata.get("promptId") or ""), source_mode=aggregate_source_mode,
        check_performed=all(episode.checkPerformed for episode in episodes), saved_at=str(metadata.get("savedAt") or ""),
    )


def read_checked_episode_texts(base: Path) -> list[dict[str, str]]:
    result = load_project_result_from_base(base)
    if result is None:
        raise ValueError("当前项目没有与原始分集稿匹配的有效校检稿，请先完成剧本格式化校检。")
    return [{"episodeId": episode.episodeId, "title": episode.title, "text": episode.formattedScript} for episode in result.episodes]


def read_checked_script_text(base: Path) -> str:
    return "\n".join(episode["text"] for episode in read_checked_episode_texts(base))
