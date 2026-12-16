# RenderKit MCP Worker

**Zero-install:** add the public URL to any MCP client. The agent does not clone the repo, install Python/Playwright/Chromium, or download models. All rendering runs in GitHub Actions.

Public MCP endpoint for RenderKit, deployed on Cloudflare Workers with a Durable Object for MCP sessions.

```
https://renderkit-mcp.renderkit-mcp.workers.dev/mcp
```

Any MCP client can connect with just the URL (optionally a bearer token):

```json
{
  "mcpServers": {
    "renderkit": {
      "url": "https://renderkit-mcp.renderkit-mcp.workers.dev/mcp",
      "headers": { "Authorization": "Bearer <MCP_TOKEN>" }
    }
  }
}
```

## Tools

`renderkit_render_video`, `renderkit_batch_render` (100), `renderkit_render_status`, `renderkit_queue_status`, `renderkit_cancel_render`, `renderkit_list_videos`, `renderkit_get_video`, `renderkit_create_graphic`, `renderkit_list_graphics`, `renderkit_get_graphic`, `renderkit_generate_sfx`, `renderkit_instabox_upload`, `renderkit_instabox_delete`, `renderkit_instabox_cleanup`, `renderkit_lint_project`, `renderkit_project_schema`, `renderkit_example`, `renderkit_voices`, `renderkit_validate_spec`, `renderkit_gallery_stats`, `renderkit_capabilities`, resource `gallery://index`.

The Worker delegates rendering to GitHub Actions (parallel chunks, gallery, release) and optional URL assets (demos are code-only). It does not synthesize voice; `renderkit_generate_voice` exists only in the local Python MCP server.

## Deploy

```bash
npm install
export CLOUDFLARE_API_TOKEN=... CLOUDFLARE_ACCOUNT_ID=...
npx wrangler deploy

printf '%s' "$GH_PAT" | npx wrangler secret put GH_TOKEN
printf '%s' "$CLOUDFLARE_API_TOKEN" | npx wrangler secret put CLOUDFLARE_API_TOKEN
printf '%s' "$INSTABOX_API_KEY" | npx wrangler secret put INSTABOX_API_KEY
printf '%s' "$CLOUDFLARE_ACCOUNT_ID" | npx wrangler secret put CF_ACCOUNT_ID
# optional:
printf '%s' "$MCP_TOKEN" | npx wrangler secret put MCP_TOKEN
```

Requirements:

- `wrangler.toml` declares the Durable Object binding `MCP_OBJECT` (class `RenderKitMCP`) and the `v1` SQLite migration.
- `GH_TOKEN` needs contents write (render-jobs specs) and actions read/write (dispatch, run status).
- The account must have Workers AI enabled and a `workers.dev` subdomain.
- `GITHUB_REPO` is set in `[vars]`; change it if you fork.

The repository workflow `.github/workflows/deploy-mcp.yml` runs this on pushes to `mcp-worker/**` when the secrets are set.

## Notes

- `renderkit_render_video` waits at most 90 seconds (Workers request lifetime); use `renderkit_render_status` for longer renders.
- Specs go to the `render-jobs` branch because repository_dispatch payloads are capped at 64KB.
- Without `MCP_TOKEN` the endpoint is public: anyone with the URL can render. Set the secret to restrict it.
