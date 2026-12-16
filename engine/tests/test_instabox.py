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


def test_create_sandbox_reclaims_quota_then_retries():
    client = InstaBoxClient(api_key="ibk_test")
    created = []

    def fake_create(body):
        created.append(body)
        if len(created) == 1:
            raise InstaBoxError("quota_exceeded", "sandbox limit reached (1 of 1)", status=429)
        return {"id": "op_1", "machineId": "m_new", "state": "succeeded"}

    deleted = []
    client._create_operation = fake_create  # type: ignore[method-assign]
    client.list_machines = lambda limit=100: [  # type: ignore[method-assign]
        {"id": "m_old", "name": "renderkit-old", "createdAt": "2026-01-01T00:00:00Z"},
        {"id": "m_other", "name": "someone-else", "createdAt": "2026-01-01T00:00:00Z"},
    ]
    client.delete_sandbox = lambda mid: deleted.append(mid)  # type: ignore[method-assign]
    client.wait_running = lambda machine_id, max_wait=300: {"id": machine_id, "state": "running"}  # type: ignore[method-assign]

    machine = client.create_sandbox(name="renderkit-new")
    assert machine["id"] == "m_new"
    assert deleted == ["m_old"]
    assert len(created) == 2


def test_create_sandbox_raises_when_nothing_can_be_reclaimed():
    client = InstaBoxClient(api_key="ibk_test")

    def fake_create(body):
        raise InstaBoxError("quota_exceeded", "sandbox limit reached (1 of 1)", status=429)

    client._create_operation = fake_create  # type: ignore[method-assign]
    client.list_machines = lambda limit=100: []  # type: ignore[method-assign]
    with pytest.raises(InstaBoxError) as exc:
        client.create_sandbox(name="renderkit-new")
    assert exc.value.code == "quota_exceeded"
    assert "reclaimed" in exc.value.message


def test_quota_errors_are_not_retried():
    client = InstaBoxClient(api_key="ibk_test")
    calls = []

    def fake_request(method, url, **kwargs):
        calls.append(url)
        return FakeResponse(429, {"error": {"code": "quota_exceeded", "message": "sandbox limit reached", "retryable": True}})

    client.session.request = fake_request  # type: ignore[assignment]
    with pytest.raises(InstaBoxError) as exc:
        client._request("POST", "/v1/machines", json_body={})
    assert exc.value.code == "quota_exceeded"
    assert len(calls) == 1
