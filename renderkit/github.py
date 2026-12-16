"""GitHub API: dispatch renders, poll Actions runs, publish releases."""
from __future__ import annotations

import base64
import datetime as dt
import json
import os
import time
from pathlib import Path
from typing import Any, Callable

import requests

from .config import LOG, env_first, now_iso

API = "https://api.github.com"
DEFAULT_REPO = "renderkit001-del/renderkit"


class GitHubError(RuntimeError):
    def __init__(self, status: int, message: str):
        super().__init__(f"GitHub {status}: {message}")
        self.status = status
        self.message = message


def repo_from_env() -> str:
    return env_first(("GITHUB_REPOSITORY", "REPO"), DEFAULT_REPO) or DEFAULT_REPO


def _token() -> str:
    token = env_first(("GH_PAT", "GITHUB_TOKEN", "GH_TOKEN"))
    if not token:
        raise GitHubError(401, "GH_PAT / GITHUB_TOKEN is not set")
    return token


def _headers(token: str | None = None) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {token or _token()}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "renderkit",
    }


def _request(
    method: str,
    path: str,
    *,
    token: str | None = None,
    json_body: dict[str, Any] | None = None,
    params: dict[str, Any] | None = None,
    ok_statuses: tuple[int, ...] = (200, 201, 202, 204),
) -> requests.Response:
    url = path if path.startswith("http") else f"{API}{path}"
    r = requests.request(method, url, headers=_headers(token), json=json_body, params=params, timeout=(15, 120))
    if r.status_code not in ok_statuses:
        try:
            msg = r.json().get("message")
        except Exception:  # noqa: BLE001
            msg = r.text[:300]
        raise GitHubError(r.status_code, msg or "request failed")
    return r


def get_repo(repo: str, token: str | None = None) -> dict[str, Any]:
    return _request("GET", f"/repos/{repo}", token=token).json()


def get_default_branch(repo: str, token: str | None = None) -> str:
    return get_repo(repo, token).get("default_branch", "main")


def ensure_branch(repo: str, branch: str, token: str | None = None) -> str:
    """Create branch from the default branch head if it does not exist."""
    r = _request("GET", f"/repos/{repo}/git/ref/heads/{branch}", token=token, ok_statuses=(200, 404))
    if r.status_code == 200:
        return r.json()["object"]["sha"]
    default = get_default_branch(repo, token)
    head = _request("GET", f"/repos/{repo}/git/ref/heads/{default}", token=token).json()["object"]["sha"]
    created = _request(
        "POST",
        f"/repos/{repo}/git/refs",
        token=token,
        json_body={"ref": f"refs/heads/{branch}", "sha": head},
    ).json()
    return created["object"]["sha"]


def put_file(
    repo: str,
    path: str,
    content: bytes | str,
    branch: str,
    message: str,
    token: str | None = None,
) -> dict[str, Any]:
    """Create or update a file on a branch."""
    if isinstance(content, str):
        content = content.encode("utf-8")
    b64 = base64.b64encode(content).decode("ascii")
    existing = _request("GET", f"/repos/{repo}/contents/{path}?ref={branch}", token=token, ok_statuses=(200, 404))
    body: dict[str, Any] = {"message": message, "content": b64, "branch": branch}
    if existing.status_code == 200:
        body["sha"] = existing.json()["sha"]
    return _request("PUT", f"/repos/{repo}/contents/{path}", token=token, json_body=body).json()


def delete_file(repo: str, path: str, branch: str, token: str | None = None) -> None:
    existing = _request("GET", f"/repos/{repo}/contents/{path}?ref={branch}", token=token, ok_statuses=(200, 404))
    if existing.status_code != 200:
        return
    _request(
        "DELETE",
        f"/repos/{repo}/contents/{path}",
        token=token,
        json_body={"message": f"chore: remove {path}", "sha": existing.json()["sha"], "branch": branch},
    )


