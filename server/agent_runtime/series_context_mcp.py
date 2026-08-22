from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path
from typing import Any

from mcp.server import MCPServer
from mcp.types import ToolAnnotations

try:
    from server.agent_runtime.scene_header import parse_scene_header
except ModuleNotFoundError:
    # The MCP server is launched as a standalone script in the locked runtime.
    from scene_header import parse_scene_header


EPISODE_ID_RE = re.compile(r"EP\d{1,5}", re.IGNORECASE)
EPISODE_ROOT = Path("artifacts/script_check/episodes")
ARTIFACT_PATHS = {
    "screenplay-analysis": Path("artifacts/series/screenplay-analysis.json"),
    "project-direction": Path("artifacts/series/project-direction.json"),
    "project-art-direction": Path("artifacts/series/project-art-direction.json"),
    "asset-catalog": Path("artifacts/series/asset-catalog.json"),
    "continuity-sheet": Path("artifacts/series/continuity-sheet.json"),
    "revision-base": Path("artifacts/series/revision-base.json"),
}

server = MCPServer(
    name="storyboard-series-context",
    title="Storyboard Series Context",
    description="Read-only access to a locked series-production snapshot.",
    version="0.2.0",
)
READ_ONLY_TOOL = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False)


def context_root() -> Path:
    configured = os.environ.get("STORYBOARD_AGENT_CONTEXT_ROOT", "").strip()
    if not configured:
        raise RuntimeError("Missing STORYBOARD_AGENT_CONTEXT_ROOT")
    root = Path(configured).resolve()
    if not root.is_dir():
        raise RuntimeError("Series context root does not exist")
    return root


def safe_path(root: Path, relative: Path) -> Path:
    target = (root / relative).resolve()
    target.relative_to(root)
    return target


def read_json(path: Path, fallback: Any) -> Any:
    if not path.is_file():
        return fallback
    return json.loads(path.read_text(encoding="utf-8"))


