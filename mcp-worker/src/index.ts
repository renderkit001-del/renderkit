import { McpAgent } from "agents/mcp";
import { McpServer } from "@modelcontextprotocol/sdk/server/mcp.js";
import { z } from "zod";

import { withRenderId } from "./ids";
import { KOKORO_VOICES, lintProject, voicesFromSchema } from "./lint.js";

export interface Env {
  GH_TOKEN: string;
  INSTABOX_API_KEY: string;
  GITHUB_REPO?: string;
  MCP_TOKEN?: string;
}

const API = "https://api.github.com";
const INSTABOX = "https://api.instabox.sh";
type Json = Record<string, unknown>;

function repo(env: Env): string {
  return env.GITHUB_REPO || "renderkit001-del/renderkit";
}

async function gh(env: Env, path: string, init: RequestInit = {}): Promise<Response> {
  const headers = new Headers(init.headers || {});
  headers.set("Authorization", `Bearer ${env.GH_TOKEN}`);
  headers.set("Accept", "application/vnd.github+json");
  headers.set("X-GitHub-Api-Version", "2022-11-28");
  headers.set("User-Agent", "renderkit-mcp");
  return fetch(`${API}${path}`, { ...init, headers });
}

async function ghJson<T = any>(env: Env, path: string, init: RequestInit = {}): Promise<T> {
  const r = await gh(env, path, init);
  if (!r.ok) throw new Error(`GitHub ${r.status}: ${(await r.text()).slice(0, 300)}`);
  if (r.status === 204) return null as T;
  const length = r.headers.get("content-length");
  if (length !== null && Number(length) === 0) return null as T;
  return r.json() as Promise<T>;
}

function b64encode(text: string): string {
  return btoa(unescape(encodeURIComponent(text)));
}

async function ensureBranch(env: Env, branch: string): Promise<void> {
  const r = await gh(env, `/repos/${repo(env)}/git/ref/heads/${branch}`);
  if (r.ok) return;
  const info = await ghJson(env, `/repos/${repo(env)}`);
  const head = await ghJson(env, `/repos/${repo(env)}/git/ref/heads/${info.default_branch}`);
  await ghJson(env, `/repos/${repo(env)}/git/refs`, {
    method: "POST",
    body: JSON.stringify({ ref: `refs/heads/${branch}`, sha: head.object.sha }),
  });
}

async function putFile(env: Env, path: string, content: string, branch: string, message: string): Promise<void> {
  const existing = await gh(env, `/repos/${repo(env)}/contents/${path}?ref=${branch}`);
  const body: Json = { message, content: b64encode(content), branch };
  if (existing.ok) body.sha = (await existing.json() as any).sha;
  await ghJson(env, `/repos/${repo(env)}/contents/${path}`, { method: "PUT", body: JSON.stringify(body) });
}

function parseDate(value: string): number {
  return Date.parse(value.endsWith("Z") ? value : value + "Z");
}

async function findRun(env: Env, sinceMs: number, waitMs = 30000): Promise<any | null> {
  const deadline = Date.now() + waitMs;
  while (Date.now() < deadline) {
    const data = await ghJson(env, `/repos/${repo(env)}/actions/runs?event=repository_dispatch&per_page=20`);
    const run = (data.workflow_runs || []).find((r: any) => parseDate(r.run_started_at || r.created_at) >= sinceMs - 5000);
    if (run) return run;
    await new Promise((r) => setTimeout(r, 2000));
  }
  return null;
}

async function getRun(env: Env, id: number): Promise<any> {
  return ghJson(env, `/repos/${repo(env)}/actions/runs/${id}`);
}

let galleryCache: { ts: number; data: any } = { ts: 0, data: { videos: [] } };
let graphicsCache: { ts: number; data: any } = { ts: 0, data: { graphics: [] } };

async function graphicsIndex(env: Env): Promise<any> {
  if (Date.now() - graphicsCache.ts < 20000) return graphicsCache.data;
  const r = await fetch(`https://raw.githubusercontent.com/${repo(env)}/gh-pages/media/graphics.json`, {
    headers: { "Cache-Control": "no-cache" },
  });
  const data = r.ok ? await r.json() : { graphics: [], error: `HTTP ${r.status}` };
  graphicsCache = { ts: Date.now(), data };
  return data;
}

async function galleryManifest(env: Env): Promise<any> {
  if (Date.now() - galleryCache.ts < 20000) return galleryCache.data;
  const r = await fetch(`https://raw.githubusercontent.com/${repo(env)}/gh-pages/media/index.json`, {
    headers: { "Cache-Control": "no-cache" },
  });
  const data = r.ok ? await r.json() : { videos: [], error: `HTTP ${r.status}` };
  galleryCache = { ts: Date.now(), data };
  return data;
}

async function galleryPage(env: Env, n: number, manifest: any): Promise<any> {
  const pageMeta = (manifest.pages || [])[n - 1];
  if (!pageMeta) return { videos: [] };
  const r = await fetch(`https://raw.githubusercontent.com/${repo(env)}/gh-pages/${pageMeta.file}`, { headers: { "Cache-Control": "no-cache" } });
  return r.ok ? await r.json() : { videos: [] };
}

async function galleryIndex(env: Env): Promise<any> {
  const manifest = await galleryManifest(env);
  if (manifest.version === 2 && manifest.pages) {
    const first = await galleryPage(env, 1, manifest);
    return { ...manifest, videos: first.videos || [], page: 1, note: `page 1 of ${manifest.page_count || 1}` };
  }
  return manifest;
}

