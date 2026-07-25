from __future__ import annotations

import json
import hashlib
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import HTTPException

from server.llm.models import ChatMessage, LlmChatRequest
from server.llm.service import call_openai_compatible
from server.logs.service import append_llm_log
from server.projects.service import project_dir, read_project, require_active_root
from server.rulepacks.service import read_active_prompt_by_path
from server.script_check.models import ScriptFormatCheckResult, ScriptFormatEdit, ScriptFormatEpisodeResult
from server.storage.json_io import read_json, write_json


PROMPT_PATH = "script_check/prompt.md"
LINE_ID_RE = re.compile(r"^L([0-9]{6})$")
LINE_TAG_RE = re.compile(r"\[L[0-9]{6}\]")
EPISODE_HEADING_RE = re.compile(
    r"^\s*第\s*[0-9０-９一二三四五六七八九十百零〇两]+\s*集"
    r"(?:\s*[:：—-]\s*.*|\s+.*)?\s*$"
)
CAST_LINE_RE = re.compile(r"^\s*人物\s*[：:]\s*(.+)$")
PARENTHETICAL_RE = re.compile(r"[（(]([^）)]*)[）)]")
NON_DIALOGUE_LABEL_RE = re.compile(r"^(?:人物|场景数|时长|情绪定位|核心冲突|钩子)$")
EPISODE_LABEL_RE = re.compile(r"^第\s*[0-9０-９一二三四五六七八九十百零〇两]+\s*集$")
MAX_CHUNK_CHARS = 18000
SCRIPT_CHECK_ARTIFACT_PATH = Path("artifacts") / "script_check"
CHECKED_SCRIPT_EPISODES_PATH = SCRIPT_CHECK_ARTIFACT_PATH / "episodes"


async def check_script_format(script: str) -> ScriptFormatCheckResult:
    normalized = normalize_newlines(script)
    if not normalized.strip():
        raise HTTPException(status_code=400, detail="剧本为空，无法执行格式化校检。")

    prompt, prompt_id = read_active_prompt_by_path(PROMPT_PATH)
    chunks = split_script_chunks(normalized)
    edits: list[ScriptFormatEdit] = []
    for chunk_index, (start_line, chunk_text) in enumerate(chunks, start=1):
        numbered_script = add_temporary_line_numbers(chunk_text, start_line)
        review_list = build_mandatory_review_list(chunk_text, start_line)
        system_prompt = (
            prompt
            .replace("{{分集剧本}}", numbered_script)
            .replace("{{强制复核清单}}", review_list)
        )
        response = await call_openai_compatible(
            LlmChatRequest(
                stageId="script_check",
                label=f"剧本格式化校检 {chunk_index}/{len(chunks)}",
                promptId=prompt_id,
                jsonMode=True,
                temperature=0,
                maxTokens=8000,
                thinking={"type": "disabled"},
                messages=[
                    ChatMessage(role="system", content=system_prompt),
                    ChatMessage(role="user", content="校检当前分批，只输出规定 JSON。"),
                ],
            )
        )
        try:
            parsed = parse_llm_json(extract_response_content(response))
            edits.extend(validate_edits(normalized, parsed))
        except ValueError as exc:
            append_llm_log({
                "level": "error",
                "stageId": "script_check",
                "label": f"剧本格式化校检 {chunk_index}/{len(chunks)}",
                "promptId": prompt_id,
                "message": "LLM 输出校验失败",
                "detail": str(exc),
            })
            raise
    edits = validate_merged_edits(edits)
    formatted = apply_edits(normalized, edits)
    status = "fail" if edits else "pass"
    result = ScriptFormatCheckResult(
        status=status,
        originalScript=normalized,
        formattedScript=formatted,
        edits=edits,
        promptId=prompt_id,
    )
    append_llm_log({
        "level": "success",
        "stageId": "script_check",
        "label": "剧本格式化校检",
        "promptId": prompt_id,
        "message": "剧本校检完成",
        "detail": f"{len(chunks)} 个分批，{len(edits)} 处改动。",
    })
    return result


