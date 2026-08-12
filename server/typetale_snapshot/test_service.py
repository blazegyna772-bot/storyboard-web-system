from __future__ import annotations

import unittest

from server.typetale_snapshot.service import build_snapshot_diff, normalize_host_snapshot


class TypeTaleSnapshotTests(unittest.TestCase):
    def test_normalizes_wrapped_tool_results(self):
        result = normalize_host_snapshot({"projects": {"projects": [{"name": "Demo"}]}, "panels": {"data": [{"unique_name": "p1"}]}, "entities": {"character": {"entities": [{"name": "团团"}]}}})
        self.assertEqual(result["projects"][0]["name"], "Demo")
        self.assertEqual(result["panels"][0]["unique_name"], "p1")
        self.assertEqual(result["entities"]["character"][0]["name"], "团团")

    def test_only_reports_read_diff_and_never_writes(self):
        result = build_snapshot_diff({"project": {"name": "Demo"}, "selectedEpisodeId": "EP01", "episodes": [{"episodeId": "EP01", "panels": [{"paperwork": "原文"}]}]}, {"projects": [{"name": "Demo"}], "panels": [{"unique_name": "p1", "paperwork": "已改文案"}]})
        self.assertEqual(result["mode"], "preview_only")
        self.assertEqual(result["summary"]["differenceCount"], 1)
        self.assertEqual(result["differences"][0]["code"], "panel_text_changed")


if __name__ == "__main__":
    unittest.main()