let schemaCache: { ts: number; project: any } = { ts: 0, project: null };
let catalogCache: { ts: number; data: any } = { ts: 0, data: null };
let playbookCache: { ts: number; data: any } = { ts: 0, data: null };

/** docs/schema/project.schema.json is generated from the engine's pydantic models. */
async function projectSchema(env: Env): Promise<any | null> {
  if (schemaCache.project && Date.now() - schemaCache.ts < 300000) return schemaCache.project;
  try {
    const r = await fetch(`https://raw.githubusercontent.com/${repo(env)}/main/docs/schema/project.schema.json`, {
      headers: { "Cache-Control": "no-cache" },
    });
    if (!r.ok) return schemaCache.project;
    const data: any = await r.json();
    if (!data?.project) return schemaCache.project;
    schemaCache = { ts: Date.now(), project: data.project };
    return schemaCache.project;
  } catch {
    return schemaCache.project;
  }
}

/** docs/creative-catalog.json is generated from renderkit/creative.py. */
async function creativeCatalog(env: Env): Promise<any | null> {
  if (catalogCache.data && Date.now() - catalogCache.ts < 300000) return catalogCache.data;
  try {
    const r = await fetch(`https://raw.githubusercontent.com/${repo(env)}/main/docs/creative-catalog.json`, {
      headers: { "Cache-Control": "no-cache" },
    });
    if (!r.ok) return catalogCache.data;
    const data = await r.json();
    catalogCache = { ts: Date.now(), data };
    return data;
  } catch {
    return catalogCache.data;
  }
}

/** Any generated docs JSON: visual-cookbook.json, transition-guide.json, ... */
const docCaches: Record<string, { ts: number; data: any }> = {};
async function docJson(env: Env, file: string): Promise<any | null> {
  const c = docCaches[file];
  if (c?.data && Date.now() - c.ts < 300000) return c.data;
  try {
    const r = await fetch(`https://raw.githubusercontent.com/${repo(env)}/main/docs/${file}`, {
      headers: { "User-Agent": "renderkit-mcp" },
    });
    if (!r.ok) return c?.data ?? null;
    const data = await r.json();
    docCaches[file] = { ts: Date.now(), data };
    return data;
  } catch {
    return c?.data ?? null;
  }
}

/** docs/story-playbook.json is generated from renderkit/creative.py. */
async function storyPlaybook(env: Env): Promise<any | null> {
  if (playbookCache.data && Date.now() - playbookCache.ts < 300000) return playbookCache.data;
  try {
    const r = await fetch(`https://raw.githubusercontent.com/${repo(env)}/main/docs/story-playbook.json`, {
      headers: { "Cache-Control": "no-cache" },
    });
    if (!r.ok) return playbookCache.data;
    const data = await r.json();
    playbookCache = { ts: Date.now(), data };
    return data;
  } catch {
    return playbookCache.data;
  }
}

async function findVideo(env: Env, id: string): Promise<any | null> {
  const manifest = await galleryManifest(env);
  if (manifest.version === 2 && manifest.pages) {
    for (let n = 1; n <= (manifest.page_count || 0); n++) {
      const page = await galleryPage(env, n, manifest);
      const hit = (page.videos || []).find((v: any) => v.id === id);
      if (hit) return hit;
    }
    return null;
  }
  return (manifest.videos || []).find((v: any) => v.id === id) || null;
}

function ibHeaders(env: Env): Record<string, string> {
  return { "X-API-Key": env.INSTABOX_API_KEY, Accept: "application/json" };
}

class InstaBoxError extends Error {
  constructor(
    public status: number,
    public body: string,
  ) {
    super(`InstaBox ${status}: ${body.slice(0, 300)}`);
    this.name = "InstaBoxError";
  }

  get quotaExceeded(): boolean {
    return this.body.includes("quota_exceeded");
  }
}

async function ibJson(env: Env, path: string, init: RequestInit = {}): Promise<any> {
  const r = await fetch(`${INSTABOX}${path}`, { ...init, headers: { ...ibHeaders(env), ...(init.headers as any) } });
  if (!r.ok) throw new InstaBoxError(r.status, await r.text());
  return r.json();
}

async function instaboxCreate(env: Env, ttlHours = 6): Promise<any> {
  // Self-delete at the TTL (clamped to InstaBox's accepted window) so a
  // preview never lingers even if the daily cleanup workflow has not run.
  const deleteAfterSeconds = Math.max(60, Math.min(86400, Math.round(ttlHours * 3600)));
  return ibJson(env, "/v1/machines", {
    method: "POST",
    headers: { "Content-Type": "application/json", "Idempotency-Key": crypto.randomUUID() },
    body: JSON.stringify({
      templateId: "agent-browser",
      name: `renderkit-${Date.now().toString(36)}`,
      deleteAfterSeconds,
    }),
  });
}

/** Preview sandboxes owned by this worker, oldest first. */
async function instaboxPreviews(env: Env): Promise<any[]> {
  const data = await ibJson(env, "/v1/machines?limit=100");
  return (Array.isArray(data) ? data : data.machines || [])
    .filter((m: any) => String(m.name || "").startsWith("renderkit-"))
    .sort((a: any, b: any) => String(a.createdAt || "").localeCompare(String(b.createdAt || "")));
}

