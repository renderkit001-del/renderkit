#!/usr/bin/env python3
"""Bootstrap a RenderKit repository: secrets, Pages, branches, variables.

Reads secrets from the environment and never prints them:
  GH_PAT                fine-grained PAT with repo + actions + pages + contents write
  CLOUDFLARE_API_TOKEN  Cloudflare token for deploying the MCP Worker (no Workers AI since v6)
  CF_ACCOUNT_ID         Cloudflare account id
  INSTABOX_API_KEY      InstaBox key (optional)

Usage:
  python scripts/bootstrap.py --repo owner/repo [--skip-pages] [--skip-pages-ui]
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import sys
from pathlib import Path

import requests

try:
    from nacl.public import PublicKey, SealedBox
except Exception:  # noqa: BLE001
    SealedBox = None  # type: ignore

API = "https://api.github.com"
GALLERY_FILES = ["index.html", "style.css", "app.js", "favicon.svg"]


class GH:
    def __init__(self, token: str, repo: str):
        self.token = token
        self.repo = repo
        self.s = requests.Session()
        self.s.headers.update(
            {
                "Authorization": f"Bearer {token}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
                "User-Agent": "renderkit-bootstrap",
            }
        )

    def req(self, method: str, path: str, *, ok=(200, 201, 202, 204), **kw):
        r = self.s.request(method, f"{API}{path}", timeout=(15, 120), **kw)
        if r.status_code not in ok:
            raise SystemExit(f"GitHub {method} {path} -> {r.status_code}: {r.text[:400]}")
        return r

    def json(self, method: str, path: str, **kw):
        return self.req(method, path, **kw).json()

    def get_sha(self, ref: str) -> str | None:
        r = self.req("GET", f"/repos/{self.repo}/git/ref/heads/{ref}", ok=(200, 404))
        if r.status_code == 404:
            return None
        return r.json()["object"]["sha"]

    def ensure_branch(self, branch: str) -> str:
        sha = self.get_sha(branch)
        if sha:
            return sha
        default = self.json("GET", f"/repos/{self.repo}")["default_branch"]
        head = self.get_sha(default)
        return self.json(
            "POST",
            f"/repos/{self.repo}/git/refs",
            json={"ref": f"refs/heads/{branch}", "sha": head},
        )["object"]["sha"]

    def put_file(self, path: str, content: bytes, branch: str, message: str) -> None:
        existing = self.req("GET", f"/repos/{self.repo}/contents/{path}?ref={branch}", ok=(200, 404))
        body = {
            "message": message,
            "content": base64.b64encode(content).decode(),
            "branch": branch,
        }
        if existing.status_code == 200:
            body["sha"] = existing.json()["sha"]
        self.req("PUT", f"/repos/{self.repo}/contents/{path}", json=body)

    def set_secret(self, name: str, value: str) -> None:
        if not value:
            print(f"  secret {name}: skipped (empty)")
            return
        if SealedBox is None:
            raise SystemExit("pynacl is required: pip install pynacl")
        key = self.json("GET", f"/repos/{self.repo}/actions/secrets/public-key")
        box = SealedBox(PublicKey(base64.b64decode(key["key"])))
        encrypted = base64.b64encode(box.encrypt(value.encode())).decode()
        self.req(
            "PUT",
            f"/repos/{self.repo}/actions/secrets/{name}",
            json={"encrypted_value": encrypted, "key_id": key["key_id"]},
        )
        print(f"  secret {name}: set ({len(value)} chars)")

    def set_var(self, name: str, value: str) -> None:
        existing = self.req("GET", f"/repos/{self.repo}/actions/variables/{name}", ok=(200, 404))
        if existing.status_code == 404:
            self.req("POST", f"/repos/{self.repo}/actions/variables", json={"name": name, "value": value}, ok=(200, 201, 204))
        else:
            self.req("PATCH", f"/repos/{self.repo}/actions/variables/{name}", json={"name": name, "value": value}, ok=(200, 204))

    def enable_pages(self, branch: str) -> dict:
        r = self.req("GET", f"/repos/{self.repo}/pages", ok=(200, 404))
        if r.status_code == 200:
            return r.json()
        return self.json(
            "POST",
            f"/repos/{self.repo}/pages",
            json={"build_type": "legacy", "source": {"branch": branch, "path": "/"}},
        )

    def publish_ui(self, branch: str, gallery_dir: Path) -> None:
        """Create a clean orphan gh-pages branch containing only the gallery."""
        files: dict[str, bytes] = {}
        for name in GALLERY_FILES:
            src = gallery_dir / name
            if src.exists():
                files[name] = src.read_bytes()
        index = {
            "version": 2,
            "page_size": 100,
            "page_count": 0,
            "pages": [],
            "updated_at": "2026-01-01T00:00:00Z",
            "stats": {"count": 0, "total_seconds": 0, "vertical": 0, "horizontal": 0},
        }
        files["media/index.json"] = json.dumps(index, indent=2).encode()
        blobs: dict[str, str] = {}
        for path, content in files.items():
            sha = self.json(
                "POST",
                f"/repos/{self.repo}/git/blobs",
                json={"content": base64.b64encode(content).decode(), "encoding": "base64"},
            )["sha"]
            blobs[path] = sha
        tree = self.json(
            "POST",
            f"/repos/{self.repo}/git/trees",
            json={"tree": [
                {"path": p, "mode": "100644", "type": "blob", "sha": sha}
                for p, sha in blobs.items()
            ]},
        )
        commit = self.json(
            "POST",
            f"/repos/{self.repo}/git/commits",
            json={"message": "gallery: init", "tree": tree["sha"], "parents": []},
        )
        existing = self.req("GET", f"/repos/{self.repo}/git/ref/heads/{branch}", ok=(200, 404))
        if existing.status_code == 200:
            self.req(
                "PATCH",
                f"/repos/{self.repo}/git/refs/heads/{branch}",
                json={"sha": commit["sha"], "force": True},
            )
        else:
            self.req(
                "POST",
                f"/repos/{self.repo}/git/refs",
                json={"ref": f"refs/heads/{branch}", "sha": commit["sha"]},
            )


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", required=True)
    ap.add_argument("--skip-pages", action="store_true")
    ap.add_argument("--skip-pages-ui", action="store_true")
    args = ap.parse_args()

    token = os.environ.get("GH_PAT") or os.environ.get("GITHUB_TOKEN")
    if not token:
        print("GH_PAT is required", file=sys.stderr)
        return 1
    gh = GH(token, args.repo)

    print(f"bootstrapping {args.repo}")
    for name in ("GH_PAT", "CLOUDFLARE_API_TOKEN", "CF_ACCOUNT_ID", "INSTABOX_API_KEY"):
        gh.set_secret(name, os.environ.get(name, ""))

    cf_account = os.environ.get("CF_ACCOUNT_ID", "")
    if cf_account:
        try:
            gh.set_var("CF_ACCOUNT_ID", cf_account)
        except SystemExit as e:
            print(f"  variable CF_ACCOUNT_ID failed: {e}")
    gh.set_var("INSTABOX_TEMPLATE", "agent-browser")
    gh.set_var("INSTABOX_TTL_HOURS", "6")

    print("branches:")
    print("  main:      ", gh.get_sha("main") or gh.get_sha("master") or "missing")
    print("  render-jobs:", gh.ensure_branch("render-jobs"))

    if not args.skip_pages:
        print("pages:")
        if not args.skip_pages_ui:
            gallery = Path(__file__).resolve().parent.parent / "gallery"
            gh.publish_ui("gh-pages", gallery)
        pages = gh.enable_pages("gh-pages")
        url = pages.get("html_url")
        print("  url:", url)
        try:
            gh.req("PATCH", f"/repos/{args.repo}", json={"homepage": url})
        except SystemExit:
            pass
    print("done")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
