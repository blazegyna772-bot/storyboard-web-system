from __future__ import annotations

import shutil
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from server.assets.production import compile_episode_asset_snapshot
from server.delivery.service import compile_episode_dialogue, compile_episode_edit_manifest
from server.episode_context.service import compile_episode_context
from server.episode_panels.service import compile_episode_panels, compile_generation_packages, save_episode_panels
from server.panel_media.service import store_panel_media
from server.projects.service import build_project_stats, create_project_record, list_projects, project_dir, read_project, write_project
from server.script_check.models import ScriptFormatEpisodeResult
from server.script_check.service import build_project_result, persist_project_result
from server.storage.json_io import read_json, write_json
from server.story_workflow.models import WorkflowArtifact
from server.story_workflow.service import require_node, write_chapter_summary_output, write_scoped_workflow_output, write_workflow_output


SMOKE_PROJECT_ID = "PRJ-SMOKE-DEMO-001"
SMOKE_PROJECT_NAME = "全流程试跑演示"
EPISODE_ID = "EP01"


def asset(asset_id: str, version_id: str, name: str, version_name: str, aliases: list[str], description: str) -> dict[str, Any]:
    return {
        "id": version_id,
        "asset_id": asset_id,
        "version_id": version_id,
        "name": name,
        "base_name": name,
        "version_name": version_name,
        "aliases": aliases,
        "brief_description": description,
        "status": "confirmed",
    }

SCRIPT = """第一集
1-1  后山树林  日  外
人物：团团、灵儿、狼王
△树林入口，团团背着竹篓寻找能给爷爷治病的千年雪莲。
团团：能给爷爷治病的千年雪莲，在哪呢？
△灵儿站在她身后，表面温柔，眼神却藏着恨意。
灵儿OS：上一世团团凭玉佩成为郡主，这一世我要改变命运。
灵儿：你再往前走，千年雪莲就在树林深处。
△团团继续前行，不小心绊倒，掌心和膝盖擦伤渗血。
团团：团团不哭，还要找雪莲救爷爷。
△她的血滴在地面，一朵雪莲瞬间绽放。团团摘下雪莲时，一头巨大的黑狼从暗处跃出。
狼王：何人擅闯本王领地！
△狼王扑向团团，灵儿在远处看见后转身逃走。
1-2  茅草屋  日  内
人物：灵儿、爷爷、赵万山
△病重的爷爷躺在木床上，灵儿独自回来。
爷爷：怎么只有你回来？团团呢？
灵儿：她被后山的恶狼咬死了。
△爷爷拄着旧木杖要出门寻找团团，灵儿拦住他，抢走他怀里的身份玉佩。
灵儿：玉佩在手，这一世轮到我当郡主了！
△爷爷抓住灵儿。灵儿甩开他的手，爷爷撞到床角倒地。
△赵万山推门进来，看见地上的爷爷和神色紧张的灵儿。
赵万山：老头这是没气了？"""


CHARACTERS = [
    asset("CHAR-TUANTUAN", "CHAR-TUANTUAN-v01", "团团", "村居版", ["团团", "小娃"], "五六岁女童，朴素村居衣着，背旧竹篓，纯真坚韧。"),
    asset("CHAR-LINGER", "CHAR-LINGER-v01", "灵儿", "村居版", ["灵儿"], "外表温柔、内心狠毒的少女，村居朴素服饰。"),
    asset("CHAR-WOLF", "CHAR-WOLF-v01", "狼王", "黑狼原形", ["狼王", "黑狼", "恶狼"], "体型巨大的黑狼，周身黑气，眼神具有灵性。"),
    asset("CHAR-GRANDPA", "CHAR-GRANDPA-v01", "爷爷", "病重版", ["爷爷", "老头"], "病重老人，体弱，使用旧木拐杖。"),
    asset("CHAR-ZHAO", "CHAR-ZHAO-v01", "赵万山", "日常版", ["赵万山"], "势利冷漠的中年男子。"),
]

SCENES = [
    asset("SCENE-FOREST", "SCENE-FOREST-v01", "后山树林", "日景", ["后山树林", "树林深处"], "山村后方密林，林间光线斑驳，地面潮湿。"),
    asset("SCENE-HUT", "SCENE-HUT-v01", "茅草屋", "破旧内景", ["茅草屋", "茅草房"], "贫寒破旧的茅草屋内景，木床与简陋家具。"),
]