async def check_project_script_format(project_id: str) -> ScriptFormatCheckResult:
    base = resolve_project_base(project_id)
    sources = read_source_episodes(base)
    if not sources:
        raise ValueError("当前项目没有已确认的分集稿。")

    combined_script, ranges = combine_source_episodes(sources)
    checked = await check_script_format(combined_script)
    episode_results = distribute_project_result(sources, ranges, checked)
    return ScriptFormatCheckResult(
        status="fail" if any(episode.status == "fail" for episode in episode_results) else "pass",
        sourceMode="formatted",
        originalScript=combined_script,
        formattedScript="\n".join(episode.formattedScript for episode in episode_results),
        edits=checked.edits,
        promptId=checked.promptId,
        episodes=episode_results,
    )


def adopt_project_script_format(project_id: str, episode_drafts: list[dict[str, str]], prompt_id: str = "") -> ScriptFormatCheckResult:
    base = resolve_project_base(project_id)
    sources = read_source_episodes(base)
    if not sources:
        raise ValueError("当前项目没有已确认的分集稿。")

    drafts_by_id: dict[str, str] = {}
    for draft in episode_drafts:
        episode_id = str(draft.get("episodeId") or "")
        if not episode_id or episode_id in drafts_by_id:
            raise ValueError("校检稿分集编号缺失或重复。")
        drafts_by_id[episode_id] = str(draft.get("script") or "")

    source_ids = {source["episodeId"] for source in sources}
    if set(drafts_by_id) != source_ids:
        raise ValueError("校检稿与已确认分集不一致，已拒绝落盘。")

    episodes: list[ScriptFormatEpisodeResult] = []
    for source in sources:
        formatted = remove_blank_lines(drafts_by_id[source["episodeId"]])
        if not formatted.strip():
            raise ValueError(f"{source['episodeId']} 校检稿不能为空。")
        validate_dialogue_fidelity(source["text"], formatted)
        episodes.append(ScriptFormatEpisodeResult(
            episodeId=source["episodeId"],
            title=source["title"],
            status="pass" if formatted == source["text"] else "fail",
            originalScript=source["text"],
            formattedScript=formatted,
        ))

    result = ScriptFormatCheckResult(
        status="fail" if any(episode.status == "fail" for episode in episodes) else "pass",
        sourceMode="formatted",
        checkPerformed=True,
        originalScript="\n".join(episode.originalScript for episode in episodes),
        formattedScript="\n".join(episode.formattedScript for episode in episodes),
        promptId=prompt_id,
        savedAt=now_iso(),
        episodes=episodes,
    )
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
            episodeId=source["episodeId"],
            title=source["title"],
            status="pass",
            originalScript=source["text"],
            formattedScript=source["text"],
        )
        for source in sources
    ]
    script = "\n".join(source["text"] for source in sources)
    result = ScriptFormatCheckResult(
        status="pass",
        sourceMode="original",
        checkPerformed=False,
        originalScript=script,
        formattedScript=script,
        savedAt=now_iso(),
        episodes=episodes,
    )
    persist_project_result(base, result)
    append_llm_log({
        "level": "info",
        "stageId": "script_check",
        "label": "跳过剧本格式化校检",
        "message": "已沿用原始分集稿",
        "detail": f"{len(episodes)} 集已复制到统一剧本真源目录，未调用 LLM。",
    })
    return result


def load_project_script_check(project_id: str) -> ScriptFormatCheckResult | None:
    base = resolve_project_base(project_id)
    return load_project_result_from_base(base)


def save_project_script_draft(project_id: str, episode_id: str, script: str) -> ScriptFormatCheckResult:
    base = resolve_project_base(project_id)
    current = load_project_result_from_base(base)
    if current is None:
        raise FileNotFoundError("当前项目还没有可编辑的校检稿。")
    normalized = remove_blank_lines(script)
    if not normalized.strip():
        raise ValueError("校检稿不能为空。")
    matched = next((episode for episode in current.episodes if episode.episodeId == episode_id), None)
    if matched is None:
        raise FileNotFoundError(f"未找到分集 {episode_id}。")
    validate_dialogue_fidelity(matched.originalScript, normalized)
    matched.formattedScript = normalized
    matched.status = "pass" if normalized == matched.originalScript else "fail"
    matched.edits = []
    matched.manuallyEdited = True
    current.status = "fail" if any(episode.status == "fail" for episode in current.episodes) else "pass"
    current.sourceMode = "formatted"
    current.formattedScript = "\n".join(episode.formattedScript for episode in current.episodes)
    current.edits = []
    current.savedAt = now_iso()
    persist_project_result(base, current)
    return current


