from __future__ import annotations

import pytest
from pydantic import ValidationError

from renderkit.spec import Captions, Project, Scene, load_project


def base_project(**overrides):
    data = {
        "id": "discipline-101",
        "title": "How to Build Discipline",
        "scenes": [
            {"id": "intro", "narration": "Discipline is a system, not a feeling."},
            {"id": "loop", "narration": "Show up small, every single day."},
        ],
    }
    data.update(overrides)
    return Project.model_validate(data)


def test_valid_minimal_project():
    p = base_project()
    assert p.fps == 60
    assert p.width == 1920 and p.height == 1080
    assert p.orientation == "horizontal"
    assert p.voice.voice == "af_heart"
    assert p.captions.enabled is True
    assert [s.id for s in p.scenes] == ["intro", "loop"]


def test_vertical_orientation():
    p = base_project(width=1080, height=1920)
    assert p.orientation == "vertical"


def test_invalid_project_id():
    with pytest.raises(ValidationError):
        base_project(id="Bad ID")


def test_odd_dimensions_rejected():
    with pytest.raises(ValidationError):
        base_project(width=1921)


def test_silent_scene_requires_duration():
    with pytest.raises(ValidationError):
        base_project(voice={"provider": "none"}, scenes=[{"id": "silent", "narration": "x"}])


def test_silent_scene_with_duration_ok():
    p = base_project(voice={"provider": "none"}, scenes=[{"id": "silent", "duration": 2.0}])
    assert p.scenes[0].duration == 2.0


def test_duplicate_scene_ids_rejected():
    with pytest.raises(ValidationError):
        base_project(scenes=[{"id": "a", "narration": "x"}, {"id": "a", "narration": "y"}])


def test_image_needs_prompt_or_url():
    with pytest.raises(ValidationError):
        base_project(
            scenes=[
                {
                    "id": "s1",
                    "narration": "x",
                    "images": [{"name": "bg"}],
                }
            ]
        )


def test_image_url_ok():
    p = base_project(
        scenes=[
            {
                "id": "s1",
                "narration": "x",
                "images": [{"name": "bg", "url": "https://example.com/a.jpg"}],
            }
        ]
    )
    assert p.scenes[0].images[0].url.endswith(".jpg")


def test_invalid_voice_rejected():
    with pytest.raises(ValidationError):
        base_project(voice={"voice": "Not A Voice"})


def test_caption_template_default_uses_text():
    c = Captions()
    assert "{{text}}" in c.html
    assert ".rk-caption" in c.css


def test_load_project_from_json_string():
    data = base_project().model_dump(mode="json")
    import json

    p = load_project(json.dumps(data))
    assert p.id == "discipline-101"


def test_tags_normalized():
    p = base_project(tags=["Focus", "focus", " 60fps "])
    assert p.tags == ["focus", "60fps"]
