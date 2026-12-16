"""The parallel chunk plan: sequential by default, capped and opt-in."""
from __future__ import annotations

from renderkit.render import _plan_chunk_workers
from renderkit.spec import RenderSettings


def test_default_is_sequential():
    assert _plan_chunk_workers(5, None) == 1
    assert _plan_chunk_workers(1, None) == 1


def test_explicit_workers_are_capped_by_chunk_count():
    assert _plan_chunk_workers(5, 2) == 2
    assert _plan_chunk_workers(3, 8) == 3
    assert _plan_chunk_workers(2, 2) == 2


def test_zero_chunks_stay_safe():
    assert _plan_chunk_workers(0, 4) == 1


def test_settings_field_defaults_and_bounds():
    s = RenderSettings()
    assert s.chunk_workers is None
    RenderSettings(chunk_workers=8)
    RenderSettings(chunk_workers=1)


def test_project_accepts_chunk_workers():
    from renderkit.spec import Project

    p = Project.model_validate({
        "id": "cw", "title": "CW", "scenes": [{"id": "a", "duration": 0.4}],
        "render": {"chunk_workers": 3},
    })
    assert p.render.chunk_workers == 3
    assert _plan_chunk_workers(10, p.render.chunk_workers) == 3