def normalize_newlines(value: str) -> str:
    return value.replace("\r\n", "\n").replace("\r", "\n")


def remove_blank_lines(value: str) -> str:
    return "\n".join(line for line in normalize_newlines(value).split("\n") if line.strip()).strip("\n")


def add_temporary_line_numbers(script: str, start_line: int = 1) -> str:
    return "\n".join(f"[L{index:06d}] {line}" for index, line in enumerate(script.split("\n"), start=start_line))


def build_mandatory_review_list(script: str, start_line: int = 1) -> str:
    lines = script.split("\n")
    cast_names = extract_cast_names(script)

    review_items: list[str] = []
    for offset, line in enumerate(lines):
        colon_positions = [position for marker in ("：", ":") if (position := line.find(marker)) >= 0]
        if not colon_positions:
            continue
        colon_position = min(colon_positions)
        prefix = line[:colon_position].strip()
        content = line[colon_position + 1:]
        if prefix == "人物":
            continue

        reasons: list[str] = []
        role = next((name for name in cast_names if prefix.startswith(name)), None)
        attached_voice_marker = bool(
            role and re.fullmatch(r"(?:OS|VO)", prefix[len(role):], flags=re.I)
        )
        if attached_voice_marker:
            reasons.append("OS/VO 紧贴角色名，只补空格，不得生成动作行")
        elif role and not is_legal_dialogue_prefix(prefix, role):
            reasons.append("冒号前含角色名之外的描述，必须拆分")
        if not attached_voice_marker and re.search(r"(?i)(?:os|vo)\s*$", prefix) and not re.fullmatch(
            rf"{re.escape(role or '')}\s+(?:OS|VO)", prefix, flags=re.I
        ):
            reasons.append("OS/VO 标记不规范，必须统一并拆出前置描述")
        if re.search(r"[（(][^）)]+[）)]", content):
            reasons.append("台词内含括号内容，若为表演或动作必须按顺序拆分")

        if reasons:
            line_id = start_line + offset
            review_items.append(f"- [L{line_id:06d}] {'；'.join(dict.fromkeys(reasons))}：{line}")

    if not review_items:
        return "程序未发现确定性候选行；仍须逐行完成全部规则检查。"
    return "\n".join(review_items)


def is_legal_dialogue_prefix(prefix: str, role: str) -> bool:
    if prefix == role:
        return True
    suffix = prefix[len(role):].strip()
    if re.fullmatch(r"[（(][^）)]+[）)]", suffix):
        return True
    return bool(re.fullmatch(r"(?:OS|VO)", suffix, flags=re.I)) and prefix[len(role):].startswith(" ")


def split_script_chunks(script: str, max_chars: int = MAX_CHUNK_CHARS) -> list[tuple[int, str]]:
    lines = script.split("\n")
    unit_starts = [index for index, line in enumerate(lines) if EPISODE_HEADING_RE.fullmatch(line)]
    if not unit_starts or unit_starts[0] != 0:
        unit_starts.insert(0, 0)
    units: list[tuple[int, list[str]]] = []
    for unit_index, start in enumerate(unit_starts):
        end = unit_starts[unit_index + 1] if unit_index + 1 < len(unit_starts) else len(lines)
        units.extend(split_oversized_unit(start, lines[start:end], max_chars))

    # Each confirmed episode gets its own LLM pass. This keeps the model focused
    # while preserving global line numbers for edit validation and distribution.
    return [(start + 1, "\n".join(unit_lines)) for start, unit_lines in units]


