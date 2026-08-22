from __future__ import annotations

import re


SCENE_HEADER_RE = re.compile(
    r"^\s*(?P<episode>\d+)\s*[-－—–]\s*(?P<scene>\d+)"
    r"(?=$|\s|[【\[]).*$"
)


def parse_scene_header(line: str) -> tuple[int, int, str] | None:
    """Extract scene numbering without changing the screenplay header text."""
    match = SCENE_HEADER_RE.fullmatch(line)
    if not match:
        return None
    return int(match.group("episode")), int(match.group("scene")), line.strip()