PROPS = [
    asset("PROP-BASKET", "PROP-BASKET-v01", "竹篓", "旧竹篓", ["竹篓", "背篓"], "团团采药时背着的旧竹篓。"),
    asset("PROP-LOTUS", "PROP-LOTUS-v01", "千年雪莲", "绽放版", ["千年雪莲", "雪莲"], "受团团血液影响瞬间绽放的白色雪莲。"),
    asset("PROP-JADE", "PROP-JADE-v01", "身份玉佩", "完整玉佩", ["身份玉佩", "玉佩"], "证明团团郡主身份的关键玉佩。"),
    asset("PROP-CANE", "PROP-CANE-v01", "旧木杖", "日常版", ["旧木杖", "拐杖"], "爷爷行动时使用的旧木杖。"),
]

def create_smoke_demo(root: Path, include_test_videos: bool = True) -> dict[str, Any]:
    existing = next((project for project in list_projects(root) if project.projectId == SMOKE_PROJECT_ID), None)
    if existing:
        return {"created": False, "project": read_project(root, SMOKE_PROJECT_ID, include_script=True).model_dump(), "message": "试跑项目已经存在，未覆盖任何数据。"}

    project = create_project_record(SMOKE_PROJECT_NAME, {
        "aspectRatio": "9:16",
        "contentType": "短剧",
        "contentLanguage": "zh-CN",
        "visualStandard": "3d_guoman",
    })
    project.projectId = SMOKE_PROJECT_ID
    project.folderName = SMOKE_PROJECT_NAME
    project.description = "可直接试跑的完整演示：全集结论、资产快照、6 个 panel、提示词、图片/视频历史、Agent 复核入口和交付清单均已准备。"
    project.script = SCRIPT
    write_project(root, project)
    base = project_dir(root, project)
    persist_script_truth(base)
    persist_assets(base)
    compile_episode_asset_snapshot(root, SMOKE_PROJECT_ID, EPISODE_ID)
    persist_workflow(base)
    persist_project_direction(base)
    compile_episode_context(root, SMOKE_PROJECT_ID, EPISODE_ID)
    document = compile_episode_panels(root, SMOKE_PROJECT_ID, EPISODE_ID)
    for panel in document["panels"]:
        panel.update(smoke_panel_prompts(panel))
    save_episode_panels(root, SMOKE_PROJECT_ID, EPISODE_ID, document["panels"])
    add_smoke_image(root, document["panels"][0]["panelId"])
    video_count = add_smoke_videos(root, document["panels"][0]["panelId"]) if include_test_videos else 0
    compile_generation_packages(root, SMOKE_PROJECT_ID, EPISODE_ID)
    compile_episode_dialogue(root, SMOKE_PROJECT_ID, EPISODE_ID)
    compile_episode_edit_manifest(root, SMOKE_PROJECT_ID, EPISODE_ID)
    refresh_manifest(base)
    return {
        "created": True,
        "project": read_project(root, SMOKE_PROJECT_ID, include_script=True).model_dump(),
        "panelCount": len(document["panels"]),
        "testVideoCount": video_count,
        "message": "试跑项目已创建，不依赖 LLM、图片模型或视频 Provider。",
    }


def persist_script_truth(base: Path) -> None:
    episode = ScriptFormatEpisodeResult(
        episodeId=EPISODE_ID,
        title="第一集",
        status="pass",
        changed=False,
        originalScript=SCRIPT,
        formattedScript=SCRIPT,
    )
    persist_project_result(base, build_project_result([episode], source_mode="original", check_performed=False, saved_at=utc_now()))


