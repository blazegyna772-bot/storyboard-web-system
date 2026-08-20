from __future__ import annotations

from typing import Any


VISUAL_STANDARDS: dict[str, dict[str, Any]] = {
    "live_action": {
        "label": "写实影视",
        "adapters": {"character": "写实影视人物设计", "scene": "写实影视场景设计", "prop": "写实影视道具设计", "storyboard": "写实影视故事板"},
    },
    "3d_guoman": {
        "label": "3D 国漫",
        "adapters": {"character": "3D 国漫人物设计", "scene": "3D 国漫场景设计", "prop": "3D 国漫道具设计", "storyboard": "3D 国漫故事板"},
    },
    "2d_animation": {
        "label": "二维动画",
        "adapters": {"character": "二维动画人物设计", "scene": "二维动画场景设计", "prop": "二维动画道具设计", "storyboard": "二维动画故事板"},
    },
}


def visual_standard_config(value: str) -> dict[str, Any]:
    config = VISUAL_STANDARDS.get(str(value or ""))
    if not config:
        return {"id": "", "label": "未设置", "adapters": {}}
    return {"id": value, "label": config["label"], "adapters": dict(config["adapters"])}