async function instaboxDelete(env: Env, machineId: string): Promise<boolean> {
  const r = await fetch(`${INSTABOX}/v1/machines/${machineId}`, {
    method: "DELETE",
    headers: { ...ibHeaders(env), "X-Confirm-Delete": machineId, "Idempotency-Key": crypto.randomUUID() },
  });
  return r.ok || r.status === 404;
}

async function instaboxUpload(env: Env, videoUrl: string, title: string, ttlHours = 6): Promise<any> {
  if (!env.INSTABOX_API_KEY) return { ok: false, error: "INSTABOX_API_KEY not configured" };
  const videoRes = await fetch(videoUrl);
  if (!videoRes.ok) return { ok: false, error: `video download HTTP ${videoRes.status}` };
  const bytes = await videoRes.arrayBuffer();
  if (bytes.byteLength > 80 * 1024 * 1024) return { ok: false, error: "video larger than 80MB" };
  let op: any;
  try {
    op = await instaboxCreate(env, ttlHours);
  } catch (e) {
    if (!(e instanceof InstaBoxError) || !e.quotaExceeded) return { ok: false, error: String(e) };
    // Quota full. Reclaim stale previews, but never the newest one: on the
    // one-sandbox free plan the newest preview is usually the one the render
    // pipeline just created for this video's gallery entry, and deleting it
    // would orphan the link the gallery is about to show.
    const previews = await instaboxPreviews(env);
    const reclaimable = previews.slice(0, Math.max(0, previews.length - 1));
    if (!reclaimable.length) {
      return {
        ok: false,
        error:
          `${String(e)} (the plan's only sandbox is the newest preview; ` +
          "delete it explicitly with renderkit_instabox_delete if you want to replace it)",
      };
    }
    let lastError: unknown = e;
    for (const preview of reclaimable) {
      if (!(await instaboxDelete(env, preview.id))) continue;
      // Deletion propagates asynchronously: retry the create with backoff so a
      // just-freed slot is actually usable instead of failing the preview.
      for (let attempt = 0; attempt < 3 && !op; attempt++) {
        await new Promise((r) => setTimeout(r, 2500 * (attempt + 1)));
        try {
          op = await instaboxCreate(env, ttlHours);
        } catch (retryError) {
          lastError = retryError;
          if (!(retryError instanceof InstaBoxError) || !retryError.quotaExceeded) break;
        }
      }
      if (op) break;
    }
    if (!op) return { ok: false, error: String(lastError) };
  }
  let machineId = op.machineId;
  for (let i = 0; i < 60 && op.state !== "succeeded" && op.state !== "failed"; i++) {
    await new Promise((r) => setTimeout(r, 3000));
    const next = await ibJson(env, `/v1/operations/${op.id}`);
    machineId = machineId || next.machineId;
    op.state = next.state;
  }
  if (!machineId) return { ok: false, error: "InstaBox create did not return a machine" };
  let running = false;
  for (let i = 0; i < 60; i++) {
    const m = await ibJson(env, `/v1/machines/${machineId}`);
    if (m.state === "running") {
      running = true;
      break;
    }
    if (m.state === "error" || m.state === "deleted") break;
    await new Promise((r) => setTimeout(r, 3000));
  }
  if (!running) {
    await instaboxDelete(env, machineId).catch(() => {});
    return { ok: false, error: `sandbox ${machineId} never reached state=running` };
  }
  await fetch(`${INSTABOX}/v1/machines/${machineId}/exec`, {
    method: "POST",
    headers: { ...ibHeaders(env), "Content-Type": "application/json" },
    body: JSON.stringify({ cmd: "mkdir -p /data/home/renderkit" }),
  });
  const up = await fetch(`${INSTABOX}/v1/machines/${machineId}/files?path=/data/home/renderkit/video.mp4&parents=true`, {
    method: "PUT",
    headers: { ...ibHeaders(env), "Content-Type": "application/octet-stream" },
    body: bytes,
  });
  if (!up.ok) {
    await instaboxDelete(env, machineId).catch(() => {});
    return { ok: false, error: `upload HTTP ${up.status}` };
  }
  const page = `<!doctype html><html><head><meta charset="utf-8"><title>${title}</title>
<style>body{margin:0;background:#05070c;color:#e8eef8;font:15px system-ui;display:grid;place-items:center;height:100vh}
main{max-width:1280px;width:100%;padding:24px}video{width:100%;border-radius:14px;background:#000}
h1{font-size:24px}</style></head><body><main><h1>${title}</h1>
<video controls autoplay src="video.mp4"></video></main></body></html>`;
  await fetch(`${INSTABOX}/v1/machines/${machineId}/files?path=/data/home/renderkit/index.html&parents=true`, {
    method: "PUT",
    headers: { ...ibHeaders(env), "Content-Type": "text/html" },
    body: page,
  });
  await fetch(`${INSTABOX}/v1/machines/${machineId}/exec`, {
    method: "POST",
    headers: { ...ibHeaders(env), "Content-Type": "application/json" },
    body: JSON.stringify({ cmd: "cd /data/home/renderkit && nohup python3 -m http.server 8080 --bind 0.0.0.0 >server.log 2>&1 &" }),
  }).catch(() => {});
  const port = await ibJson(env, `/v1/machines/${machineId}/ports`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ port: 8080, access: "public" }),
  });
  return { ok: true, machine_id: machineId, url: port.url, video_url: `${String(port.url).replace(/\/+$/, "")}/video.mp4` };
}