def persist_assets(base: Path) -> None:
    write_json(base / "true_sources" / "characters.json", CHARACTERS)
    write_json(base / "true_sources" / "scenes.json", SCENES)
    write_json(base / "true_sources" / "props.json", PROPS)
    assignments = []
    rows = {
        "1-1": [("characters", row) for row in CHARACTERS[:3]] + [("scenes", SCENES[0]), ("props", PROPS[0]), ("props", PROPS[1])],
        "1-2": [("characters", row) for row in (CHARACTERS[1], CHARACTERS[3], CHARACTERS[4])] + [("scenes", SCENES[1]), ("props", PROPS[2]), ("props", PROPS[3])],
    }
    for scene_id, scoped_assets in rows.items():
        for kind, row in scoped_assets:
            assignments.append({
                "assignmentId": f"SMOKE-U{len(assignments) + 1:03d}",
                "episodeId": EPISODE_ID,
                "sceneId": scene_id,
                "kind": kind,
                "assetId": row["asset_id"],
                "versionId": row["version_id"],
                "source": "confirmed-smoke-fixture",
                "note": "试跑项目人工确认使用关系",
            })
    write_json(base / "asset_usage.json", {"schemaVersion": "asset-usage/v1", "updatedAt": utc_now(), "assignments": assignments})
    write_json(base / "asset_states.json", {"schemaVersion": "asset-states/v2", "updatedAt": utc_now(), "events": [
        state("SMOKE-S001", "1-1", "characters", "CHAR-TUANTUAN", "CHAR-TUANTUAN-v01", 10, "掌心和膝盖擦伤渗血", "跌倒在树林地面", "掌心和膝盖擦伤渗血"),
        state("SMOKE-S002", "1-1", "characters", "CHAR-TUANTUAN", "CHAR-TUANTUAN-v01", 20, "保持擦伤状态", "手中持有千年雪莲", "团团摘下雪莲"),
        state("SMOKE-S003", "1-2", "characters", "CHAR-GRANDPA", "CHAR-GRANDPA-v01", 20, "死亡", "倒在床角附近", "爷爷撞到床角倒地"),
        state("SMOKE-S004", "1-2", "characters", "CHAR-LINGER", "CHAR-LINGER-v01", 10, "神色紧张", "持有身份玉佩", "抢走他怀里的身份玉佩"),
    ]})


def state(event_id: str, scene_id: str, kind: str, asset_id: str, version_id: str, sequence: int, intrinsic: str, relation: str, quote: str) -> dict[str, Any]:
    return {
        "eventId": event_id,
        "episodeId": EPISODE_ID,
        "sceneId": scene_id,
        "kind": kind,
        "assetId": asset_id,
        "versionId": version_id,
        "intrinsicState": intrinsic,
        "relationState": relation,
        "source": "confirmed-smoke-fixture",
        "note": "试跑连续性状态",
        "sequence": sequence,
        "sourceQuote": quote,
    }