def split_oversized_unit(start: int, lines: list[str], max_chars: int) -> list[tuple[int, list[str]]]:
    pieces: list[tuple[int, list[str]]] = []
    piece_start = start
    piece: list[str] = []
    for offset, line in enumerate(lines):
        next_length = len("\n".join([*piece, line]))
        if piece and next_length > max_chars:
            pieces.append((piece_start, piece))
            piece_start = start + offset
            piece = []
        piece.append(line)
    if piece:
        pieces.append((piece_start, piece))
    return pieces


def validate_merged_edits(edits: list[ScriptFormatEdit]) -> list[ScriptFormatEdit]:
    ordered = sorted(edits, key=lambda edit: parse_line_id(edit.startLine))
    previous_end = 0
    for edit in ordered:
        start = parse_line_id(edit.startLine)
        end = parse_line_id(edit.endLine)
        if start <= previous_end:
            raise ValueError("LLM 分批修改项存在重叠，已拒绝应用。")
        previous_end = end
    return ordered


def validate_edits(script: str, payload: dict[str, Any]) -> list[ScriptFormatEdit]:
    raw_edits = payload.get("edits")
    if not isinstance(raw_edits, list):
        raise ValueError("LLM 输出缺少 edits 数组。")

    lines = script.split("\n")
    cast_names = extract_cast_names(script)
    prepared_edits: list[tuple[int, int, str]] = []
    for index, raw_edit in enumerate(raw_edits, start=1):
        if not isinstance(raw_edit, dict):
            raise ValueError(f"第 {index} 个修改项不是对象。")
        start_id = string_field(raw_edit, "start_line", "startLine")
        end_id = string_field(raw_edit, "end_line", "endLine")
        replacement = normalize_newlines(string_field(raw_edit, "replacement"))
        prepared_edits.append((parse_line_id(start_id), parse_line_id(end_id), replacement))

    prepared_edits = collapse_redundant_overlaps(prepared_edits)
    edits: list[ScriptFormatEdit] = []
    previous_end = 0
    for index, (start, end, replacement) in enumerate(prepared_edits, start=1):
        start_id = f"L{start:06d}"
        end_id = f"L{end:06d}"
        if start > end or end > len(lines):
            raise ValueError(f"第 {index} 个修改项的行号范围无效。")
        if start <= previous_end:
            raise ValueError(f"第 {index} 个修改项与前一项重叠。")
        expected_source = "\n".join(lines[start - 1:end])
        if LINE_TAG_RE.search(replacement):
            raise ValueError(f"第 {index} 个修改项的 replacement 含临时行号。")
        if any(not line.strip() for line in replacement.split("\n")):
            raise ValueError(f"第 {index} 个修改项的 replacement 含纯空白行。")
        validate_dialogue_fidelity(expected_source, replacement, cast_names, index)
        edits.append(
            ScriptFormatEdit(
                startLine=start_id,
                endLine=end_id,
                sourceText=expected_source,
                replacement=replacement,
            )
        )
        previous_end = end

    declared_status = payload.get("status")
    expected_status = "fail" if edits else "pass"
    if declared_status != expected_status:
        raise ValueError("LLM 输出的 status 与 edits 不一致。")
    return edits


def collapse_redundant_overlaps(edits: list[tuple[int, int, str]]) -> list[tuple[int, int, str]]:
    ordered = sorted(edits, key=lambda item: (item[0], -item[1]))
    collapsed: list[tuple[int, int, str]] = []
    for candidate in ordered:
        candidate_start, candidate_end, candidate_replacement = candidate
        if not collapsed:
            collapsed.append(candidate)
            continue
        previous_start, previous_end, previous_replacement = collapsed[-1]
        if candidate_start > previous_end:
            collapsed.append(candidate)
            continue
        if candidate_end <= previous_end:
            previous_lines = previous_replacement.split("\n")
            previous_span = previous_end - previous_start + 1
            offset = candidate_start - previous_start
            candidate_span = candidate_end - candidate_start + 1
            if len(previous_lines) == previous_span and previous_lines[offset:offset + candidate_span] == candidate_replacement.split("\n"):
                continue
        raise ValueError("LLM 修改项存在内容冲突的重叠，已拒绝应用。")
    return sorted(collapsed, key=lambda item: (item[0], item[1]))


