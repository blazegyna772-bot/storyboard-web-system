from __future__ import annotations

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from server.assets.service import asset_chapter_context_text
from server.storage.json_io import write_json


class ChapterAssetContextTests(unittest.TestCase):
    def test_reads_only_current_chapter_production_context(self):
        with TemporaryDirectory() as temporary_dir:
            base = Path(temporary_dir)
            chapter_dir = base / "artifacts" / "story_workflow" / "chapter_summary"
            write_json(chapter_dir / "chapter_summary_01.json", {
                "chapter_id": "chapter_01",
                "episode_range": "EP01-EP03",
                "production_context": [
                    {"target": "阿青", "scope": "EP01-EP03", "note": "本章角色结论"},
                ],
            })
            write_json(chapter_dir / "chapter_summary_02.json", {
                "chapter_id": "chapter_02",
                "episode_range": "EP04-EP06",
                "production_context": [
                    {"target": "花盆", "scope": "EP04-EP06", "note": "其他章节结论"},
                ],
            })

            result = asset_chapter_context_text(base, "chapter_01")

            self.assertIn("本章角色结论", result)
            self.assertNotIn("其他章节结论", result)


if __name__ == "__main__":
    unittest.main()