def persist_workflow(base: Path) -> None:
    workflow = base / "artifacts" / "story_workflow"
    story_map = {
        "series_narrative": "团团在被亲近之人背叛后，以纯真与特殊能力改变自身命运。",
        "genre_analysis": "古装奇幻、身份错位、重生复仇。",
        "world_setting_analysis": "架空古代山村，奇幻力量真实存在，但场景与人物质感保持写实。",
        "art_direction_analysis": "3D 国漫写实质感；村居低饱和土色，雪莲使用冷白高亮，危险时压低环境亮度。",
        "director_direction_analysis": "以团团的行动目标贯穿，反派独白压缩为清晰反应镜头，动作方向连续。",
        "style_pack_guidance": "竖屏构图，面部表演优先，空间关系清楚，避免无意义空镜。",
        "chapter_map": [{"chapter_id": "chapter_01", "episode_range": "EP01", "chapter_note": "诱骗、遇险与身份玉佩被夺", "visual_note": "树林冷绿与茅屋暖灰形成对照"}],
    }
    write_workflow_output(workflow, confirmed_artifact("story_map", "全剧生产定位", story_map))
    write_workflow_output(workflow, confirmed_artifact("character_summary", "全集角色生产约束", {"character_constraints": [
        {"target": "团团", "scope": "EP01", "note": "始终使用村居版；受伤发生后保持掌心和膝盖擦伤。"},
        {"target": "灵儿", "scope": "EP01", "note": "外表温柔与内在恶意通过微表情区分，不更换造型。"},
    ]}))
    write_workflow_output(workflow, confirmed_artifact("continuity", "全集视觉连续性", {"visual_continuity": [
        {"target": "空间方向", "scope": "EP01", "note": "团团始终向树林深处前进；狼王从她前方暗处出现。"},
        {"target": "身份玉佩", "scope": "EP01", "note": "从爷爷怀中转移到灵儿手中，后续保持由灵儿持有。"},
    ]}))
    chapter = confirmed_artifact("chapter_summary", "章节生产上下文", {
        "chapter_id": "chapter_01",
        "episode_range": "EP01",
        "production_context": [
            {"target": "导演", "scope": "EP01", "note": "前半保持童真寻找，雪莲出现后迅速转为危险节奏。"},
            {"target": "美术", "scope": "EP01", "note": "树林冷绿、茅屋暖灰；雪莲和玉佩是局部高亮。"},
            {"target": "表演", "scope": "EP01", "note": "团团疼痛后强忍，灵儿恶意只在团团看不到时显露。"},
        ],
    })
    write_chapter_summary_output(workflow, require_node("chapter_summary"), {"chapter_id": "chapter_01", "episode_range": "EP01"}, chapter)
    write_scoped_workflow_output(workflow, confirmed_artifact("episode_summary", "单集概要", {"episode_id": EPISODE_ID, "summary": "团团遭灵儿诱骗进入树林，遇到狼王；同时灵儿回屋抢走玉佩并害死爷爷。"}), EPISODE_ID, None)
    scene_summaries = {
        "SC01": {"episode_id": EPISODE_ID, "scene_id": "SC01", "scene_flow": {"narrative": "寻找雪莲转为狼王袭击", "character_state": "团团由期待到疼痛再到恐惧", "asset_refs": [], "space_state": "由树林入口向深处推进", "visual_tone": "冷绿日景转为低亮危险", "continuity": []}, "review_notes": []},
        "SC02": {"episode_id": EPISODE_ID, "scene_id": "SC02", "scene_flow": {"narrative": "灵儿夺玉佩并害死爷爷", "character_state": "灵儿由伪装到紧张", "asset_refs": [], "space_state": "木床、房门与人物动线稳定", "visual_tone": "暖灰压抑内景", "continuity": []}, "review_notes": []},
    }
    for scene_id, output in scene_summaries.items():
        write_scoped_workflow_output(workflow, confirmed_artifact("scene_summary", "场次概要", output), EPISODE_ID, scene_id)
    for scene_id, blocks in smoke_blocks().items():
        output = {"episode_id": EPISODE_ID, "scene_id": scene_id, "block_max_seconds": 15, "video_blocks": blocks}
        write_scoped_workflow_output(workflow, confirmed_artifact("storyboard_design", "分块规划", output), EPISODE_ID, scene_id)


def persist_project_direction(base: Path) -> None:
    analysis_target = base / "artifacts" / "series" / "screenplay-analysis.json"
    write_json(analysis_target, {
        "schema_version": "series-screenplay-analysis/v2",
        "series_analysis": {
            "full_story_synopsis": "团团遭灵儿诱骗进入后山寻找雪莲，遇险之际，灵儿夺走身份玉佩并害死爷爷。",
            "themes": ["身份争夺", "背叛与成长"],
            "genre_tags": ["古装奇幻", "身份错位"],
            "story_world": "奇幻力量真实存在的架空古代山村。",
            "characters": [
                {"name": "团团", "profile": "为救爷爷主动寻找雪莲的孩子。"},
                {"name": "灵儿", "profile": "试图夺取团团身份与命运的竞争者。"},
            ],
        },
        "episode_summaries": [{"episode_id": "EP01", "title": "雪莲与玉佩", "synopsis": "团团遇险，灵儿夺走玉佩并害死爷爷。"}],
        "story_arcs": [{"arc_id": "ARC01", "title": "诱骗与夺取", "episode_ids": ["EP01"], "synopsis": "灵儿利用团团的救人目标完成诱骗，并趁机夺取身份凭证。"}],
    })
    write_json(analysis_target.with_suffix(".meta.json"), {
        "schemaVersion": "series-artifact-meta/v1",
        "stage": "series-screenplay",
        "confirmedAt": utc_now(),
        "modifiedAt": utc_now(),
    })
    target = base / "artifacts" / "series" / "project-direction.json"
    write_json(target, {
        "schema_version": "series-project-direction/v3",
        "direction_brief": "以人物当下的行动目标组织镜头，保持空间关系清楚；关系变化通过接近、退让和视线反应被看见，危险出现时节奏迅速收紧。",
        "arc_guidance": [
            {"arc_id": "ARC01", "guidance": "团团仍以救爷爷为压倒性目标，疼痛和恐惧只能改变行动代价，不能取代行动方向；灵儿在公开关系中维持温和表面，恶意和占有欲只在信息与关系允许的范围内外露。"},
        ],
    })
    write_json(target.with_suffix(".meta.json"), {
        "schemaVersion": "series-artifact-meta/v1",
        "stage": "series-direction",
        "confirmedAt": utc_now(),
        "modifiedAt": utc_now(),
        "sourceArtifactDigests": {},
    })
    art_target = base / "artifacts" / "series" / "project-art-direction.json"
    write_json(art_target, {
        "schema_version": "series-project-art-direction/v3",
        "art_direction_brief": "以山村粗粝生活质感和奇幻生灵的冷冽异质感形成对照；人物身份通过朴素织物、旧木器与少量高纯度关键道具建立层级，雪莲和玉佩作为贯穿视觉母题。",
    })
    write_json(art_target.with_suffix(".meta.json"), {
        "schemaVersion": "series-artifact-meta/v1",
        "stage": "series-art",
        "confirmedAt": utc_now(),
        "modifiedAt": utc_now(),
        "sourceArtifactDigests": {},
    })


