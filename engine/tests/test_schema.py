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
    assert schema["project"]["properties"]["sfx"]["maxItems"] == 40
    assert schema["project"]["$defs"]["Voice"]["properties"]["voice"]["pattern"]
    assert schema["project"]["$defs"]["Voice"]["properties"]["speed"]["maximum"] == 1.6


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
