from __future__ import annotations

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from server.delivery.service import build_edit_manifest, compile_episode_dialogue, extract_dialogue_lines, save_episode_dialogue, store_dialogue_audio
from server.episode_panels.service import episode_panels_path
from server.storage.json_io import write_json


class DeliveryCompilerTests(unittest.TestCase):
    def test_dialogue_extraction_prefers_explicit_markers_and_quoted_lines(self):
        rows = extract_dialogue_lines("""
【场景】院落日景
【动作】团团抬头。
【台词】团团：娘亲，我回来了。
【旁白】三年后，春日重临。
南宫离：“别怕，我在。”
普通说明：不应进入台词
""")
        self.assertEqual([row["text"] for row in rows], ["娘亲，我回来了。", "三年后，春日重临。", "别怕，我在。"])

    def test_all_video_versions_share_panel_start_and_use_separate_tracks(self):
        panels = {
            "panels": [
                {
                    "panelId": "P01", "sequence": 1, "estimatedSeconds": 8,
                    "media": {"videos": [
                        {"mediaId": "P01-V1", "path": "v1.mp4", "createdAt": "1", "durationUs": 8_000_000},
                    ]},
                },
                {
                    "panelId": "P02", "sequence": 2, "estimatedSeconds": 10,
                    "media": {"videos": [
                        {"mediaId": "P02-V1", "path": "v1.mp4", "createdAt": "1", "durationUs": 10_000_000},
                        {"mediaId": "P02-V2", "path": "v2.mp4", "createdAt": "2", "durationUs": 12_000_000},
                    ]},
                },
            ],
        }
        manifest = build_edit_manifest("PRJ", "EP01", panels)
        p2_segments = [segment for track in manifest["videoTracks"] for segment in track["segments"] if segment["panelId"] == "P02"]
        self.assertEqual({segment["targetStartUs"] for segment in p2_segments}, {8_000_000})
        self.assertEqual(len({placement["trackIndex"] for placement in manifest["panelSlots"][1]["placements"]}), 2)
        self.assertTrue(all(not segment["trimmed"] and not segment["speedChanged"] for segment in p2_segments))
        self.assertEqual(manifest["policy"]["preserveOriginalAudio"], True)

    def test_long_alternative_uses_avoidance_track_instead_of_trimming(self):
        panels = {"panels": [
            {"panelId": "P01", "estimatedSeconds": 5, "media": {"videos": [
                {"mediaId": "A", "createdAt": "1", "durationUs": 5_000_000},
                {"mediaId": "B", "createdAt": "2", "durationUs": 9_000_000},
            ]}},
            {"panelId": "P02", "estimatedSeconds": 5, "media": {"videos": [
                {"mediaId": "C", "createdAt": "3", "durationUs": 5_000_000},
                {"mediaId": "D", "createdAt": "4", "durationUs": 5_000_000},
            ]}},
        ]}
        manifest = build_edit_manifest("PRJ", "EP01", panels)
        d_segment = next(segment for track in manifest["videoTracks"] for segment in track["segments"] if segment["mediaId"] == "D")
        self.assertGreaterEqual(next(slot for slot in manifest["panelSlots"] if slot["panelId"] == "P02")["placements"][1]["trackIndex"], 2)
        self.assertEqual(d_segment["targetDurationUs"], 5_000_000)

    def test_dialogue_confirmation_and_external_audio_survive_recompile(self):
        with TemporaryDirectory() as temporary:
            base = Path(temporary)
            write_json(episode_panels_path(base, "EP01"), {
                "schemaVersion": "episode-panels/v1",
                "episodeId": "EP01",
                "updatedAt": "1",
                "panels": [{"panelId": "P01", "paperwork": "【台词】团团：娘亲，我回来了。", "media": {"images": [], "videos": [], "audio": []}}],
            })
            with patch("server.delivery.service.get_project_base", return_value=base):
                first = compile_episode_dialogue(base, "PRJ", "EP01")
                line = {**first["lines"][0], "confirmed": True, "voiceIdentity": "团团音色"}
                saved = save_episode_dialogue(base, "PRJ", "EP01", [line])
                audio = store_dialogue_audio(base, "PRJ", "EP01", line["lineId"], "line.wav", "audio/wav", b"audio")
                rebuilt = compile_episode_dialogue(base, "PRJ", "EP01")
            self.assertTrue(saved["lines"][0]["confirmed"])
            self.assertEqual(rebuilt["lines"][0]["voiceIdentity"], "团团音色")
            self.assertEqual(rebuilt["lines"][0]["selectedAudioId"], audio["item"]["audioId"])

    def test_edit_manifest_includes_only_confirmed_selected_voice_and_optional_media(self):
        dialogue = {"lines": [{
            "lineId": "L1", "panelId": "P01", "confirmed": True, "speaker": "团团", "voiceIdentity": "团团音色", "text": "回来啦",
            "timing": {"status": "pending", "startUs": None, "durationUs": None},
            "selectedAudioId": "A1", "audioVersions": [{"audioId": "A1", "path": "voice.wav"}],
        }]}
        media = {"items": [{"mediaId": "B1", "kind": "bgm", "path": "bgm.mp3"}, {"mediaId": "S1", "kind": "subtitle", "path": "sub.srt"}]}
        manifest = build_edit_manifest("PRJ", "EP01", {"panels": [{"panelId": "P01", "estimatedSeconds": 5, "media": {"videos": []}}]}, dialogue, media)
        self.assertEqual(manifest["voiceTracks"][0]["audio"]["audioId"], "A1")
        self.assertEqual(manifest["bgmTracks"][0]["mediaId"], "B1")
        self.assertEqual(manifest["externalSubtitles"][0]["mediaId"], "S1")


if __name__ == "__main__":
    unittest.main()