def dispatch_render(
    project: dict[str, Any] | str | Path,
    render_id: str,
    *,
    repo: str | None = None,
    token: str | None = None,
    options: dict[str, Any] | None = None,
    find: bool = True,
) -> dict[str, Any]:
    """Commit the project spec to render-jobs and dispatch the render workflow.

    Specs are committed to a branch instead of inlined in the dispatch payload:
    the repository_dispatch client payload is capped at 65,536 characters, and
    a creative project with several HTML scenes can exceed that.
    """
    repo = repo or repo_from_env()
    token = token or _token()
    if isinstance(project, (str, Path)):
        raw = Path(project).read_text(encoding="utf-8")
        project = json.loads(raw)
    ensure_branch(repo, "render-jobs", token)
    job_path = f"jobs/{render_id}.json"
    put_file(
        repo,
        job_path,
        json.dumps(project, ensure_ascii=False, indent=2),
        "render-jobs",
        f"render: {render_id} - {project.get('title', '')[:60]}",
        token,
    )
    payload = {
        "render_id": render_id,
        "project_path": job_path,
        "project_branch": "render-jobs",
        "options": options or {},
    }
    _request("POST", f"/repos/{repo}/dispatches", token=token, json_body={"event_type": "render.request", "client_payload": payload})
    run = None
    if find:
        since = dt.datetime.now(dt.timezone.utc) - dt.timedelta(seconds=5)
        run = find_run(repo, token=token, since=since, event="repository_dispatch", wait=60)
    return {
        "render_id": render_id,
        "repo": repo,
        "project_path": job_path,
        "run_id": run.get("id") if run else None,
        "run_url": run.get("html_url") if run else None,
    }


def dispatch_graphic(
    project: dict[str, Any] | str | Path,
    graphic_id: str,
    *,
    repo: str | None = None,
    token: str | None = None,
    options: dict[str, Any] | None = None,
    find: bool = True,
) -> dict[str, Any]:
    """Commit a GraphicProject spec and dispatch the graphics workflow."""
    repo = repo or repo_from_env()
    token = token or _token()
    if isinstance(project, (str, Path)):
        project = json.loads(Path(project).read_text(encoding="utf-8"))
    ensure_branch(repo, "render-jobs", token)
    path = f"graphics/{graphic_id}.json"
    put_file(
        repo,
        path,
        json.dumps(project, ensure_ascii=False, indent=2),
        "render-jobs",
        f"graphic: {graphic_id} - {project.get('title', '')[:60]}",
        token,
    )
    _request(
        "POST",
        f"/repos/{repo}/dispatches",
        token=token,
        json_body={
            "event_type": "graphics.request",
            "client_payload": {"graphic_id": graphic_id, "project_path": path, "project_branch": "render-jobs"},
        },
    )
    run = None
    if find:
        since = dt.datetime.now(dt.timezone.utc) - dt.timedelta(seconds=5)
        run = find_run(repo, token=token, since=since, event="repository_dispatch", wait=60)
    return {
        "graphic_id": graphic_id,
        "repo": repo,
        "project_path": path,
        "run_id": run.get("id") if run else None,
        "run_url": run.get("html_url") if run else None,
    }


def list_runs(
    repo: str | None = None,
    *,
    token: str | None = None,
    event: str | None = None,
    per_page: int = 20,
) -> list[dict[str, Any]]:
    repo = repo or repo_from_env()
    params: dict[str, Any] = {"per_page": per_page}
    if event:
        params["event"] = event
    data = _request("GET", f"/repos/{repo}/actions/runs", token=token, params=params).json()
    return data.get("workflow_runs", [])


def _parse_ts(value: str) -> dt.datetime:
    return dt.datetime.fromisoformat(str(value).replace("Z", "+00:00"))


def find_run(
    repo: str | None = None,
    *,
    token: str | None = None,
    since: dt.datetime | None = None,
    event: str | None = None,
    wait: int = 60,
) -> dict[str, Any] | None:
    """Find the most recent workflow run started after `since`."""
    deadline = time.time() + max(0, wait)
    while True:
        runs = list_runs(repo, token=token, event=event, per_page=20)
        for run in runs:
            if since and _parse_ts(run.get("run_started_at") or run["created_at"]) < since:
                continue
            if event and run.get("event") != event:
                continue
            return run
        if time.time() >= deadline:
            return None
        time.sleep(2)