def smoke_blocks() -> dict[str, list[dict[str, Any]]]:
    return {
        "SC01": [
            block("VB001", "△树林入口，团团背着竹篓寻找能给爷爷治病的千年雪莲。\n团团：能给爷爷治病的千年雪莲，在哪呢？", 10, "团团停在树林入口继续张望", "建立树林入口和寻找目标", "团团保持未受伤状态", ["CHAR-TUANTUAN", "SCENE-FOREST", "PROP-BASKET"]),
            block("VB002", "△灵儿站在她身后，表面温柔，眼神却藏着恨意。\n灵儿OS：上一世团团凭玉佩成为郡主，这一世我要改变命运。\n灵儿：你再往前走，千年雪莲就在树林深处。", 15, "团团向树林深处前进，灵儿留在后方", "完成诱骗并建立反派动机", "团团信任；灵儿短暂显露恶意", ["CHAR-TUANTUAN", "CHAR-LINGER", "SCENE-FOREST"]),
            block("VB003", "△团团继续前行，不小心绊倒，掌心和膝盖擦伤渗血。\n团团：团团不哭，还要找雪莲救爷爷。\n△她的血滴在地面，一朵雪莲瞬间绽放。团团摘下雪莲时，一头巨大的黑狼从暗处跃出。", 15, "团团带伤蹲在雪莲旁，狼王从前方出现", "完成受伤、奇迹和危险转折", "团团擦伤并持有雪莲", ["CHAR-TUANTUAN", "CHAR-WOLF", "SCENE-FOREST", "PROP-LOTUS"]),
            block("VB004", "狼王：何人擅闯本王领地！\n△狼王扑向团团，灵儿在远处看见后转身逃走。", 8, "狼王扑向团团，灵儿逃出画面", "形成集尾危险钩子", "团团恐惧，灵儿逃离", ["CHAR-TUANTUAN", "CHAR-LINGER", "CHAR-WOLF", "SCENE-FOREST"]),
        ],
        "SC02": [
            block("VB001", "△病重的爷爷躺在木床上，灵儿独自回来。\n爷爷：怎么只有你回来？团团呢？\n灵儿：她被后山的恶狼咬死了。\n△爷爷拄着旧木杖要出门寻找团团，灵儿拦住他，抢走他怀里的身份玉佩。", 15, "灵儿持有玉佩，爷爷失去支撑", "交代谎言并完成玉佩转移", "爷爷病重；灵儿持有玉佩", ["CHAR-LINGER", "CHAR-GRANDPA", "SCENE-HUT", "PROP-JADE", "PROP-CANE"]),
            block("VB002", "灵儿：玉佩在手，这一世轮到我当郡主了！\n△爷爷抓住灵儿。灵儿甩开他的手，爷爷撞到床角倒地。\n△赵万山推门进来，看见地上的爷爷和神色紧张的灵儿。\n赵万山：老头这是没气了？", 15, "爷爷死亡，灵儿持玉佩面对赵万山", "完成死亡事件并引入目击者", "爷爷死亡；灵儿紧张；赵万山进入", ["CHAR-LINGER", "CHAR-GRANDPA", "CHAR-ZHAO", "SCENE-HUT", "PROP-JADE"]),
        ],
    }


