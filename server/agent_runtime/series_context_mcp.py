from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path
from typing import Any

from mcp.server import MCPServer
from mcp.types import ToolAnnotations


EPISODE_ID_RE = re.compile(r"EP\d{1,5}", re.IGNORECASE)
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
    project = read_json(safe_path(root, Path("project.json")), {})
    episodes = []
    episode_dir = safe_path(root, Path("input/episodes"))
    for path in sorted(episode_dir.glob("EP*.txt"), key=lambda item: item.name):
        text = path.read_text(encoding="utf-8", errors="replace")
        episodes.append({
            "episodeId": path.stem.upper(),
            "characters": len(text),
            "lines": len(text.splitlines()),
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "sourceRef": f"input/episodes/{path.name}",
        })
    return {
        "stage": os.environ.get("STORYBOARD_AGENT_STAGE", ""),
        "project": {
            "projectId": project.get("projectId", ""),
            "seriesTitle": project.get("name", ""),
            "parameters": project.get("options", {}),
        },
        "episodeCount": len(episodes),
        "episodes": episodes,
        "formalArtifacts": {name: safe_path(root, path).is_file() for name, path in ARTIFACT_PATHS.items()},
    }


def episode_batch(root: Path, arguments: dict[str, Any]) -> dict[str, Any]:
    episode_ids = arguments.get("episode_ids")
    if not isinstance(episode_ids, list) or not 1 <= len(episode_ids) <= 8:
        raise ValueError("episode_ids must contain 1 to 8 items")
    rows = []
    for raw_id in episode_ids:
        episode_id = str(raw_id or "").upper()
        if not EPISODE_ID_RE.fullmatch(episode_id):
            raise ValueError(f"Invalid episode id: {raw_id}")
        relative = Path("input/episodes") / f"{episode_id}.txt"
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
    episode_dir = safe_path(root, Path("input/episodes"))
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
                    "sourceRef": f"input/episodes/{path.name}",
                    "line": line_number,
                    "text": "\n".join(lines[start:end]),
                })
    return {"queries": results}


@server.tool(
    description="列出锁定项目、项目参数、全部分集长度与哈希，以及已有正式全集产物。所有全集任务必须先调用。",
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


if __name__ == "__main__":
    server.run(transport="stdio")
