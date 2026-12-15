from __future__ import annotations

import datetime as dt
import json

import pytest

from renderkit.instabox import (
    InstaBoxClient,
    InstaBoxError,
    cleanup_sandboxes,
    preview_page_html,
)


class FakeResponse:
    def __init__(self, status=200, data=None, text=""):
        self.status_code = status
        self._data = data or {}
        self.text = text or json.dumps(self._data)
        self.headers = {}

    def json(self):
        return self._data


def test_client_requires_key(monkeypatch):
    monkeypatch.delenv("INSTABOX_API_KEY", raising=False)
    monkeypatch.delenv("INSTABOX_KEY", raising=False)
    with pytest.raises(InstaBoxError):
        InstaBoxClient()


def test_delete_sandbox_sends_confirmation_header():
    client = InstaBoxClient(api_key="ibk_test")
    calls = []

    def fake(method, path, **kwargs):
        calls.append((method, path, kwargs))
        return FakeResponse(204, {})

    client._request = fake  # type: ignore[method-assign]
    client.delete_sandbox("m_abc")
    method, path, kwargs = calls[0]
    assert method == "DELETE"
    assert path == "/v1/machines/m_abc"
    assert kwargs["headers"]["X-Confirm-Delete"] == "m_abc"


def test_create_sandbox_polls_operation(monkeypatch):
    client = InstaBoxClient(api_key="ibk_test")
    sequence = [
        FakeResponse(202, {"id": "op_1", "machineId": "m_1", "state": "running", "type": "create"}),
        FakeResponse(200, {"id": "op_1", "machineId": "m_1", "state": "succeeded", "type": "create"}),
        FakeResponse(200, {"id": "m_1", "state": "running", "name": "renderkit-x"}),
    ]
    calls = []

    def fake(method, path, **kwargs):
        calls.append((method, path, kwargs))
        return sequence.pop(0)

    client._request = fake  # type: ignore[method-assign]
    machine = client.create_sandbox(name="renderkit-x", template="agent-browser")
    assert machine["state"] == "running"
    assert calls[0][0] == "POST" and calls[0][1] == "/v1/machines"
    assert calls[0][2]["json_body"]["templateId"] == "agent-browser"
    assert calls[1][1] == "/v1/operations/op_1"


def test_exec_returns_result():
    client = InstaBoxClient(api_key="ibk_test")
    captured = {}

    def fake(method, path, **kwargs):
        captured.update(kwargs)
        return FakeResponse(200, {"stdout": "hello", "stderr": "", "exitCode": 0, "timedOut": False})

    client._request = fake  # type: ignore[method-assign]
    res = client.exec("m_1", "echo hello", timeout_seconds=10)
    assert res["stdout"] == "hello"
    assert captured["json_body"]["cmd"] == "echo hello"


def test_upload_sets_octet_stream():
    client = InstaBoxClient(api_key="ibk_test")
    captured = {}

    def fake(method, path, **kwargs):
        captured.update(kwargs)
        return FakeResponse(200, {})

    client._request = fake  # type: ignore[method-assign]
    import tempfile
    from pathlib import Path

    with tempfile.NamedTemporaryFile(delete=False) as f:
        f.write(b"abc")
        p = Path(f.name)
    client.upload_file("m_1", p, "/data/video.mp4")
    assert captured["headers"]["Content-Type"] == "application/octet-stream"
    assert captured["params"]["parents"] == "true"
    p.unlink()


def test_cleanup_filters_by_prefix_and_age(monkeypatch):
    old = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=10)).strftime("%Y-%m-%dT%H:%M:%SZ")
    machines = [
        {"id": "m_old", "name": "renderkit-1", "createdAt": old},
        {"id": "m_new", "name": "renderkit-2", "createdAt": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")},
        {"id": "m_other", "name": "other", "createdAt": old},
    ]
    client = InstaBoxClient(api_key="ibk_test")
    deleted = []
    monkeypatch.setattr(client, "list_machines", lambda limit=100: machines)
    monkeypatch.setattr(client, "delete_sandbox", lambda mid: deleted.append(mid))
    cleanup_sandboxes(client, prefix="renderkit-", max_age_hours=6)
    assert deleted == ["m_old"]


def test_preview_page_escapes_title():
    html = preview_page_html("<script>x</script>")
    assert "<script>x</script>" not in html
    assert "&lt;script&gt;" in html
    assert "<video" in html