def block(block_id: str, source_text: str, seconds: int, end_state: str, narrative: str, character_state: str, asset_ids: list[str]) -> dict[str, Any]:
    return {
        "block_id": block_id,
        "source_text": source_text,
        "estimated_seconds": seconds,
        "end_state": end_state,
        "flow_overrides": {
            "narrative": narrative,
            "character_state": character_state,
            "asset_refs": [{"asset_id": asset_id} for asset_id in asset_ids],
            "space_state": "沿用当前场次已确认空间关系",
            "visual_tone": "服从本集正式导演与美术上下文",
        },
    }


def smoke_panel_prompts(panel: dict[str, Any]) -> dict[str, str]:
    seconds = int(panel.get("estimatedSeconds") or 8)
    paperwork = str(panel.get("paperwork") or "")
    return {
        "storyboardText": f"0-{max(2, seconds // 3)}秒建立人物与空间；中段推进动作和台词；结尾停在“{panel.get('endState')}”。保持轴线、视线和持物连续。",
        "imagePrompt": f"9:16 竖屏三格故事板，3D国漫写实质感；根据剧本块表现人物、空间与关键动作：{paperwork[:180]}；统一角色身份、服装、伤势和道具状态。",
        "videoPrompt": f"{seconds}秒竖屏连续镜头。开场交代空间，中段完成剧本动作与台词反应，结尾准确承接：{panel.get('endState')}。不得新增人物或改变资产版本。",
    }


def add_smoke_image(root: Path, panel_id: str) -> None:
    svg = """<svg xmlns="http://www.w3.org/2000/svg" width="720" height="1280" viewBox="0 0 720 1280"><rect width="720" height="1280" fill="#17241f"/><rect x="48" y="60" width="624" height="1160" rx="26" fill="#263d33" stroke="#b9d8c6" stroke-width="4"/><circle cx="360" cy="380" r="150" fill="#d5e8dc"/><path d="M250 780 Q360 580 470 780 L520 1100 H200Z" fill="#7ba88d"/><text x="360" y="1040" fill="#ffffff" font-size="44" text-anchor="middle" font-family="sans-serif">试跑故事板占位图</text><text x="360" y="1105" fill="#cfe4d8" font-size="28" text-anchor="middle" font-family="sans-serif">可右键复制 / 导出 / 导入新版本</text></svg>"""
    store_panel_media(root, SMOKE_PROJECT_ID, EPISODE_ID, panel_id, "image", "smoke-storyboard.svg", "image/svg+xml", svg.encode("utf-8"), label="试跑占位图", note="可用你自己的故事板图替换或追加版本")


def add_smoke_videos(root: Path, panel_id: str) -> int:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return 0
    count = 0
    with tempfile.TemporaryDirectory(prefix="storyboard-smoke-video-") as temporary:
        for index, color in enumerate(("#365b4b", "#5b3f36"), start=1):
            target = Path(temporary) / f"smoke-v{index}.mp4"
            command = [ffmpeg, "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", f"color=c={color}:s=360x640:d=2", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-movflags", "+faststart", "-y", str(target)]
            completed = subprocess.run(command, capture_output=True, timeout=30, check=False)
            if completed.returncode or not target.is_file():
                continue
            store_panel_media(root, SMOKE_PROJECT_ID, EPISODE_ID, panel_id, "video", target.name, "video/mp4", target.read_bytes(), label=f"试跑视频第{index}版", note="用于验证同 panel 历史视频多轨交付")
            count += 1
    return count


def confirmed_artifact(node_id: str, title: str, output: dict[str, Any]) -> WorkflowArtifact:
    now = utc_now()
    return WorkflowArtifact(nodeId=node_id, title=title, status="done", updatedAt=now, inputSummary="试跑项目内置已确认产物", output=output, rawText="", reviewStatus="confirmed", confirmedAt=now, reviewNote="试跑演示数据")


def refresh_manifest(base: Path) -> None:
    manifest = read_json(base / "project.json", {})
    manifest["stats"] = build_project_stats(base)
    manifest["updatedAt"] = utc_now()
    write_json(base / "project.json", manifest)


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()