def apply_edits(script: str, edits: list[ScriptFormatEdit]) -> str:
    lines = script.split("\n")
    for edit in reversed(edits):
        start = parse_line_id(edit.startLine)
        end = parse_line_id(edit.endLine)
        replacement_lines = edit.replacement.split("\n")
        lines[start - 1:end] = replacement_lines
    return "\n".join(lines)


def string_field(value: dict[str, Any], *keys: str) -> str:
    for key in keys:
        candidate = value.get(key)
        if isinstance(candidate, str):
            return candidate
    raise ValueError(f"LLM 修改项缺少字符串字段：{' / '.join(keys)}。")


def parse_line_id(value: str) -> int:
    match = LINE_ID_RE.fullmatch(value)
    if not match:
        raise ValueError(f"无效临时行号：{value}。")
    return int(match.group(1))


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


def validate_dialogue_fidelity(
    source_text: str,
    replacement: str,
    cast_names: list[str] | None = None,
    edit_index: int | None = None,
) -> None:
    speakers = dialogue_speakers(source_text, replacement, cast_names or [])
    source_dialogue = extract_dialogue_sequence(source_text, speakers)
    replacement_dialogue = extract_dialogue_sequence(replacement, speakers)
    prefix = f"第 {edit_index} 个修改项" if edit_index is not None else "校检稿"
    if source_dialogue != replacement_dialogue:
        raise ValueError(f"{prefix}改变了台词文字、标点、顺序、说话人或 OS/VO 类型，已拒绝应用。")

    replacement_flat = canonical_fidelity_text(replacement)
    cursor = 0
    for fragment in PARENTHETICAL_RE.findall(source_text):
        protected = canonical_fidelity_text(fragment)
        if not protected:
            continue
        position = replacement_flat.find(protected, cursor)
        if position < 0:
            raise ValueError(f"{prefix}删除或改写了原文括号内容，已拒绝应用。")
        cursor = position + len(protected)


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
        if prefix and len(prefix) <= 24 and prefix not in speakers:
            speakers.append(prefix)
    return speakers


def extract_dialogue_sequence(text: str, speakers: list[str]) -> list[tuple[str, str, str]]:
    sequence: list[tuple[str, str, str]] = []
    for line in normalize_newlines(text).split("\n"):
        stripped = line.strip()
        if not stripped:
            continue
        marker = find_dialogue_marker(stripped, speakers)
        if marker is None:
            if sequence and is_dialogue_continuation(stripped):
                previous = sequence[-1]
                sequence[-1] = (previous[0], previous[1], previous[2] + canonical_fidelity_text(stripped))
            continue
        speaker, speaker_end, colon_position = marker
        descriptor = stripped[speaker_end:colon_position]
        mode_match = re.search(r"(?i)(OS|VO)\s*$", descriptor)
        if not mode_match:
            mode_match = re.match(r"\s*[（(]\s*(OS|VO)\s*[）)]", stripped[colon_position + 1:], flags=re.I)
        mode = mode_match.group(1).upper() if mode_match else "DIALOGUE"
        content = stripped[colon_position + 1:]
        if mode_match and mode_match.re.pattern.startswith(r"\s*[（(]"):
            content = content[mode_match.end():]
        content = content.split("△", 1)[0]
        content = PARENTHETICAL_RE.sub("", content)
        canonical_content = canonical_fidelity_text(content)
        item = (speaker, mode, canonical_content)
        if sequence and sequence[-1][:2] == item[:2]:
            previous = sequence[-1]
            sequence[-1] = (previous[0], previous[1], previous[2] + canonical_content)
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


def is_dialogue_continuation(line: str) -> bool:
    if line.startswith("△") or EPISODE_HEADING_RE.fullmatch(line):
        return False
    if re.match(r"^\s*\d+\s*-\s*\d+", line):
        return False
    return not re.match(r"^\s*(?:人物|场景数|时长|情绪定位|核心冲突|钩子)\s*[：:]", line)


def first_colon_position(value: str) -> int:
    positions = [position for marker in ("：", ":") if (position := value.find(marker)) >= 0]
    return min(positions) if positions else -1


