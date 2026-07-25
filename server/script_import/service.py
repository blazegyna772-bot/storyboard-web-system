from __future__ import annotations

import base64
import binascii
import re
from html.parser import HTMLParser
from io import BytesIO
from pathlib import Path

from docx import Document
from docx.table import Table
from docx.text.paragraph import Paragraph
from markdown_it import MarkdownIt

from server.script_import.models import ScriptImportResult


MAX_SCRIPT_FILE_BYTES = 20 * 1024 * 1024
SUPPORTED_EXTENSIONS = {".txt", ".md", ".docx"}


def convert_script_file(filename: str, data_url: str) -> ScriptImportResult:
    safe_name = Path(filename).name
    extension = Path(safe_name).suffix.lower()
    if extension == ".doc":
        raise ValueError("暂不支持旧版 .doc，请先另存为 .docx。")
    if extension not in SUPPORTED_EXTENSIONS:
        raise ValueError("仅支持 .txt、.md 和 .docx 剧本文件。")

    payload = decode_data_url(data_url)
    if not payload:
        raise ValueError("导入文件为空。")
    if len(payload) > MAX_SCRIPT_FILE_BYTES:
        raise ValueError("导入文件超过 20 MB 限制。")

    warnings: list[str] = []
    if extension == ".docx":
        text = extract_docx_text(payload)
        warnings.append("已按 Word 段落、手动换行和表格顺序提取为纯文本。")
        source_format = "docx"
    else:
        decoded = decode_text_bytes(payload)
        if extension == ".md":
            text = extract_markdown_text(decoded)
            warnings.append("已移除 Markdown 标题、列表和强调等展示标记。")
            source_format = "md"
        else:
            text = decoded
            source_format = "txt"

    normalized = normalize_extracted_text(text)
    if not normalized:
        raise ValueError("文件中没有可用的剧本文字。")
    return ScriptImportResult(
        filename=safe_name,
        sourceFormat=source_format,
        text=normalized,
        characterCount=len(normalized),
        warnings=warnings,
    )


def decode_data_url(value: str) -> bytes:
    if not isinstance(value, str) or "," not in value:
        raise ValueError("文件上传数据无效。")
    header, encoded = value.split(",", 1)
    if not header.startswith("data:") or ";base64" not in header.lower():
        raise ValueError("文件上传数据必须使用 base64。")
    try:
        return base64.b64decode(encoded, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValueError("文件 base64 解码失败。") from exc


def decode_text_bytes(payload: bytes) -> str:
    if payload.startswith((b"\xff\xfe", b"\xfe\xff")):
        return payload.decode("utf-16")
    if payload.startswith(b"\xef\xbb\xbf"):
        return payload.decode("utf-8-sig")
    if b"\x00" in payload[:200]:
        try:
            return payload.decode("utf-16")
        except UnicodeDecodeError:
            pass
    for encoding in ("utf-8", "gb18030"):
        try:
            return payload.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise ValueError("文本编码无法识别，请转为 UTF-8 后重试。")


def extract_docx_text(payload: bytes) -> str:
    try:
        document = Document(BytesIO(payload))
    except Exception as exc:
        raise ValueError("Word 文件无法解析，请确认文件未损坏且格式为 .docx。") from exc

    lines: list[str] = []
    for block in document.iter_inner_content():
        if isinstance(block, Paragraph):
            lines.extend(block.text.splitlines() or [block.text])
        elif isinstance(block, Table):
            lines.extend(extract_table_lines(block))
    return "\n".join(lines)


def extract_table_lines(table: Table) -> list[str]:
    lines: list[str] = []
    for row in table.rows:
        values: list[str] = []
        for cell in row.cells:
            value = " / ".join(part.strip() for part in cell.text.splitlines() if part.strip())
            if value and (not values or values[-1] != value):
                values.append(value)
        if values:
            lines.append(" ".join(values))
    return lines


def extract_markdown_text(value: str) -> str:
    tokens = MarkdownIt("commonmark").parse(value)
    lines: list[str] = []
    for token in tokens:
        if token.type == "inline":
            lines.extend(extract_inline_markdown(token.children or []).splitlines())
        elif token.type in {"code_block", "fence"}:
            lines.extend(token.content.splitlines())
        elif token.type == "html_block":
            lines.extend(html_to_text(token.content).splitlines())
    return "\n".join(lines)


def extract_inline_markdown(tokens: list) -> str:
    parts: list[str] = []
    for token in tokens:
        if token.type in {"text", "code_inline"}:
            parts.append(token.content)
        elif token.type in {"softbreak", "hardbreak"}:
            parts.append("\n")
        elif token.type == "html_inline":
            parts.append(html_to_text(token.content))
        elif token.type == "image":
            parts.append(token.content)
    return "".join(parts)


class PlainTextHtmlParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() in {"br", "p", "div", "li", "tr"}:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() in {"p", "div", "li", "tr"}:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        self.parts.append(data)


def html_to_text(value: str) -> str:
    parser = PlainTextHtmlParser()
    parser.feed(value)
    return "".join(parser.parts)


def normalize_extracted_text(value: str) -> str:
    normalized = value.replace("\r\n", "\n").replace("\r", "\n").replace("\ufeff", "")
    lines = [re.sub(r"[\t ]+$", "", line) for line in normalized.split("\n")]
    return "\n".join(line for line in lines if line.strip()).strip()