def series_manifest(root: Path) -> dict[str, Any]:
    stage = os.environ.get("STORYBOARD_AGENT_STAGE", "")
    project = read_json(safe_path(root, Path("project.json")), {}) if stage != "series-screenplay" else {}
    episodes = []
    episode_dir = safe_path(root, EPISODE_ROOT)
    for path in sorted(episode_dir.glob("EP*.txt"), key=lambda item: item.name):
        row: dict[str, Any] = {
            "episodeId": path.stem.upper(),
            "sourceRef": f"artifacts/script_check/episodes/{path.name}",
        }
        if stage != "series-screenplay":
            text = path.read_text(encoding="utf-8", errors="replace")
            row.update({
                "characters": len(text),
                "lines": len(text.splitlines()),
                "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            })
        episodes.append(row)
    manifest: dict[str, Any] = {
        "stage": stage,
        "episodeCount": len(episodes),
        "episodes": episodes,
    }
    if stage != "series-screenplay":
        manifest["project"] = {
            "projectId": project.get("projectId", ""),
            "seriesTitle": project.get("name", ""),
            "parameters": project.get("options", {}),
        }
        manifest["formalArtifacts"] = {name: safe_path(root, path).is_file() for name, path in ARTIFACT_PATHS.items()}
        manifest["sceneManifest"] = normalized_scene_manifest(root)
    return manifest


def normalized_scene_manifest(root: Path) -> list[dict[str, Any]]:
    locked = read_json(safe_path(root, Path("task-scene-manifest.json")), {})
    if isinstance(locked, dict) and isinstance(locked.get("scenes"), list):
        return [
            {
                "sceneId": str(row.get("scene_id") or ""),
                "episodeId": str(row.get("episode_id") or ""),
                "sceneOrder": row.get("scene_order"),
                "sceneTitle": str(row.get("scene_title") or ""),
                "sourceRef": str(row.get("source_ref") or ""),
                "scriptUnitCount": row.get("script_unit_count"),
            }
            for row in locked["scenes"]
        ]
    rows: list[dict[str, Any]] = []
    scene_order = 0
    episode_dir = safe_path(root, EPISODE_ROOT)
    for path in sorted(episode_dir.glob("EP*.txt"), key=lambda item: item.name):
        episode_id = path.stem.upper()
        text = path.read_text(encoding="utf-8", errors="replace")
        lines = text.splitlines()
        matches = [
            (line_number, parsed)
            for line_number, line in enumerate(lines)
            if (parsed := parse_scene_header(line))
        ]
        for index, (line_number, match) in enumerate(matches):
            scene_order += 1
            end_line = matches[index + 1][0] if index + 1 < len(matches) else len(lines)
            units = [line.strip() for line in lines[line_number + 1:end_line] if line.strip()]
            rows.append({
                "sceneId": f"{episode_id}-SC{match[1]:02d}",
                "episodeId": episode_id,
                "sceneOrder": scene_order,
                "sceneTitle": match[2],
                "sourceRef": f"artifacts/script_check/episodes/{path.name}",
                "scriptUnitCount": max(1, len(units)),
            })
    return rows


def episode_batch(root: Path, arguments: dict[str, Any]) -> dict[str, Any]:
    episode_ids = arguments.get("episode_ids")
    if not isinstance(episode_ids, list) or not 1 <= len(episode_ids) <= 8:
        raise ValueError("episode_ids must contain 1 to 8 items")
    rows = []
    for raw_id in episode_ids:
        episode_id = str(raw_id or "").upper()
        if not EPISODE_ID_RE.fullmatch(episode_id):
            raise ValueError(f"Invalid episode id: {raw_id}")
        relative = EPISODE_ROOT / f"{episode_id}.txt"
        path = safe_path(root, relative)
        if not path.is_file():
            raise FileNotFoundError(relative.as_posix())
        rows.append({"episodeId": episode_id, "sourceRef": relative.as_posix(), "text": path.read_text(encoding="utf-8", errors="replace")})
    return {"episodes": rows}


def series_artifact(root: Path, arguments: dict[str, Any]) -> dict[str, Any]:
    name = str(arguments.get("artifact") or "")
    if name not in ARTIFACT_PATHS:
        raise ValueError("Unsupported series artifact")
    relative = ARTIFACT_PATHS[name]
    path = safe_path(root, relative)
    if not path.is_file():
        raise FileNotFoundError(relative.as_posix())
    return {"artifact": name, "sourceRef": relative.as_posix(), "value": read_json(path, None)}


def search_text(root: Path, arguments: dict[str, Any]) -> dict[str, Any]:
    queries = arguments.get("queries")
    episode_ids = arguments.get("episode_ids") or []
    if not isinstance(queries, list) or not 1 <= len(queries) <= 8:
        raise ValueError("queries must contain 1 to 8 items")
    normalized_queries = [str(value).strip() for value in queries if str(value).strip()]
    if len(normalized_queries) != len(queries):
        raise ValueError("queries cannot contain empty values")
    allowed_ids = {str(value).upper() for value in episode_ids}
    if any(not EPISODE_ID_RE.fullmatch(value) for value in allowed_ids):
        raise ValueError("episode_ids contains an invalid id")
    episode_dir = safe_path(root, EPISODE_ROOT)
    results: dict[str, list[dict[str, Any]]] = {query: [] for query in normalized_queries}
    for path in sorted(episode_dir.glob("EP*.txt"), key=lambda item: item.name):
        episode_id = path.stem.upper()
        if allowed_ids and episode_id not in allowed_ids:
            continue
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        for line_number, line in enumerate(lines, start=1):
            for query in normalized_queries:
                if query.casefold() not in line.casefold() or len(results[query]) >= 30:
                    continue
                start = max(0, line_number - 2)
                end = min(len(lines), line_number + 1)
                results[query].append({
                    "episodeId": episode_id,
                    "sourceRef": f"artifacts/script_check/episodes/{path.name}",
                    "line": line_number,
                    "text": "\n".join(lines[start:end]),
                })
    return {"queries": results}


def scene_units(root: Path, arguments: dict[str, Any]) -> dict[str, Any]:
    requested = arguments.get("scene_ids")
    if not isinstance(requested, list) or not 1 <= len(requested) <= 8:
        raise ValueError("scene_ids must contain 1 to 8 items")
    manifest = {str(row.get("sceneId") or ""): row for row in normalized_scene_manifest(root)}
    results: list[dict[str, Any]] = []
    cache: dict[str, tuple[list[str], list[tuple[int, tuple[int, int, str]]]]] = {}
    for raw_id in requested:
        scene_id = str(raw_id or "").upper()
        row = manifest.get(scene_id)
        if row is None:
            raise ValueError(f"Unknown locked scene id: {raw_id}")
        episode_id = str(row["episodeId"])
        if episode_id not in cache:
            path = safe_path(root, EPISODE_ROOT / f"{episode_id}.txt")
            text = path.read_text(encoding="utf-8", errors="replace")
            lines = text.splitlines()
            cache[episode_id] = (
                lines,
                [
                    (line_number, parsed)
                    for line_number, line in enumerate(lines)
                    if (parsed := parse_scene_header(line))
                ],
            )
        lines, matches = cache[episode_id]
        local_number = int(scene_id.rsplit("SC", 1)[1])
        match_index = next((index for index, (_, match) in enumerate(matches) if match[1] == local_number), None)
        if match_index is None:
            raise ValueError(f"Locked scene cannot be located in screenplay: {scene_id}")
        line_number, _ = matches[match_index]
        end_line = matches[match_index + 1][0] if match_index + 1 < len(matches) else len(lines)
        units = [line.strip() for line in lines[line_number + 1:end_line] if line.strip()]
        results.append({**row, "units": [{"scriptOrder": index, "text": unit} for index, unit in enumerate(units, start=1)]})
    return {"scenes": results}


@server.tool(
    description="列出当前阶段允许读取的锁定输入索引。剧本分析只返回集号顺序与正文路径；其他阶段按职责返回项目参数、来源摘要及正式产物状态。",
    annotations=READ_ONLY_TOOL,
    structured_output=True,
)
def get_series_manifest() -> dict[str, Any]:
    return series_manifest(context_root())


@server.tool(
    description="按 episode_ids 读取 1 至 8 集锁定剧本正文。应分批调用并覆盖 manifest 中的全部分集，必要时可以重复读取。",
    annotations=READ_ONLY_TOOL,
    structured_output=True,
)
def read_episode_batch(episode_ids: list[str]) -> dict[str, Any]:
    return episode_batch(context_root(), {"episode_ids": episode_ids})


@server.tool(
    description="读取锁定的全集产物。artifact 可选 screenplay-analysis、project-direction、project-art-direction、asset-catalog、continuity-sheet、revision-base。",
    annotations=READ_ONLY_TOOL,
    structured_output=True,
)
def read_series_artifact(artifact: str) -> dict[str, Any]:
    return series_artifact(context_root(), {"artifact": artifact})


@server.tool(
    description="按关键词定向搜索锁定剧本并返回命中行附近文本。用于完成全量通读后的专项核验，避免为核对少量事实重复读取全集。",
    annotations=READ_ONLY_TOOL,
    structured_output=True,
)
def search_series_text(queries: list[str], episode_ids: list[str] | None = None) -> dict[str, Any]:
    return search_text(context_root(), {"queries": queries, "episode_ids": episode_ids or []})


@server.tool(
    description="按规范 scene_id 读取 1 至 8 场剧本，并返回程序锁定的逐单元 scriptOrder。场记用它确认本场出现资产及场末事实。",
    annotations=READ_ONLY_TOOL,
    structured_output=True,
)
def read_scene_units(scene_ids: list[str]) -> dict[str, Any]:
    return scene_units(context_root(), {"scene_ids": scene_ids})


if __name__ == "__main__":
    server.run(transport="stdio")
