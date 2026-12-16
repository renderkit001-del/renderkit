from __future__ import annotations

import json

from renderkit import cli


def test_cli_version_and_help():
    import contextlib
    import io

    import pytest

    buf = io.StringIO()
    with contextlib.redirect_stdout(buf), pytest.raises(SystemExit) as exc:
        cli.main(["--version"])
    assert exc.value.code == 0
    assert "6.0.0" in buf.getvalue()
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf), pytest.raises(SystemExit):
        cli.main(["--help"])
    assert "renderkit" in buf.getvalue().lower()


def test_cli_init_writes_project(tmp_path):
    out = tmp_path / "proj"
    rc = cli.main(["init", str(out), "--id", "my-test", "--title", "My test"])
    assert rc == 0
    data = json.loads((out / "project.json").read_text())
    assert data["id"] == "my-test"
    assert data["scenes"]


def test_cli_validate_example():
    rc = cli.main(["validate", "examples/discipline.json"])
    assert rc == 0


def test_cli_prepare_passes_force_images(monkeypatch, tmp_path):
    captured: dict = {}

    def fake_prepare(project, bundle, **kwargs):
        captured.update(kwargs)
        return {
            "id": "x",
            "duration": 1,
            "frames": 60,
            "chunks": 1,
            "placeholders": 0,
        }

    monkeypatch.setattr("renderkit.render.prepare", fake_prepare)
    rc = cli.main(["prepare", "examples/code-loop.json", "--bundle", str(tmp_path / "b"), "--force-images"])
    assert rc == 0
    assert captured["force_images"] is True


def test_cli_gallery_init(tmp_path):
    pages = tmp_path / "pages"
    rc = cli.main(["gallery-init", "--pages", str(pages), "--gallery-src", "gallery"])
    assert rc == 0
    assert (pages / "index.html").exists()