async function instaboxCleanup(env: Env, maxAgeHours: number, dryRun: boolean): Promise<string[]> {
  if (!env.INSTABOX_API_KEY) throw new Error("INSTABOX_API_KEY not configured");
  const data = await ibJson(env, "/v1/machines?limit=100");
  const machines = Array.isArray(data) ? data : data.machines || [];
  const cutoff = Date.now() - maxAgeHours * 3600 * 1000;
  const deleted: string[] = [];
  for (const m of machines) {
    if (!(m.name || "").startsWith("renderkit-")) continue;
    if (parseDate(m.createdAt) > cutoff) continue;
    if (!dryRun) {
      await fetch(`${INSTABOX}/v1/machines/${m.id}`, {
        method: "DELETE",
        headers: { ...ibHeaders(env), "X-Confirm-Delete": m.id, "Idempotency-Key": crypto.randomUUID() },
      });
    }
    deleted.push(m.id);
  }
  return deleted;
}

function text(value: unknown): { content: { type: "text"; text: string }[] } {
  return { content: [{ type: "text" as const, text: typeof value === "string" ? value : JSON.stringify(value) }] };
}

export class RenderKitMCP extends McpAgent<Env> {
  server = new McpServer(
    { name: "renderkit", version: "6.0.0" },
    {
      instructions:
        "Zero-install RenderKit v8 MCP. The agent only sends JSON to this URL; no repo clone, Python, Playwright, Chromium or model download happens on the agent machine. Build a Project with scenes (HTML/CSS/JS, narration, captions, unlimited AI sfx events, AI background music, a 28-emotion mood layer and transitions authored as YOUR OWN code - html/css/js per scene, no prebuilt types). v8 creative layers to use in every video: DRAW the subject (rk.vec SVG kit + rk.human posable figure - renderkit_visual_cookbook ships complete recipes for figures, rooms, gyms, streets; text-only scenes are a bug), sentence sync (rk.sentence + rk.beatSwap - one visual per sentence), emotion (rk.emotion + --rk-emo-hue/--rk-emo-energy/--rk-emo-valence follow the script's feelings), authored transitions (renderkit_transition_guide), AI BGM (music source 'ai'), beat sync (rk.beat, --rk-cue/--rk-beat/--rk-word), audio reactivity (rk.audio.level/bands, --rk-a-*), RKFX (rk.easing/track/spring/noise/mat4/v3/rig2d/rig3d - injected, no framework download). No templates, presets, prebuilt transitions or AI image generation: every visual is the agent's own code. Call renderkit_creative_catalog and renderkit_storytelling_guide before designing, then renderkit_lint_project -> renderkit_render_video -> poll renderkit_queue_status/render_status -> renderkit_get_video. Graphics use renderkit_create_graphic.",

    },
  );

  private getEnv(): Env {
    return (this as unknown as { env: Env }).env;
  }

