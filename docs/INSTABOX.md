# InstaBox previews

InstaBox (https://instabox.sh) provides cloud Linux machines for agents. RenderKit uses it as a **temporary watch layer**: after a render, the video and a small player page are uploaded to a fresh sandbox and published over HTTPS, so a human or an agent can watch the full video before downloading it. Sandboxes are deleted on a TTL so storage never accumulates for the next agent.

## What the integration does

```
join job
  -> POST /v1/machines            (template agent-browser)
  -> poll /v1/operations/{id}     (create)
  -> GET  /v1/machines/{id}       (wait state=running)
  -> PUT  /v1/machines/{id}/files?path=/data/home/renderkit/video.mp4&parents=true
  -> PUT  .../index.html          (dark player page)
  -> POST /v1/machines/{id}/exec  (start python3 -m http.server 8080)
  -> POST /v1/machines/{id}/ports (public HTTPS URL)
  -> write instabox.json, store URL in the gallery
```

The gallery shows "Watch on InstaBox" while the sandbox is alive, with the expiry time. The permanent copy always lives on the GitHub release and Pages.

## CLI

```bash
renderkit instabox upload --video out/video.mp4 --title "My video" --ttl 6
renderkit instabox list
renderkit instabox cleanup --max-age 6 [--dry-run]
renderkit instabox delete --id m_xxx
```

Environment: `INSTABOX_API_KEY`, optional `INSTABOX_TEMPLATE` (default `agent-browser`).

## Cleanup

`.github/workflows/cleanup.yml` runs daily and deletes sandboxes whose name starts with `renderkit-` and whose `createdAt` is older than 6 hours. It also prunes render specs from `render-jobs`. InstaBox is optional: a missing, revoked or invalid key never fails a render; the join job logs a warning and the release/gallery still publish.

## API details used

- Base URL `https://api.instabox.sh`, header `X-API-Key: ibk_...`.
- Create returns an operation; poll `GET /v1/operations/{id}` until `succeeded`/`failed`, then `GET /v1/machines/{id}` until `state=running`.
- Uploads are raw bytes: `PUT /v1/machines/{id}/files?path=...&parents=true` with `Content-Type: application/octet-stream`.
- Port publish: `POST /v1/machines/{id}/ports` with `{"port":8080,"access":"public"}`; response contains `url`.
- Delete requires `X-Confirm-Delete: <machine id>` and an `Idempotency-Key`.
- Preview creates set `deleteAfterSeconds` to the TTL on **both** paths — the Python engine (Actions join job, CLI, local MCP) and the Cloudflare Worker (`renderkit_instabox_upload`, default 6h) — so a sandbox removes itself even if the cleanup workflow has not run.
- The free plan allows a small number of sandboxes. On `quota_exceeded` both paths reclaim stale `renderkit-` sandboxes and retry with backoff (deletion propagates asynchronously); the Worker never reclaims the newest preview, so a quota failure can never delete the link the gallery just published. The daily cleanup workflow and the TTL keep slots free for the next render.

## Security notes

- The preview URL is public while the sandbox runs. Do not upload private videos to InstaBox.
- The key is stored only as a repository/Worker secret and never written to the repo.
- InstaBox Secrets (the outbound proxy) can be used if you rotate to a scoped key; RenderKit needs `machines:write`, `machines:read`, `machines:delete` and exec scope.