def canonical_fidelity_text(value: str) -> str:
    return re.sub(r"\s+", "", value)


def extract_response_content(response: dict[str, Any]) -> str:
    choices = response.get("choices")
    if isinstance(choices, list) and choices:
        choice = choices[0] if isinstance(choices[0], dict) else {}
        message = choice.get("message") if isinstance(choice.get("message"), dict) else {}
        content = message.get("content")
        if isinstance(content, str) and content.strip():
            return content
        finish_reason = str(choice.get("finish_reason") or "")
        reasoning_content = message.get("reasoning_content")
        if finish_reason == "length":
            raise ValueError("模型输出达到上限且未生成校检 JSON，已拒绝落盘。")
        if isinstance(reasoning_content, str) and reasoning_content.strip():
            raise ValueError("模型只返回了思考内容，未生成校检 JSON，已拒绝落盘。")
    raise ValueError("LLM 响应中没有可读取的校检内容，已拒绝落盘。")


def parse_llm_json(text: str) -> dict[str, Any]:
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip(), flags=re.I)
    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError:
        repaired = repair_unescaped_json_quotes(cleaned)
        try:
            parsed = json.loads(repaired)
        except json.JSONDecodeError as exc:
            raise ValueError("LLM 未返回有效 JSON。") from exc
    if not isinstance(parsed, dict):
        raise ValueError("LLM 输出必须是 JSON 对象。")
    return parsed


def repair_unescaped_json_quotes(text: str) -> str:
    """Repair literal quotes inside JSON strings without changing parsed content."""
    result: list[str] = []
    in_string = False
    index = 0
    while index < len(text):
        character = text[index]
        if character == "\\" and in_string:
            result.append(character)
            if index + 1 < len(text):
                index += 1
                result.append(text[index])
        elif character != '"':
            result.append(character)
        elif not in_string:
            in_string = True
            result.append(character)
        else:
            next_index = index + 1
            while next_index < len(text) and text[next_index].isspace():
                next_index += 1
            if next_index >= len(text) or text[next_index] in ":,}]":
                in_string = False
                result.append(character)
            else:
                result.append('\\"')
        index += 1
    return "".join(result)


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
        if not text:
            continue
        episodes.append({
            "episodeId": path.stem,
            "title": text.split("\n", 1)[0].strip() or path.stem,
            "text": text,
        })
    return episodes


def combine_source_episodes(sources: list[dict[str, str]]) -> tuple[str, dict[str, tuple[int, int]]]:
    ranges: dict[str, tuple[int, int]] = {}
    current_line = 1
    for source in sources:
        line_count = len(source["text"].split("\n"))
        ranges[source["episodeId"]] = (current_line, current_line + line_count - 1)
        current_line += line_count
    return "\n".join(source["text"] for source in sources), ranges


def distribute_project_result(
    sources: list[dict[str, str]],
    ranges: dict[str, tuple[int, int]],
    checked: ScriptFormatCheckResult,
) -> list[ScriptFormatEpisodeResult]:
    results: list[ScriptFormatEpisodeResult] = []
    for source in sources:
        episode_id = source["episodeId"]
        range_start, range_end = ranges[episode_id]
        local_edits: list[ScriptFormatEdit] = []
        for edit in checked.edits:
            edit_start = parse_line_id(edit.startLine)
            edit_end = parse_line_id(edit.endLine)
            intersects = edit_start <= range_end and edit_end >= range_start
            if not intersects:
                continue
            if edit_start < range_start or edit_end > range_end:
                raise ValueError(f"LLM 修改项跨越了 {episode_id} 分集边界，已拒绝落盘。")
            local_edits.append(ScriptFormatEdit(
                startLine=f"L{edit_start - range_start + 1:06d}",
                endLine=f"L{edit_end - range_start + 1:06d}",
                sourceText=edit.sourceText,
                replacement=edit.replacement,
            ))
        formatted = apply_edits(source["text"], local_edits)
        results.append(ScriptFormatEpisodeResult(
            episodeId=episode_id,
            title=source["title"],
            status="fail" if local_edits else "pass",
            originalScript=source["text"],
            formattedScript=formatted,
            edits=local_edits,
        ))
    return results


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
        truth_text = episode.formattedScript if result.sourceMode == "formatted" else episode.originalScript
        temporary.write_text(remove_blank_lines(truth_text), encoding="utf-8")
        temporary.replace(target)
        episode_metadata.append({
            "episodeId": episode.episodeId,
            "title": episode.title,
            "status": episode.status,
            "sourceHash": source_hash(episode.originalScript),
            "edits": [edit.model_dump() for edit in episode.edits] if result.sourceMode == "formatted" else [],
            "manuallyEdited": episode.manuallyEdited,
        })
    for stale_path in drafts_dir.glob("*.txt"):
        if stale_path.name not in expected_files:
            stale_path.unlink()
    write_json(artifact_dir / "result.json", {
        "status": result.status,
        "sourceMode": result.sourceMode,
        "checkPerformed": result.checkPerformed,
        "promptId": result.promptId,
        "savedAt": result.savedAt,
        "episodes": episode_metadata,
    })


