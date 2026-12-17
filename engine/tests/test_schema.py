from __future__ import annotations

import json
from pathlib import Path

from renderkit.spec import KOKORO_VOICES, Project, schema_bundle

ROOT = Path(__file__).resolve().parents[2]
SCHEMA = ROOT / "docs" / "schema" / "project.schema.json"


def test_checked_in_schema_matches_models():
    """The MCP worker validates projects against this file, so it cannot drift."""
    assert json.loads(SCHEMA.read_text(encoding="utf-8")) == schema_bundle()


def test_schema_carries_hard_limits_the_worker_enforces():
    schema = schema_bundle()
    render = schema["project"]["$defs"]["RenderSettings"]["properties"]
    assert (render["crf"]["minimum"], render["crf"]["maximum"]) == (15, 30)
    # v5: sound effects are unlimited (no maxItems); scenes/assets/images
    # carry the generous budgets the worker mirrors from the schema.
    assert "maxItems" not in schema["project"]["properties"]["sfx"]
    assert schema["project"]["properties"]["scenes"]["maxItems"] == 500
    assert schema["project"]["properties"]["assets"]["maxItems"] == 200
    scene_items = schema["project"]["$defs"]["Scene"]["properties"]["images"]
    assert scene_items["maxItems"] == 64
    assert schema["project"]["$defs"]["Voice"]["properties"]["voice"]["pattern"]
    assert schema["project"]["$defs"]["Voice"]["properties"]["speed"]["maximum"] == 1.6


def test_schema_advertises_the_v8_authored_transition():
    tr = schema_bundle()["project"]["$defs"]["Transition"]
    assert "type" not in tr["properties"], "v8 removed transition types entirely"
    for field in ("html", "css", "js"):
        assert tr["properties"][field]["type"] == "string"
    assert tr["properties"]["duration"]["type"] == "number"
    assert "data" in tr["properties"]


def test_every_voice_in_the_pattern_is_accepted():
    pattern = schema_bundle()["project"]["$defs"]["Voice"]["properties"]["voice"]["pattern"]
    import re

    for voice in KOKORO_VOICES:
        assert re.match(pattern, voice), voice
    assert not re.match(pattern, "xx_nope")


def test_project_rejects_unknown_voice():
    import pytest

    with pytest.raises(Exception) as exc:
        Project.model_validate(
            {"id": "p", "title": "t", "voice": {"voice": "xx_nope"}, "scenes": [{"id": "a", "narration": "hi"}]}
        )
    assert "af_heart" in str(exc.value)
