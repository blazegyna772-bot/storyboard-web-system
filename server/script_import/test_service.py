from __future__ import annotations

import base64
import unittest
from io import BytesIO

from docx import Document

from server.script_import.service import convert_script_file


def as_data_url(payload: bytes, mime_type: str = "application/octet-stream") -> str:
    encoded = base64.b64encode(payload).decode("ascii")
    return f"data:{mime_type};base64,{encoded}"


class ScriptImportServiceTests(unittest.TestCase):
    def test_txt_supports_utf8_bom_and_removes_blank_lines(self):
        payload = "\ufeff第1集\r\n\r\n1-1 房间 日 内".encode("utf-8")

        result = convert_script_file("剧本.TXT", as_data_url(payload, "text/plain"))

        self.assertEqual(result.sourceFormat, "txt")
        self.assertEqual(result.text, "第1集\n1-1 房间 日 内")

    def test_txt_supports_gb18030(self):
        payload = "第1集\n张三：你好".encode("gb18030")

        result = convert_script_file("剧本.txt", as_data_url(payload, "text/plain"))

        self.assertEqual(result.text, "第1集\n张三：你好")

    def test_markdown_removes_display_markup_and_preserves_lines(self):
        payload = "# 第1集\n\n## 1-1 房间 日 内\n\n- **张三**：你好\n- `△张三点头。`".encode("utf-8")

        result = convert_script_file("剧本.md", as_data_url(payload, "text/markdown"))

        self.assertEqual(result.sourceFormat, "md")
        self.assertEqual(result.text, "第1集\n1-1 房间 日 内\n张三：你好\n△张三点头。")

    def test_docx_preserves_paragraph_breaks_and_extracts_tables(self):
        document = Document()
        document.add_paragraph("第1集")
        scene = document.add_paragraph("1-1 房间 日 内")
        scene.add_run().add_break()
        scene.add_run("张三：你好")
        table = document.add_table(rows=1, cols=2)
        table.cell(0, 0).text = "动作"
        table.cell(0, 1).text = "△张三点头。"
        buffer = BytesIO()
        document.save(buffer)

        result = convert_script_file("剧本.docx", as_data_url(
            buffer.getvalue(),
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        ))

        self.assertEqual(result.sourceFormat, "docx")
        self.assertEqual(result.text, "第1集\n1-1 房间 日 内\n张三：你好\n动作 △张三点头。")

    def test_old_doc_is_rejected_with_conversion_hint(self):
        with self.assertRaisesRegex(ValueError, "另存为 .docx"):
            convert_script_file("剧本.doc", as_data_url(b"legacy"))

    def test_invalid_docx_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "Word 文件无法解析"):
            convert_script_file("剧本.docx", as_data_url(b"not-a-docx"))


if __name__ == "__main__":
    unittest.main()
