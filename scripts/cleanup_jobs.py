#!/usr/bin/env python3
"""Prune old render job specs from the render-jobs branch (default 14 days)."""
from __future__ import annotations

import argparse
import datetime as dt
import os
import sys

import requests

API = "https://api.github.com"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY", "renderkit001-del/renderkit"))
    ap.add_argument("--branch", default="render-jobs")
    ap.add_argument("--max-age-days", type=int, default=14)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    token = os.environ.get("GH_PAT") or os.environ.get("GITHUB_TOKEN")
    if not token:
        print("GH_PAT not set", file=sys.stderr)
        return 0
    s = requests.Session()
    s.headers.update({"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
                       "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "renderkit-cleanup"})
    r = s.get(f"{API}/repos/{args.repo}/contents/jobs?ref={args.branch}", timeout=30)
    if r.status_code != 200:
        print(f"nothing to prune ({r.status_code})")
        return 0
    cutoff = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=args.max_age_days)
    deleted = 0
    for item in r.json():
        if item.get("type") != "file":
            continue
        path = item["path"]
        c = s.get(f"{API}/repos/{args.repo}/commits?path={path}&sha={args.branch}&per_page=1", timeout=30).json()
        if not c:
            continue
        when = dt.datetime.fromisoformat(c[0]["commit"]["committer"]["date"].replace("Z", "+00:00"))
        if when > cutoff:
            continue
        print(f"{'would delete' if args.dry_run else 'delete'} {path} ({when.date()})")
        if args.dry_run:
            continue
        d = s.delete(
            f"{API}/repos/{args.repo}/contents/{path}",
            json={"message": f"chore: prune {path}", "sha": item["sha"], "branch": args.branch},
            timeout=30,
        )
        if d.status_code in (200, 204):
            deleted += 1
    r = s.get(f"{API}/repos/{args.repo}/contents/graphics?ref={args.branch}", timeout=30)
    if r.status_code == 200:
        for item in r.json():
            if item.get("type") != "file":
                continue
            c = s.get(f"{API}/repos/{args.repo}/commits?path={item['path']}&sha={args.branch}&per_page=1", timeout=30).json()
            if not c:
                continue
            when = dt.datetime.fromisoformat(c[0]["commit"]["committer"]["date"].replace("Z", "+00:00"))
            if when <= cutoff:
                print(f"{'would delete' if args.dry_run else 'delete'} {item['path']} ({when.date()})")
                if not args.dry_run:
                    s.delete(f"{API}/repos/{args.repo}/contents/{item['path']}", json={"message": f"chore: prune {item['path']}", "sha": item["sha"], "branch": args.branch}, timeout=30)
                    deleted.append(item["path"])
    print(f"deleted {len(deleted)} spec(s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