  async init() {
    this.server.tool(
      "renderkit_render_video",
      "Render a full 60fps video from a project spec (scenes authored in HTML/CSS/JS). No local installation: the spec is committed and a parallel GitHub Actions render publishes to the gallery and a release. Set wait=true to poll up to 90s; use renderkit_render_status for longer renders.",
      { project: z.object({}).passthrough(), render_id: z.string().optional(), wait: z.boolean().optional() },
      async ({ project, render_id, wait }) => {
        try {
          if (!project || !Array.isArray((project as any).scenes) || !(project as any).scenes.length) {
            return text({ ok: false, error: "project.scenes must be a non-empty array" });
          }
          const spec = withRenderId(project, render_id);
          const lint = lintProject(await projectSchema(this.getEnv()), spec);
          if (lint.errors.length) {
            return text({
              ok: false,
              error: "project failed validation; nothing was dispatched",
              errors: lint.errors,
              suggestions: lint.suggestions,
            });
          }
          const id = (render_id || String((project as any).id || "render")).toLowerCase();
          await ensureBranch(this.getEnv(), "render-jobs");
          await putFile(this.getEnv(), `jobs/${id}.json`, JSON.stringify(spec, null, 2), "render-jobs", `render: ${id}`);
          const since = Date.now();
          await ghJson(this.getEnv(), `/repos/${repo(this.getEnv())}/dispatches`, {
            method: "POST",
            body: JSON.stringify({ event_type: "render.request", client_payload: { render_id: id, project_path: `jobs/${id}.json`, project_branch: "render-jobs" } }),
          });
          const run = await findRun(this.getEnv(), since);
          const out: Json = { ok: true, render_id: id, run_id: run?.id ?? null, run_url: run?.html_url ?? null };
          if (wait && run) {
            const deadline = Date.now() + 90000;
            while (Date.now() < deadline) {
              const current = await getRun(this.getEnv(), run.id);
              if (current.status === "completed") {
                out.status = current.status;
                out.conclusion = current.conclusion;
                break;
              }
              await new Promise((r) => setTimeout(r, 5000));
            }
            out.status = out.status || (await getRun(this.getEnv(), run.id)).status;
          }
          return text(out);
        } catch (e) {
          return text({ ok: false, error: String(e) });
        }
      },
    );

    this.server.tool(
      "renderkit_render_status",
      "Get a GitHub Actions render run status and its jobs.",
      { run_id: z.number() },
      async ({ run_id }) => {
        const run = await getRun(this.getEnv(), run_id);
        const jobs = await ghJson(this.getEnv(), `/repos/${repo(this.getEnv())}/actions/runs/${run_id}/jobs?per_page=100`);
        return text({
          id: run.id,
          status: run.status,
          conclusion: run.conclusion,
          url: run.html_url,
          jobs: (jobs.jobs || []).map((j: any) => ({ name: j.name, status: j.status, conclusion: j.conclusion })),
        });
      },
    );

    this.server.tool(
      "renderkit_batch_render",
      "Dispatch many video projects at once (up to 100). Each gets a unique render id and concurrency group, so a new commit never cancels a running render. No local installation.",
      { projects: z.array(z.object({}).passthrough()).min(1).max(100) },
      async ({ projects }) => {
        try {
          await ensureBranch(this.getEnv(), "render-jobs");
          const items: Json[] = [];
          const errors: Json[] = [];
          const seen = new Set<string>();
          for (let i = 0; i < projects.length; i++) {
            const project = projects[i] as any;
            if (!project || (!Array.isArray(project.scenes) && !Array.isArray(project.slides))) {
              errors.push({ index: i, error: "project.scenes must be a non-empty array" });
              continue;
            }
            let id = String(project.id || `batch-${i}`).toLowerCase();
            if (seen.has(id)) id = `${id}-${i}`;
            seen.add(id);
            const spec = withRenderId(project, id);
            if (Array.isArray(project.scenes)) {
              const lint = lintProject(await projectSchema(this.getEnv()), spec);
              if (lint.errors.length) {
                errors.push({ index: i, id: project.id ?? null, errors: lint.errors });
                continue;
              }
            }
            await putFile(this.getEnv(), `jobs/${id}.json`, JSON.stringify(spec, null, 2), "render-jobs", `render: ${id}`);
            await ghJson(this.getEnv(), `/repos/${repo(this.getEnv())}/dispatches`, {
              method: "POST",
              body: JSON.stringify({ event_type: "render.request", client_payload: { render_id: id, project_path: `jobs/${id}.json`, project_branch: "render-jobs" } }),
            });
            items.push({ render_id: id, project_path: `jobs/${id}.json` });
          }
          return text({ ok: errors.length === 0, dispatched: items.length, items, errors });
        } catch (e) {
          return text({ ok: false, error: String(e) });
        }
      },
    );

    this.server.tool(
      "renderkit_queue_status",
      "Recent render runs and status. Pages rebuilds and other workflows are hidden unless all=true.",
      { limit: z.number().int().min(1).max(50).default(20), all: z.boolean().default(false) },
      async ({ limit, all }) => {
        const data = await ghJson(this.getEnv(), `/repos/${repo(this.getEnv())}/actions/runs?per_page=${all ? limit : Math.min(100, limit * 5)}`);
        const runs = (data.workflow_runs || []).filter((r: any) => all || String(r.path || "").endsWith("/render.yml"));
        return text(runs.slice(0, limit).map((r: any) => ({ id: r.id, name: r.name, status: r.status, conclusion: r.conclusion, created_at: r.created_at, url: r.html_url })));
      },
    );

    this.server.tool("renderkit_cancel_render", "Cancel a queued or running render by run id. Needs a GH_TOKEN with the Actions: write permission.", { run_id: z.number() }, async ({ run_id }) => {
      const r = await gh(this.getEnv(), `/repos/${repo(this.getEnv())}/actions/runs/${run_id}/cancel`, { method: "POST" });
      if (r.status === 202 || r.status === 200) return text({ ok: true, status: r.status, cancelled: true });
      if (r.status === 409) {
        return text({ ok: false, status: 409, cancelled: false, error: "run already finished, nothing to cancel" });
      }
      const body = await r.text();
      return text({
        ok: false,
        status: r.status,
        cancelled: false,
        error: `GitHub ${r.status}: ${body.slice(0, 200)}`,
        hint:
          r.status === 403
            ? "the worker's GH_TOKEN cannot write Actions runs; add the Actions: write permission to it"
            : undefined,
      });
    });

    this.server.tool("renderkit_lint_project", "Validate a project against the published JSON Schema plus the cross-field rules the schema cannot express. Run it before rendering: the engine rejects exactly the same input.", { project: z.object({}).passthrough() }, async ({ project }) => {
      const schema = await projectSchema(this.getEnv());
      const result = lintProject(schema, project);
      return text({
        ok: result.errors.length === 0,
        errors: result.errors,
        suggestions: result.suggestions,
        validated_against_schema: result.validated,
      });
    });

    this.server.tool("renderkit_project_schema", "JSON Schema for Project and GraphicProject specs.", {}, async () => {
      const r = await fetch(`https://raw.githubusercontent.com/${repo(this.getEnv())}/main/docs/schema/project.schema.json`);
      return text(r.ok ? await r.text() : { ok: false, error: `HTTP ${r.status}` });
    });

    this.server.tool("renderkit_example", "Return a complete example project or graphic.", { name: z.string().default("discipline") }, async ({ name }) => {
      const r = await fetch(`https://raw.githubusercontent.com/${repo(this.getEnv())}/main/examples/${name}.json`);
      if (r.ok) return text(await r.text());
      const g = await fetch(`https://raw.githubusercontent.com/${repo(this.getEnv())}/main/examples/graphics/${name}.json`);
      return text(g.ok ? await g.text() : { ok: false, error: `example '${name}' not found` });
    });

    this.server.tool("renderkit_list_videos", "List every video in the public RenderKit gallery.", {}, async () => text(await galleryIndex(this.getEnv())));

    this.server.tool(
      "renderkit_get_video",
      "Get one gallery video by id. Falls back to the render release when the gallery entry is missing.",
      { video_id: z.string() },
      async ({ video_id }) => {
        const entry = await findVideo(this.getEnv(), video_id);
        if (entry) return text(entry);
        const tag = video_id.startsWith("render-") ? video_id : `render-${video_id}`;
        const base = `https://github.com/${repo(this.getEnv())}/releases/download/${tag}`;
        const probe = await fetch(`${base}/video.mp4`, { method: "HEAD" });
        if (probe.ok) {
          return text({
            ok: true,
            id: video_id,
            gallery_entry: false,
            note: "render finished but has no gallery entry; serving the release asset",
            video_url: `${base}/video.mp4`,
            poster: `${base}/poster.jpg`,
            download_url: `${base}/video.mp4`,
            release_tag: tag,
          });
        }
        return text({ ok: false, error: `video '${video_id}' not found`, release_tag: tag });
      },
    );

    this.server.tool(
      "renderkit_create_graphic",
      "Render a social graphic pack (Instagram carousel/single, YouTube thumbnail/banner, transparent logo) from a GraphicProject spec. No local installation; the graphics workflow runs in GitHub Actions. wait=true polls up to 90s.",
      { project: z.object({}).passthrough(), graphic_id: z.string().optional(), wait: z.boolean().optional() },
      async ({ project, graphic_id, wait }) => {
        try {
          if (!project || !Array.isArray((project as any).slides) || !(project as any).slides.length) {
            return text({ ok: false, error: "project.slides must be a non-empty array" });
          }
          const id = (graphic_id || String((project as any).id || "graphic")).toLowerCase();
          await ensureBranch(this.getEnv(), "render-jobs");
          await putFile(this.getEnv(), `graphics/${id}.json`, JSON.stringify(project, null, 2), "render-jobs", `graphic: ${id}`);
          const since = Date.now();
          await ghJson(this.getEnv(), `/repos/${repo(this.getEnv())}/dispatches`, {
            method: "POST",
            body: JSON.stringify({ event_type: "graphics.request", client_payload: { graphic_id: id, project_path: `graphics/${id}.json`, project_branch: "render-jobs" } }),
          });
          const run = await findRun(this.getEnv(), since);
          const out: Json = { ok: true, graphic_id: id, run_id: run?.id ?? null, run_url: run?.html_url ?? null };
          if (wait && run) {
            const deadline = Date.now() + 90000;
            while (Date.now() < deadline) {
              const current = await getRun(this.getEnv(), run.id);
              if (current.status === "completed") { out.status = current.status; out.conclusion = current.conclusion; break; }
              await new Promise((r) => setTimeout(r, 5000));
            }
          }
          return text(out);
        } catch (e) {
          return text({ ok: false, error: String(e) });
        }
      },
    );

    this.server.tool("renderkit_list_graphics", "List every graphic pack in the public gallery.", {}, async () => text(await graphicsIndex(this.getEnv())));

    this.server.tool(
      "renderkit_get_graphic",
      "Get one graphic pack by id.",
      { graphic_id: z.string() },
      async ({ graphic_id }) => {
        const entry = ((await graphicsIndex(this.getEnv())).graphics || []).find((g: any) => g.id === graphic_id);
        return text(entry || { ok: false, error: `graphic '${graphic_id}' not found` });
      },
    );

    this.server.tool(
      "renderkit_generate_sfx",
      "Generate a sound effect with Stable Audio 3 Small SFX (downloaded automatically, no API key) and publish it as a release asset. No local installation; the SFX workflow runs in GitHub Actions.",
      { prompt: z.string().trim().min(3, "prompt must describe the sound (at least 3 characters)").max(400), duration: z.number().min(0.25).max(11).default(2), sfx_id: z.string().optional(), provider: z.enum(["stable-audio"]).default("stable-audio") },
      async ({ prompt, duration, sfx_id, provider }) => {
        try {
          if (!prompt.trim()) {
            return text({ ok: false, error: "prompt is empty: describe the sound, e.g. 'heavy metal door slam, close, short tail'" });
          }
          const id = (sfx_id || `sfx-${Date.now().toString(36)}`).toLowerCase().replace(/[^a-z0-9-]/g, "-");
          await ghJson(this.getEnv(), `/repos/${repo(this.getEnv())}/dispatches`, {
            method: "POST",
            body: JSON.stringify({ event_type: "sfx.request", client_payload: { sfx_id: id, prompt, duration, provider } }),
          });
          const run = await findRun(this.getEnv(), Date.now());
          const out: Json = { ok: true, sfx_id: id, run_id: run?.id ?? null, run_url: run?.html_url ?? null };
          if (run) {
            const deadline = Date.now() + 90000;
            while (Date.now() < deadline) {
              const current = await getRun(this.getEnv(), run.id);
              if (current.status === "completed") {
                out.conclusion = current.conclusion;
                out.asset_url = `https://github.com/${repo(this.getEnv())}/releases/download/sfx-${id}/${id}.wav`;
                break;
              }
              await new Promise((r) => setTimeout(r, 5000));
            }
          }
          return text(out);
        } catch (e) {
          return text({ ok: false, error: String(e) });
        }
      },
    );

    this.server.tool(
      "renderkit_instabox_delete",
      "Delete an InstaBox preview sandbox by machine id.",
      { machine_id: z.string() },
      async ({ machine_id }) => {
        try {
          const r = await fetch(`${INSTABOX}/v1/machines/${machine_id}`, {
            method: "DELETE",
            headers: { ...ibHeaders(this.getEnv()), "X-Confirm-Delete": machine_id, "Idempotency-Key": crypto.randomUUID() },
          });
          return text({ ok: r.ok || r.status === 204, status: r.status });
        } catch (e) {
          return text({ ok: false, error: String(e) });
        }
      },
    );

    this.server.tool(
      "renderkit_creative_catalog",
      "The full v8 creative surface with copy-paste snippets: the drawing kit (rk.vec SVG construction + rk.human posable figure), sentence sync, the 28-emotion mood layer, transitions as authored code, AI background music, beat sync, audio reactivity, RKFX, unlimited SFX, captions, graphics. Call this before designing any video or graphic.",
      {},
      async () => {
        const catalog = await creativeCatalog(this.getEnv());
        if (catalog) return text(catalog);
        return text({
          ok: false,
          error: "creative catalog unavailable",
          fallback: "the docs/creative-catalog.json file is generated by scripts/gen_catalog.py on the main branch",
        });
      },
    );

    this.server.tool(
      "renderkit_visual_cookbook",
      "Code-drawn visual recipes: people (standing/walking/lifting/typing figures, expressive faces), environments (home room, gym, street, nature, space), objects (dumbbell, phone, laptop, bed, house), motion cycles and composition rules. THE fix for text-only videos: call this and DRAW the script's nouns with rk.vec + rk.human.",
      { topic: z.string().default("") },
      async ({ topic }) => {
        const cookbook = await docJson(this.getEnv(), "visual-cookbook.json");
        if (!cookbook) {
          return text({
            ok: false,
            error: "visual cookbook unavailable (docs/visual-cookbook.json is generated by scripts/gen_catalog.py)",
          });
        }
        return text({ ...cookbook, topic: topic || "" });
      },
    );

    this.server.tool(
      "renderkit_transition_guide",
      "The v8 authored-transition contract (window.__rkTransitionCustom(pin, pout, sceneEl, overlayEl, ctx), --rk-pin/--rk-pout, per-scene code, agent-owned timing) plus complete worked transitions to compose and mutate. There are NO prebuilt transition types in v8.",
      {},
      async () => {
        const guide = await docJson(this.getEnv(), "transition-guide.json");
        if (!guide) {
          return text({
            ok: false,
            error: "transition guide unavailable (docs/transition-guide.json is generated by scripts/gen_catalog.py)",
          });
        }
        return text(guide);
      },
    );

    this.server.tool(
      "renderkit_emotion_analyze",
      "Standalone 28-emotion scoring runs in the LOCAL MCP server and inside every render (the Actions runner downloads the keyless go_emotions model). This Worker cannot run the model itself - call it to learn the contract, read scores from rendered meta (emotion.arc) and from rk.emotion inside scenes.",
      {},
      async () =>
        text({
          ok: true,
          where: "the model runs during renderkit prepare on the render runner and in the local MCP server (renderkit_emotion_analyze)",
          model: "SamLowe/roberta-base-go_emotions ONNX int8 - 28 go_emotions labels, keyless download via github.com/coreselfmastery/emotion",
          in_scene:
            "rk.emotion {available, index, label, hue, energy, valence, arc, score(label), top(k)} + --rk-emo/--rk-emo-hue/--rk-emo-energy/--rk-emo-valence CSS vars + __rkEmotionHook",
          labels: [
            "admiration", "amusement", "anger", "annoyance", "approval", "caring",
            "confusion", "curiosity", "desire", "disappointment", "disapproval",
            "disgust", "embarrassment", "excitement", "fear", "gratitude", "grief",
            "joy", "love", "nervousness", "optimism", "pride", "realization",
            "relief", "remorse", "sadness", "surprise", "neutral",
          ],
        }),
    );

    this.server.tool(
      "renderkit_storytelling_guide",
      "The RenderKit storytelling playbook tuned to your topic, audience and duration: hook/beat structure, scene-length targets, narration style, visual-beat sync patterns, sound design and CTA. Call it before writing the script so the story never comes out flat.",
      { topic: z.string().default(""), audience: z.string().default(""), duration_seconds: z.number().int().min(0).max(3600).default(0) },
      async ({ topic, audience, duration_seconds }) => {
        const playbook = await storyPlaybook(this.getEnv());
        const dur = duration_seconds > 0 ? duration_seconds : 45;
        const scenes = dur <= 30 ? 4 : dur <= 60 ? 5 : dur <= 120 ? 7 : dur <= 240 ? 9 : 11;
        if (!playbook) {
          return text({
            ok: false,
            error: "story playbook unavailable (docs/story-playbook.json is generated by scripts/gen_catalog.py)",
          });
        }
        return text({
          ...playbook,
          topic: topic || "(unset)",
          audience: audience || "general",
          duration_seconds: dur,
          scene_budget: {
            scenes,
            seconds_per_scene: Math.max(3.5, Math.round((dur / scenes) * 10) / 10),
            rule: "2-3 short sentences per scene; one visual idea per sentence (beat)",
          },
        });
      },
    );

    this.server.tool(
      "renderkit_capabilities",
      "Describe the RenderKit pipeline, creative contract and available spec fields.",
      {},
      async () => text({
        creative: "Every video/graphic is authored in HTML/CSS/JS; no templates, no presets, no AI image generation.",
        video: {
          fps: 60,
          sizes: ["1920x1080", "1080x1920", "any even size up to 3840"],
          engines: ["Chromium", "FFmpeg"],
          voice: "Kokoro (54 voices, local)",
          captions: "faster-whisper word timestamps",
          images: "direct URL assets only; code-first visuals; draw everything else with rk.vec/rk.human",
          sfx: "Stable Audio 3 Small SFX, unlimited events, downloaded automatically, no API key",
          transitions: "authored code per boundary (transition {duration, html, css, js, data}); zero prebuilt looks by design",
          emotion: "28-emotion go_emotions model scores every sentence; rk.emotion + --rk-emo-* CSS vars drive palette and pace",
          bgm: "music source 'ai': midi-model composes a deterministic mood-matched track from the script's emotion arc",
          drawing: "rk.vec (SVG paths, capsules, blobs, gradients) + rk.human (posable figure) injected into every scene",
          beat_sync: "rk.beat + --rk-cue/--rk-beat/--rk-word/--rk-wordp CSS vars",
          audio_reactive: "rk.audio.level(t)/bands(t) + --rk-a-level/--rk-a-bass/--rk-a-mid/--rk-a-high",
          rkfx: "rk.easing, rk.track, rk.spring, rk.noise, rk.mat4/v3, rk.rig2d/rig3d bones - injected into every scene",
        },
        graphics: ["instagram_carousel", "instagram_single", "youtube_thumbnail", "youtube_banner (safe crop + guides)", "logo"],
        mcp: ["renderkit_render_video", "renderkit_create_graphic", "renderkit_generate_sfx", "renderkit_creative_catalog", "renderkit_storytelling_guide", "renderkit_instabox_upload", "renderkit_instabox_cleanup"],
        install: "none on the agent machine; all rendering in GitHub Actions",
      }),
    );

    this.server.tool(
      "renderkit_instabox_upload",
      "Upload a public video URL (for example a release asset) to a temporary InstaBox sandbox and return a public watch URL. The sandbox self-deletes after the TTL (default 6h) and the daily cleanup workflow also prunes stale previews.",
      { video_url: z.string(), title: z.string().default("RenderKit video"), ttl_hours: z.number().min(0.25).max(24).default(6) },
      async ({ video_url, title, ttl_hours }) => {
        try {
          return text(await instaboxUpload(this.getEnv(), video_url, title, ttl_hours));
        } catch (e) {
          return text({ ok: false, error: String(e) });
        }
      },
    );

    this.server.tool(
      "renderkit_instabox_cleanup",
      "Delete renderkit InstaBox sandboxes older than max_age_hours.",
      { max_age_hours: z.number().default(6), dry_run: z.boolean().default(false) },
      async ({ max_age_hours, dry_run }) => {
        try {
          return text({ ok: true, deleted: await instaboxCleanup(this.getEnv(), max_age_hours, dry_run) });
        } catch (e) {
          return text({ ok: false, error: String(e) });
        }
      },
    );

    this.server.tool(
      "renderkit_voices",
      "List Kokoro voices available for the 'voice' field (local Kokoro runs on the render runner; this Worker cannot synthesize).",
      {},
      async () => {
        const voices = voicesFromSchema(await projectSchema(this.getEnv()));
        const list = voices.length ? voices : KOKORO_VOICES;
        return text({ count: list.length, voices: list, source: voices.length ? "schema" : "bundled" });
      },
    );

    this.server.tool(
      "renderkit_validate_spec",
      "Structural validation of a project spec. Shares the validator behind renderkit_lint_project, so both tools always agree with the render engine.",
      { project: z.object({}).passthrough() },
      async ({ project }) => {
        const p = project as any;
        const result = lintProject(await projectSchema(this.getEnv()), p);
        if (result.errors.length) return text({ ok: false, errors: result.errors });
        return text({ ok: true, id: p?.id, scenes: Array.isArray(p?.scenes) ? p.scenes.length : 0, fps: p?.fps || 60 });
      },
    );

    this.server.tool(
      "renderkit_gallery_stats",
      "Aggregate gallery statistics.",
      {},
      async () => {
        const idx = await galleryIndex(this.getEnv());
        const videos = idx.videos || [];
        const total = videos.reduce((s: number, v: any) => s + (Number(v.duration) || 0), 0);
        return text({
          count: videos.length,
          total_seconds: Math.round(total * 100) / 100,
          vertical: videos.filter((v: any) => v.orientation === "vertical").length,
        });
      },
    );

    this.server.resource("gallery-index", "gallery://index", { mimeType: "application/json" }, async () => ({
      contents: [{ uri: "gallery://index", mimeType: "application/json", text: JSON.stringify(await galleryIndex(this.getEnv())) }],
    }));
  }
}

export default {
  fetch(req: Request, env: Env, ctx: any): Response | Promise<Response> {
    if (env.MCP_TOKEN && req.headers.get("authorization") !== `Bearer ${env.MCP_TOKEN}`) {
      return new Response(JSON.stringify({ error: "unauthorized" }), { status: 401, headers: { "content-type": "application/json" } });
    }
    return RenderKitMCP.serve("/mcp", { binding: "MCP_OBJECT" }).fetch(req, env, ctx);
  },
};