def load_project_result_from_base(base: Path) -> ScriptFormatCheckResult | None:
    artifact_dir = base / SCRIPT_CHECK_ARTIFACT_PATH
    metadata = read_json(artifact_dir / "result.json", None)
    if not isinstance(metadata, dict) or not isinstance(metadata.get("episodes"), list):
        return None
    sources = read_source_episodes(base)
    metadata_by_id = {
        str(item.get("episodeId")): item
        for item in metadata["episodes"]
        if isinstance(item, dict) and item.get("episodeId")
    }
    if len(metadata_by_id) != len(sources):
        return None
    source_mode = "original" if metadata.get("sourceMode") == "original" else "formatted"
    check_performed = metadata.get("checkPerformed") is not False
    episodes: list[ScriptFormatEpisodeResult] = []
    for source in sources:
        episode_id = source["episodeId"]
        item = metadata_by_id.get(episode_id)
        draft_path = base / CHECKED_SCRIPT_EPISODES_PATH / f"{episode_id}.txt"
        if not item or item.get("sourceHash") != source_hash(source["text"]) or not draft_path.exists():
            return None
        formatted = remove_blank_lines(draft_path.read_text(encoding="utf-8"))
        try:
            validate_dialogue_fidelity(source["text"], formatted)
        except ValueError:
            return None
        edits = [ScriptFormatEdit(**edit) for edit in item.get("edits", []) if isinstance(edit, dict)]
        episodes.append(ScriptFormatEpisodeResult(
            episodeId=episode_id,
            title=str(item.get("title") or source["title"]),
            status=item.get("status") if item.get("status") in {"pass", "fail"} else "pass" if formatted == source["text"] else "fail",
            originalScript=source["text"],
            formattedScript=formatted,
            edits=edits,
            manuallyEdited=bool(item.get("manuallyEdited")),
        ))
    original_script = "\n".join(episode.originalScript for episode in episodes)
    formatted_script = "\n".join(episode.formattedScript for episode in episodes)
    return ScriptFormatCheckResult(
        status=metadata.get("status") if metadata.get("status") in {"pass", "fail"} else "fail" if any(episode.status == "fail" for episode in episodes) else "pass",
        sourceMode=source_mode,
        checkPerformed=check_performed,
        originalScript=original_script,
        formattedScript=formatted_script,
        edits=[],
        promptId=str(metadata.get("promptId") or ""),
        savedAt=str(metadata.get("savedAt") or ""),
        episodes=episodes,
    )


def read_checked_episode_texts(base: Path) -> list[dict[str, str]]:
    result = load_project_result_from_base(base)
    if result is None:
        raise ValueError("当前项目没有与原始分集稿匹配的有效校检稿，请先完成剧本格式化校检。")
    return [
        {
            "episodeId": episode.episodeId,
            "title": episode.title,
            "text": episode.formattedScript,
        }
        for episode in result.episodes
    ]


def read_checked_script_text(base: Path) -> str:
    return "\n".join(episode["text"] for episode in read_checked_episode_texts(base))