def get_run(run_id: int | str, repo: str | None = None, token: str | None = None) -> dict[str, Any]:
    repo = repo or repo_from_env()
    return _request("GET", f"/repos/{repo}/actions/runs/{run_id}", token=token).json()


def run_jobs(run_id: int | str, repo: str | None = None, token: str | None = None) -> list[dict[str, Any]]:
    repo = repo or repo_from_env()
    return _request("GET", f"/repos/{repo}/actions/runs/{run_id}/jobs?per_page=100", token=token).json().get("jobs", [])


def wait_for_run(
    run_id: int | str,
    repo: str | None = None,
    token: str | None = None,
    timeout: int = 7200,
    poll: int = 15,
    on_update: Callable[[dict[str, Any]], None] | None = None,
) -> dict[str, Any]:
    """Poll a workflow run until completion; returns the final run object."""
    deadline = time.time() + timeout
    while True:
        run = get_run(run_id, repo, token)
        if on_update:
            try:
                jobs = run_jobs(run_id, repo, token)
            except Exception:  # noqa: BLE001
                jobs = []
            on_update({"run": run, "jobs": jobs})
        if run.get("status") == "completed":
            return run
        if time.time() > deadline:
            raise TimeoutError(f"workflow run {run_id} did not complete in {timeout}s")
        time.sleep(poll)


def run_logs_url(run_id: int | str, repo: str | None = None) -> str:
    repo = repo or repo_from_env()
    return f"https://github.com/{repo}/actions/runs/{run_id}"


def get_pages(repo: str | None = None, token: str | None = None) -> dict[str, Any]:
    repo = repo or repo_from_env()
    return _request("GET", f"/repos/{repo}/pages", token=token).json()


def enable_pages(repo: str | None = None, token: str | None = None, branch: str = "gh-pages") -> dict[str, Any]:
    repo = repo or repo_from_env()
    body = {"build_type": "legacy", "source": {"branch": branch, "path": "/"}}
    return _request("POST", f"/repos/{repo}/pages", token=token, json_body=body).json()


def pages_url(repo: str | None = None) -> str:
    repo = repo or repo_from_env()
    owner, name = repo.split("/", 1)
    return f"https://{owner}.github.io/{name}/"


def release_by_tag(tag: str, repo: str | None = None, token: str | None = None) -> dict[str, Any] | None:
    repo = repo or repo_from_env()
    r = _request("GET", f"/repos/{repo}/releases/tags/{tag}", token=token, ok_statuses=(200, 404))
    return r.json() if r.status_code == 200 else None


def create_release(
    tag: str,
    name: str,
    body: str,
    files: list[Path],
    repo: str | None = None,
    token: str | None = None,
    prerelease: bool = False,
) -> dict[str, Any]:
    repo = repo or repo_from_env()
    release = release_by_tag(tag, repo, token)
    if not release:
        payload = {
            "tag_name": tag,
            "name": name,
            "body": body,
            "draft": False,
            "prerelease": prerelease,
            "generate_release_notes": False,
        }
        release = _request("POST", f"/repos/{repo}/releases", token=token, json_body=payload).json()
    upload_url = release["upload_url"].split("{", 1)[0]
    existing = {a["name"]: a for a in _request("GET", f"/repos/{repo}/releases/{release['id']}/assets", token=token).json()}
    for path in files:
        if not path.exists():
            continue
        if path.name in existing:
            _request("DELETE", f"/repos/{repo}/releases/assets/{existing[path.name]['id']}", token=token)
        with open(path, "rb") as f:
            r = requests.post(
                f"{upload_url}?name={path.name}",
                headers={**_headers(token), "Content-Type": "application/octet-stream"},
                data=f,
                timeout=(15, 600),
            )
            if r.status_code not in (200, 201):
                raise GitHubError(r.status_code, r.text[:300])
        LOG.info("release asset uploaded: %s", path.name)
    return release


def release_asset_url(tag: str, filename: str, repo: str | None = None) -> str:
    repo = repo or repo_from_env()
    return f"https://github.com/{repo}/releases/download/{tag}/{filename}"
