"""InstaBox preview sandboxes (https://instabox.sh).

After a render, the video is uploaded to a fresh InstaBox machine and served
over a public HTTPS URL so anyone (or an AI agent) can watch the full video
before it is downloaded. Sandboxes are temporary: a scheduled cleanup deletes
them after ``ttl_hours`` so storage never accumulates.

API: base URL https://api.instabox.sh, header ``X-API-Key: ibk_...``.
Create -> poll operation -> wait running -> upload -> serve -> publish port.
"""
from __future__ import annotations

import datetime as dt
import html
import json
import os
import time
import uuid
from pathlib import Path
from typing import Any

import requests

from .config import INSTABOX_KEY_ENV, LOG, env_first

DEFAULT_BASE = "https://api.instabox.sh"
DEFAULT_TEMPLATE = os.environ.get("INSTABOX_TEMPLATE", "agent-browser")
PREVIEW_PORT = 8080


class InstaBoxError(RuntimeError):
    def __init__(self, code: str, message: str, status: int = 0, retryable: bool = False):
        super().__init__(f"InstaBox {code}: {message}")
        self.code = code
        self.message = message
        self.status = status
        self.retryable = retryable


class InstaBoxClient:
    def __init__(self, api_key: str | None = None, base_url: str = DEFAULT_BASE, timeout: int = 120):
        self.api_key = api_key or env_first(INSTABOX_KEY_ENV)
        if not self.api_key:
            raise InstaBoxError("missing_key", "INSTABOX_API_KEY is not set")
        self.base = base_url.rstrip("/")
        self.timeout = timeout
        self.session = requests.Session()
        self.session.headers.update({"X-API-Key": self.api_key, "Accept": "application/json"})

    # -- low-level ---------------------------------------------------------
    def _request(
        self,
        method: str,
        path: str,
        *,
        json_body: dict[str, Any] | None = None,
        data: Any = None,
        headers: dict[str, str] | None = None,
        params: dict[str, Any] | None = None,
        timeout: int | None = None,
        retries: int = 4,
    ) -> requests.Response:
        url = f"{self.base}{path}"
        attempt = 0
        while True:
            attempt += 1
            try:
                r = self.session.request(
                    method,
                    url,
                    json=json_body,
                    data=data,
                    headers=headers,
                    params=params,
                    timeout=(15, timeout or self.timeout),
                )
            except requests.RequestException as e:
                if attempt <= retries:
                    time.sleep(min(8, 2**attempt))
                    continue
                raise InstaBoxError("network", str(e), retryable=True) from e
            if r.status_code < 400:
                return r
            body: dict[str, Any] = {}
            try:
                body = r.json()
            except Exception:  # noqa: BLE001
                pass
            err = body.get("error") or {}
            code = err.get("code") or f"http_{r.status_code}"
            message = err.get("message") or r.text[:300]
            # A full sandbox quota never frees itself: retrying just burns time.
            retryable = code != "quota_exceeded" and (
                bool(err.get("retryable")) or r.status_code in (429, 503, 504)
            )
            if retryable and attempt <= retries:
                wait = float(err.get("retryAfterSeconds") or r.headers.get("Retry-After") or min(20, 2**attempt))
                LOG.warning("InstaBox %s retry in %.1fs (%s)", code, wait, message)
                time.sleep(wait)
                continue
            raise InstaBoxError(code, message, status=r.status_code, retryable=retryable)

    # -- machines ----------------------------------------------------------
    def health(self) -> dict[str, Any]:
        return self._request("GET", "/v1/me").json()

    def reclaim_quota(self, prefix: str = "renderkit-", keep: int = 0) -> list[str]:
        """Delete stale preview sandboxes so a new one fits in the quota.

        InstaBox counts every live sandbox against the plan limit and answers
        429 ``quota_exceeded`` once it is reached, so a retry loop can never
        succeed on its own. Oldest previews are removed first; ``keep`` protects
        the newest N of them.
        """
        machines = [
            m for m in self.list_machines() if (m.get("name") or "").startswith(prefix)
        ]
        machines.sort(key=lambda m: str(m.get("createdAt") or ""))
        if keep > 0:
            machines = machines[:-keep]
        deleted: list[str] = []
        for machine in machines:
            machine_id = machine.get("id")
            if not machine_id:
                continue
            LOG.info("InstaBox quota full: deleting %s (%s)", machine.get("name"), machine_id)
            try:
                self.delete_sandbox(machine_id)
                deleted.append(machine_id)
            except InstaBoxError as e:
                LOG.warning("InstaBox could not delete %s: %s", machine_id, e)
        return deleted

    def _create_operation(self, body: dict[str, Any]) -> dict[str, Any]:
        idem = str(uuid.uuid4())
        return self._request(
            "POST", "/v1/machines", json_body=body, headers={"Idempotency-Key": idem}, timeout=120
        ).json()

    def create_sandbox(
        self,
        name: str | None = None,
        template: str | None = None,
        max_wait: int = 300,
        delete_after_seconds: int | None = None,
    ) -> dict[str, Any]:
        template = template or DEFAULT_TEMPLATE
        body: dict[str, Any] = {"templateId": template}
        if name:
            body["name"] = name
        if delete_after_seconds:
            body["deleteAfterSeconds"] = max(60, min(86400, int(delete_after_seconds)))
        try:
            op = self._create_operation(body)
        except InstaBoxError as e:
            if e.code != "quota_exceeded":
                raise
            deleted = self.reclaim_quota()
            if not deleted:
                raise InstaBoxError(
                    "quota_exceeded",
                    f"{e.message} (no renderkit- sandbox could be reclaimed)",
                    status=e.status,
                ) from e
            # Deletion propagates asynchronously on the platform; retry the
            # create a few times with backoff so the freed slot is usable.
            last: InstaBoxError | None = None
            for attempt in range(3):
                time.sleep(2 + 2 * attempt)
                try:
                    op = self._create_operation(body)
                    break
                except InstaBoxError as e2:
                    if e2.code != "quota_exceeded":
                        raise
                    last = e2
            else:
                raise last or e
        op_id = op.get("id")
        machine_id = op.get("machineId")
        deadline = time.time() + max_wait
        while op_id and op.get("state") not in ("succeeded", "failed"):
            if time.time() > deadline:
                raise InstaBoxError("timeout", f"create operation {op_id} still {op.get('state')}", retryable=True)
            time.sleep(3)
            op = self._request("GET", f"/v1/operations/{op_id}").json()
            machine_id = machine_id or op.get("machineId")
        if op.get("state") == "failed":
            raise InstaBoxError("create_failed", json.dumps(op.get("error") or {})[:400])
        machine_id = machine_id or op.get("machineId")
        if not machine_id:
            raise InstaBoxError("bad_response", f"create returned no machineId: {json.dumps(op)[:300]}")
        return self.wait_running(machine_id, max_wait=max_wait)

    def wait_running(self, machine_id: str, max_wait: int = 300) -> dict[str, Any]:
        deadline = time.time() + max_wait
        last = None
        while time.time() < deadline:
            machine = self._request("GET", f"/v1/machines/{machine_id}").json()
            last = machine
            state = machine.get("state")
            if state == "running":
                return machine
            if state in ("error", "deleted"):
                raise InstaBoxError("machine_error", f"sandbox {machine_id} state={state}")
            time.sleep(3)
        raise InstaBoxError("timeout", f"sandbox {machine_id} not running: {(last or {}).get('state')}", retryable=True)

    def get_machine(self, machine_id: str) -> dict[str, Any]:
        return self._request("GET", f"/v1/machines/{machine_id}").json()

    def list_machines(self, limit: int = 100) -> list[dict[str, Any]]:
        machines: list[dict[str, Any]] = []
        cursor = None
        while True:
            params: dict[str, Any] = {"limit": limit}
            if cursor:
                params["cursor"] = cursor
            data = self._request("GET", "/v1/machines", params=params).json()
            if isinstance(data, list):
                machines.extend(data)
                break
            machines.extend(data.get("machines") or [])
            cursor = data.get("nextCursor")
            if not cursor:
                break
        return machines

    def delete_sandbox(self, machine_id: str) -> None:
        self._request(
            "DELETE",
            f"/v1/machines/{machine_id}",
            headers={"X-Confirm-Delete": machine_id, "Idempotency-Key": str(uuid.uuid4())},
        )

    def exec(
        self,
        machine_id: str,
        cmd: str,
        cwd: str | None = None,
        envs: dict[str, str] | None = None,
        timeout_seconds: int = 120,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {"cmd": cmd, "timeoutSeconds": timeout_seconds}
        if cwd:
            body["cwd"] = cwd
        if envs:
            body["envs"] = envs
        return self._request("POST", f"/v1/machines/{machine_id}/exec", json_body=body, timeout=timeout_seconds + 30).json()

    def upload_file(self, machine_id: str, local_path: Path, remote_path: str, parents: bool = True) -> None:
        path = str(local_path)
        size = os.path.getsize(path)
        LOG.info("InstaBox upload %s (%.1f MB) -> %s", local_path.name, size / 1e6, remote_path)
        params: dict[str, Any] = {"path": remote_path}
        if parents:
            params["parents"] = "true"
        with open(path, "rb") as f:
            self._request(
                "PUT",
                f"/v1/machines/{machine_id}/files",
                data=f,
                headers={"Content-Type": "application/octet-stream"},
                params=params,
                timeout=max(120, int(size / 1e6 * 2)),
            )

    def publish_port(self, machine_id: str, port: int = PREVIEW_PORT, access: str = "public") -> dict[str, Any]:
        return self._request(
            "POST", f"/v1/machines/{machine_id}/ports", json_body={"port": port, "access": access}
        ).json()


SERVE_PY = """import http.server
import os
import socketserver

os.chdir(os.path.dirname(os.path.abspath(__file__)))


class Handler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


socketserver.ThreadingTCPServer.allow_reuse_address = True
with socketserver.ThreadingTCPServer(("0.0.0.0", 8080), Handler) as httpd:
    httpd.serve_forever()
"""

SERVE_JS = """const http = require('http');
const fs = require('fs');
const path = require('path');
const root = __dirname;
http.createServer((req, res) => {
  const u = decodeURIComponent((req.url || '/').split('?')[0]);
  const p = path.join(root, u === '/' ? 'index.html' : u);
  fs.readFile(p, (e, d) => {
    if (e) { res.writeHead(404); res.end('not found'); }
    else { res.end(d); }
  });
}).listen(8080, '0.0.0.0');
"""


def preview_page_html(title: str, video_name: str = "video.mp4", accent: str = "#67e8f9") -> str:
    safe_title = html.escape(title)
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{safe_title} - RenderKit preview</title>
<style>
  html,body{{margin:0;height:100%;background:#05070c;color:#e7ecf5;
    font:15px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif}}
  .wrap{{max-width:1280px;margin:0 auto;padding:28px 20px 60px}}
  .badge{{display:inline-block;padding:4px 10px;border:1px solid #24304a;border-radius:999px;
    color:#9fb0ca;font-size:12px;letter-spacing:.08em;text-transform:uppercase}}
  h1{{font-size:clamp(20px,3vw,34px);margin:14px 0 6px;letter-spacing:-.01em}}
  .meta{{color:#8b9ab3;margin-bottom:18px}}
  video{{display:block;width:100%;max-height:78vh;background:#000;border-radius:14px;
    box-shadow:0 24px 60px rgba(0,0,0,.55)}}
  .note{{margin-top:14px;padding:12px 14px;border-radius:10px;background:#0b1220;
    border:1px solid #1b2740;color:#93a4c0;font-size:13px}}
  a{{color:{accent}}}
</style></head><body><div class="wrap">
  <span class="badge">RenderKit · InstaBox preview</span>
  <h1>{safe_title}</h1>
  <div class="meta">Rendered at 60fps with HTML/CSS/JS, Kokoro voice and Whisper captions.</div>
  <video controls autoplay playsinline preload="metadata" src="{video_name}"></video>
  <div class="note">This is a temporary sandbox preview. The sandbox is deleted automatically,
  so the permanent copy lives in the RenderKit gallery. <a href="{video_name}">Download video</a></div>
</div></body></html>
"""


def create_preview(
    client: InstaBoxClient,
    video_path: Path,
    title: str,
    ttl_hours: float = 6.0,
    name: str | None = None,
    template: str | None = None,
) -> dict[str, Any]:
    """Create a sandbox, upload video + watch page, publish a public URL."""
    if not video_path.exists():
        raise FileNotFoundError(video_path)
    stamp = time.strftime("%Y%m%d-%H%M%S", time.gmtime())
    machine_name = name or f"renderkit-{stamp}"
    machine = client.create_sandbox(
        name=machine_name, template=template, delete_after_seconds=int(ttl_hours * 3600)
    )
    machine_id = machine.get("id")
    LOG.info("InstaBox sandbox %s running", machine_id)
    try:
        client.exec(machine_id, "mkdir -p /data/home/renderkit")
        client.upload_file(machine_id, video_path, "/data/home/renderkit/video.mp4")
        page = Path(video_path).with_name("index.html")
        page.write_text(preview_page_html(title), encoding="utf-8")
        client.upload_file(machine_id, page, "/data/home/renderkit/index.html")
        serve_py = Path(video_path).with_name("serve.py")
        serve_py.write_text(SERVE_PY, encoding="utf-8")
        client.upload_file(machine_id, serve_py, "/data/home/renderkit/serve.py")
        serve_js = Path(video_path).with_name("serve.js")
        serve_js.write_text(SERVE_JS, encoding="utf-8")
        client.upload_file(machine_id, serve_js, "/data/home/renderkit/serve.js")
        # Start a static server, then poll it instead of assuming it is up.
        cmd = (
            "cd /data/home/renderkit && "
            "nohup bash -c 'python3 serve.py || python serve.py || node serve.js' "
            ">server.log 2>&1 & "
            "for i in 1 2 3 4 5 6 7 8 9 10; do "
            "code=$(curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:8080/index.html || true); "
            "[ \"$code\" = \"200\" ] && break; sleep 1; done; "
            "echo \"$code\""
        )
        res = client.exec(machine_id, cmd, timeout_seconds=60)
        code = (res.get("stdout") or "").strip()
        if code not in ("200",):
            LOG.warning("InstaBox server probe returned %r (stderr=%s)", code, (res.get("stderr") or "")[:200])
        port = client.publish_port(machine_id, PREVIEW_PORT, "public")
        url = port.get("url") or ""
        if not url:
            raise InstaBoxError("no_url", "port publish returned no url")
        expires = dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=ttl_hours)
        info = {
            "machine_id": machine_id,
            "machine_name": machine_name,
            "url": url,
            "video_url": url.rstrip("/") + "/video.mp4",
            "expires_at": expires.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "ttl_hours": ttl_hours,
        }
        (video_path.parent / "instabox.json").write_text(json.dumps(info, indent=2), encoding="utf-8")
        return info
    except Exception:
        LOG.exception("InstaBox preview failed; deleting sandbox %s", machine_id)
        try:
            client.delete_sandbox(machine_id)
        except Exception:  # noqa: BLE001
            pass
        raise


def cleanup_sandboxes(
    client: InstaBoxClient,
    prefix: str = "renderkit-",
    max_age_hours: float = 6.0,
    dry_run: bool = False,
) -> list[str]:
    """Delete renderkit preview sandboxes older than max_age_hours."""
    cutoff = dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=max_age_hours)
    deleted: list[str] = []
    for machine in client.list_machines():
        name = machine.get("name") or ""
        if not name.startswith(prefix):
            continue
        created = machine.get("createdAt")
        if created:
            try:
                ts = dt.datetime.fromisoformat(str(created).replace("Z", "+00:00"))
                if ts > cutoff:
                    continue
            except Exception:  # noqa: BLE001
                pass
        LOG.info("%s InstaBox sandbox %s (%s)", "would delete" if dry_run else "deleting", name, machine.get("id"))
        if not dry_run:
            client.delete_sandbox(machine["id"])
            deleted.append(machine["id"])
    return deleted
