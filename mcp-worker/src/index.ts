import { McpAgent } from "agents/mcp";
import { McpServer } from "@modelcontextprotocol/sdk/server/mcp.js";
import { z } from "zod";

import { withRenderId } from "./ids";
import { KOKORO_VOICES, lintProject, voicesFromSchema } from "./lint.js";
import { MOODS, lexiconScores } from "./emotion.js";

export interface Env {
  GH_TOKEN: string;
  INSTABOX_API_KEY: string;
  GITHUB_REPO?: string;
  MCP_TOKEN?: string;
}

const API = "https://api.github.com";
const INSTABOX = "https://api.instabox.sh";
type Json = Record<string, unknown>;

/** The gallery Pages site (linked from every discovery surface). */
const GALLERY_URL = "https://renderkit001-del.github.io/renderkit/";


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

/** Contents-API PUT that returns the commit sha it created (used by findRun). */
async function putFile(env: Env, path: string, content: string, branch: string, message: string): Promise<string> {
  const existing = await gh(env, `/repos/${repo(env)}/contents/${path}?ref=${branch}`);
  const body: Json = { message, content: b64encode(content), branch };
  if (existing.ok) body.sha = (await existing.json() as any).sha;
  const updated = await ghJson<any>(env, `/repos/${repo(env)}/contents/${path}`, { method: "PUT", body: JSON.stringify(body) });
  return String(updated?.commit?.sha || "");
}

function parseDate(value: string): number {
  return Date.parse(value.endsWith("Z") ? value : value + "Z");
}

/**
 * Find the Actions run a dispatch just created.
 *
 * v9 race fix: with batch renders firing dispatches back-to-back, "any
 * repository_dispatch run newer than T-5s" matched the WRONG run. The
 * matcher now requires (a) the expected workflow file (render/graphics/sfx
 * can never cross-match), (b) the commit sha putFile just created on the
 * job branch when we have one, and (c) still "newer than since" as a
 * fallback for dispatches that carry no file (SFX).
 */
async function findRun(env: Env, sinceMs: number, waitMs = 30000, workflow = "render.yml", headSha = ""): Promise<any | null> {
  const deadline = Date.now() + waitMs;
  let fallback: any = null;
  while (Date.now() < deadline) {
    const data = await ghJson(env, `/repos/${repo(env)}/actions/runs?event=repository_dispatch&per_page=20`);
    const runs = (data.workflow_runs || []).filter(
      (r: any) => !workflow || String(r.path || "").endsWith(`/${workflow}`),
    );
    for (const r of runs) {
      if (parseDate(r.run_started_at || r.created_at) < sinceMs - 5000) continue;
      if (headSha && r.head_sha === headSha) return r;
      if (!fallback) fallback = r;
    }
    if (!headSha && fallback) return fallback;
    await new Promise((r) => setTimeout(r, 2000));
  }
  return fallback;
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

async function galleryIndex(env: Env, page = 1): Promise<any> {
  const manifest = await galleryManifest(env);
  if (manifest.version === 2 && manifest.pages) {
    const pageCount = manifest.page_count || manifest.pages.length || 1;
    const n = Math.max(1, Math.min(page, pageCount));
    const first = await galleryPage(env, n, manifest);
    return {
      ...manifest,
      videos: first.videos || [],
      page: n,
      page_count: pageCount,
      note: `page ${n} of ${pageCount}; pass page= to renderkit_list_videos to read the others`,
    };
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
    { name: "renderkit", version: "9.0.0" },
    {
      instructions:
        "Zero-install RenderKit v9 MCP. The agent only sends JSON to this URL; no repo clone, Python, Playwright, Chromium or model download happens on the agent machine. FIRST call renderkit_start_here - it returns the whole pipeline, a minimal spec skeleton and the mistakes that waste a render, so you can design your first video in one round trip. Build a Project with scenes (HTML/CSS/JS, narration, captions, unlimited AI sfx events, AI background music, a 28-emotion mood layer and transitions authored as YOUR OWN code - html/css/js per scene, no prebuilt types). Creative layers to use in every video: DRAW the subject (rk.vec SVG kit + rk.human posable figure - renderkit_visual_cookbook ships complete recipes for figures, rooms, gyms, streets; text-only scenes are a bug), sentence sync (rk.sentence + rk.beatSwap - one visual per sentence), emotion (rk.emotion + --rk-emo-hue/--rk-emo-energy/--rk-emo-valence follow the script's feelings; renderkit_emotion_analyze scores lines instantly while you write), authored transitions with v9.5 two-scene boundary composites (window.__rkBoundaryCustom(p, layerA, layerB, ov, ctx) - BOTH scenes stay live through the seam; renderkit_transition_guide ships complete worked composites), v9 multi-BGM storytelling (bgm_tracks: one AI track per act, each composed from that act's dominant feeling or a pinned mood, equal-power crossfades), single-track AI BGM (music source 'ai'), beat sync (rk.beat, --rk-cue/--rk-beat/--rk-word), audio reactivity (rk.audio.level/bands, --rk-a-*), RKFX (rk.easing/track/spring/noise/mat4/v3/rig2d/rig3d - injected, no framework download). No templates, presets, prebuilt transitions or AI image generation: every visual is the agent's own code. Flow: renderkit_start_here -> (catalog/cookbook/guide as needed) -> renderkit_lint_project -> renderkit_render_video -> poll renderkit_queue_status/render_status -> renderkit_get_video. Graphics use renderkit_create_graphic.",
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
          const sha = await putFile(this.getEnv(), `jobs/${id}.json`, JSON.stringify(spec, null, 2), "render-jobs", `render: ${id}`);
          const since = Date.now();
          await ghJson(this.getEnv(), `/repos/${repo(this.getEnv())}/dispatches`, {
            method: "POST",
            body: JSON.stringify({ event_type: "render.request", client_payload: { render_id: id, project_path: `jobs/${id}.json`, project_branch: "render-jobs" } }),
          });
          const run = await findRun(this.getEnv(), since, 30000, "render.yml", sha);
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

    this.server.tool(
      "renderkit_list_videos",
      "List gallery videos page by page (100 per page). Page 1 is the newest; pass page=2+ for older renders. Every entry now carries emotion (28-model proof) and bgm (per-act music facts).",
      { page: z.number().int().min(1).max(100).default(1) },
      async ({ page }) => text(await galleryIndex(this.getEnv(), page)),
    );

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
          const sha = await putFile(this.getEnv(), `graphics/${id}.json`, JSON.stringify(project, null, 2), "render-jobs", `graphic: ${id}`);
          const since = Date.now();
          await ghJson(this.getEnv(), `/repos/${repo(this.getEnv())}/dispatches`, {
            method: "POST",
            body: JSON.stringify({ event_type: "graphics.request", client_payload: { graphic_id: id, project_path: `graphics/${id}.json`, project_branch: "render-jobs" } }),
          });
          const run = await findRun(this.getEnv(), since, 30000, "graphics.yml", sha);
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
          const since = Date.now();
          await ghJson(this.getEnv(), `/repos/${repo(this.getEnv())}/dispatches`, {
            method: "POST",
            body: JSON.stringify({ event_type: "sfx.request", client_payload: { sfx_id: id, prompt, duration, provider } }),
          });
          const run = await findRun(this.getEnv(), since, 30000, "sfx.yml");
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
      "renderkit_start_here",
      "THE FIRST CALL for a new agent: the whole RenderKit pipeline in one answer - the exact tool order, a minimal working spec skeleton, the v9 multi-BGM storytelling fields, the drawing/sync/emotion layers with copy-paste snippets, how to poll renders and fetch the finished video, plus the common mistakes that waste a render. Read this once and you can build your first video without any other discovery call.",
      { topic: z.string().default(""), duration_seconds: z.number().int().min(0).max(3600).default(0) },
      async ({ topic, duration_seconds }) => {
        const dur = duration_seconds > 0 ? duration_seconds : 60;
        const scenes = dur <= 30 ? 4 : dur <= 60 ? 5 : dur <= 120 ? 7 : 9;
        return text({
          ok: true,
          version: "9.0.0",
          mcp_url: "https://renderkit-mcp.renderkit-mcp.workers.dev/mcp",
          gallery: GALLERY_URL,
          workflow: [
            "1. (you are here) renderkit_start_here",
            "2. renderkit_creative_catalog + renderkit_visual_cookbook + renderkit_transition_guide (only the parts you need)",
            "3. write the spec: scenes with html/css/js you author + narration (2-3 short sentences per scene)",
            "4. renderkit_lint_project {project} - fix every error BEFORE dispatching (the engine rejects the same input)",
            "5. renderkit_render_video {project, wait:true} - dispatches the GitHub Actions render (parallel chunks, 60fps)",
            "6. poll renderkit_render_status {run_id} (or renderkit_queue_status) until conclusion == success",
            "7. renderkit_get_video {video_id} - gallery entry + download_url (the video is public in the gallery)",
          ],
          skeleton: {
            id: "my-video",
            title: topic ? `${topic} - in 60 seconds` : "My video",
            voice: { provider: "kokoro", voice: "am_michael" },
            captions: { enabled: true },
            sound: { auto: true },
            music: { source: "ai", volume: 0.12, fade_out: 2.5 },
            scenes: Array.from({ length: Math.min(scenes, 5) }, (_, i) => ({
              id: `scene-${i + 1}`,
              narration: "Two or three short sentences. One visual idea each.",
              html: '<div id="stage">DRAW the subject with rk.vec / rk.human, not just text</div>',
              css: "#stage{position:absolute;inset:0;background:#0b0e14}",
              js: "function tick(){ requestAnimationFrame(tick) } tick()",
            })),
          },
          v9_multi_bgm: {
            field: "bgm_tracks",
            replaces: "music (they are mutually exclusive)",
            shape: [
              { id: "act-1", source: "ai", scenes: ["scene-1", "scene-2"], mood: "caring", crossfade: 1.5 },
              { id: "act-2", source: "ai", scenes: ["scene-3"], mood: "fear", crossfade: 2 },
              { id: "act-3", source: "ai", scenes: ["scene-4", "scene-5"], mood: "pride" },
            ],
            how:
              "each act is composed from its own dominant sentence emotion (the 28-emotion model) or the pinned mood; neighbours blend with equal-power crossfades; URL tracks work per act too",
          },
          layers_that_make_videos_good: {
            draw: "rk.vec (SVG kit) + rk.human (posable figure) - a text-only scene is a bug; renderkit_visual_cookbook has complete recipes",
            sentence_sync: "rk.sentence + rk.beatSwap('#panels') - one visual change per sentence",
            emotion: "rk.emotion + --rk-emo-hue/--rk-emo-energy/--rk-emo-valence - the palette follows the script's feelings",
            transitions: "scene.transition {duration, html, css, js} - authored code per boundary, zero prebuilt looks; js may define __rkBoundaryCustom for a v9.5 two-scene live composite (both scenes overlap and render through the seam)",
            beat_and_audio: "rk.beat, --rk-cue/--rk-beat/--rk-word, rk.audio.level/bands + --rk-a-*",
            sfx: "sfx: [{name, prompt, start}] unlimited, or sound: {auto: true}",
          },
          mistakes_that_waste_a_render: [
            "narration with no duration and voice.provider 'none' (the spec is rejected)",
            "scene.transition with a v7 'type' (deleted in v8; author html/css/js instead)",
            "text-only scenes (the linter will tell you; DRAW with rk.vec/rk.human)",
            "CSS transitions or setTimeout in scene js (use CSS animations or rk.t - the clock is virtual)",
            "skipping renderkit_lint_project and dispatching a broken spec",
          ],
          timing: "a 60s 1080p60 video typically renders in 4-8 minutes end to end (parallel GitHub-hosted runners); render_ms lands in the gallery entry",
        });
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
      "The v9.5 authored-transition guide. PREFERRED: window.__rkBoundaryCustom = (p, layerA, layerB, ov, ctx) - a two-scene LIVE composite: the scenes overlap for the transition duration, the outgoing scene renders its last frames while the incoming renders its first ones, and the hook composes the two live layers (push, wipe, zoom-through, whip pan, doors, glitch, iris, 3D roll...). No dip plates, no hard cut, no empty mid-transition frames. ctx carries from/to scene hues + ease/EASE. Also documented: the v8 per-scene overlay model (window.__rkTransitionCustom(pin, pout, sceneEl, overlayEl, ctx), --rk-pin/--rk-pout) for single-scene looks. Zero prebuilt types in either model - every look is the agent's own code.",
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
      "Score any text with the 28-emotion system and get the mood mapping (hue/energy/valence + BGM tempo/key/instruments). Pass text= to score it RIGHT NOW with the worker's lexicon preview (instant, zero download); omit text for the contract and how the real go_emotions model runs inside every render. Use it while writing the script: the same labels drive rk.emotion, --rk-emo-* and per-act bgm_tracks moods.",
      { text: z.string().max(4000).optional() },
      async ({ text: input }) => {
        const contract = {
          where: "the go_emotions model (SamLowe/roberta-base ONNX int8, keyless) runs during every render's prepare and in the local MCP server (renderkit mcp)",
          in_render:
            "every script sentence is scored; moods land in bundle/emotions.json, drive rk.emotion + --rk-emo-hue/--rk-emo-energy/--rk-emo-valence in every scene, condition the AI BGM (per act with bgm_tracks) and are published in the gallery entry (emotion.available, dominant_mix, arc)",
          in_scene:
            "rk.emotion {available, index, label, hue, energy, valence, arc, score(label), top(k)} + __rkEmotionHook",
          labels: Object.keys(MOODS),
        };
        if (input === undefined || input === "") return text({ ok: true, ...contract });
        const { scores, dominant, mood } = lexiconScores(input);
        const ranked = Object.entries(scores)
          .filter(([, v]) => (v as number) > 0)
          .sort((a, b) => (b[1] as number) - (a[1] as number))
          .slice(0, 6)
          .map(([label, v]) => ({ label, score: Math.round((v as number) * 100) / 100 }));
        return text({
          ok: true,
          text: input.slice(0, 200),
          method: "worker lexicon preview (instant); the render re-scores with the real go_emotions model",
          dominant,
          scores,
          top: ranked,
          mood: {
            hue: mood.hue,
            energy: mood.energy,
            valence: mood.valence,
            bgm: mood.bgm,
            note: "this is the mood a bgm_tracks act pinned to this label would compose from",
          },
          ...contract,
        });
      },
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
          emotion: "28-emotion go_emotions model scores every sentence; rk.emotion + --rk-emo-* CSS vars drive palette and pace; gallery entries publish the proof (emotion.available + dominant_mix + arc)",
          bgm: "music source 'ai': one deterministic mood-matched track from the script's emotion arc. v9: bgm_tracks composes one track per act of the story (per-act dominant emotion or pinned mood, equal-power crossfades) - the music itself tells the story",
          drawing: "rk.vec (SVG paths, capsules, blobs, gradients) + rk.human (posable figure) injected into every scene",
          beat_sync: "rk.beat + --rk-cue/--rk-beat/--rk-word/--rk-wordp CSS vars",
          audio_reactive: "rk.audio.level(t)/bands(t) + --rk-a-level/--rk-a-bass/--rk-a-mid/--rk-a-high",
          rkfx: "rk.easing, rk.track, rk.spring, rk.noise, rk.mat4/v3, rk.rig2d/rig3d bones - injected into every scene",
        },
        graphics: ["instagram_carousel", "instagram_single", "youtube_thumbnail", "youtube_banner (safe crop + guides)", "logo"],
        mcp: ["renderkit_start_here", "renderkit_render_video", "renderkit_create_graphic", "renderkit_generate_sfx", "renderkit_emotion_analyze (instant worker-side scoring)", "renderkit_creative_catalog", "renderkit_storytelling_guide", "renderkit_instabox_upload", "renderkit_instabox_cleanup"],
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
      "Aggregate gallery statistics (all pages, not just page 1).",
      {},
      async () => {
        const manifest = await galleryManifest(this.getEnv());
        // v9 fix: the manifest's stats are computed over EVERY video across
        // every page by the publisher; aggregating page-1 videos here used to
        // silently under-report as soon as the gallery paginated.
        if (manifest.stats && (manifest.stats.count != null)) {
          const stats = manifest.stats;
          const count = Number(stats.count) || 0;
          return text({
            count,
            total_seconds: Math.round((Number(stats.total_seconds) || 0) * 100) / 100,
            vertical: Number(stats.vertical ?? stats.vertical_count ?? 0) || 0,
            horizontal: Number(stats.horizontal ?? (count - (Number(stats.vertical ?? 0) || 0))) || 0,
            pages: manifest.page_count || (manifest.pages || []).length || 1,
            source: "manifest (all pages)",
          });
        }
        const idx = await galleryIndex(this.getEnv());
        const videos = idx.videos || [];
        const total = videos.reduce((s: number, v: any) => s + (Number(v.duration) || 0), 0);
        return text({
          count: videos.length,
          total_seconds: Math.round(total * 100) / 100,
          vertical: videos.filter((v: any) => v.orientation === "vertical").length,
          pages: idx.page_count || 1,
          source: "page-1 fallback (manifest stats missing)",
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
    // ------------------------------------------------------------------
    // v9 agent-discovery routes. workers.dev domains get a Cloudflare
    // content-signal robots.txt by default that tells AI agents to keep
    // away; this worker serves its own permissive robots + a JSON landing
    // page with the exact MCP URL so any agent (or human) can connect in
    // one GET instead of guessing or reading a 404.
    // ------------------------------------------------------------------
    const url = new URL(req.url);
    const json = (body: unknown, status = 200) =>
      new Response(JSON.stringify(body, null, 2), {
        status,
        headers: {
          "content-type": "application/json; charset=utf-8",
          "access-control-allow-origin": "*",
          "cache-control": "no-store",
        },
      });
    if (req.method === "GET") {
      if (url.pathname === "/" || url.pathname === "/info") {
        return json({
          ok: true,
          server: "renderkit",
          version: "9.0.0",
          protocol: "streamable-http",
          mcp_url: `https://renderkit-mcp.renderkit-mcp.workers.dev/mcp`,
          transport: { endpoint: "/mcp", methods: ["POST", "GET", "DELETE", "OPTIONS"], session_header: "mcp-session-id" },
          gallery: GALLERY_URL,
          repo: `https://github.com/${repo(env)}`,
          first_tool: "renderkit_start_here",
          tools: 27,
          quickstart:
            "POST /mcp JSON-RPC (initialize -> tools/call renderkit_start_here -> tools/call renderkit_render_video). Zero install: rendering runs in GitHub Actions and publishes to the gallery.",
          note_stdlib_clients:
            "Cloudflare's Browser Integrity Check (error 1010) blocks the DEFAULT stdlib Python-urllib User-Agent on workers.dev. Set any custom UA header (User-Agent: renderkit-agent/1.0) and you are through - requests/httpx/node/curl and every normal MCP client are unaffected.",
        });
      }
      if (url.pathname === "/.well-known/mcp.json") {
        return json({
          name: "renderkit",
          version: "9.0.0",
          mcp_url: `https://renderkit-mcp.renderkit-mcp.workers.dev/mcp`,
          transport: "streamable-http",
          gallery: GALLERY_URL,
          description: "Zero-install 60fps video rendering MCP: HTML/CSS/JS scenes in, published videos out.",
        });
      }
      if (url.pathname === "/robots.txt") {
        return new Response(
          "User-agent: *\nAllow: /\nAllow: /mcp\nAllow: /.well-known/mcp.json\n\n# RenderKit welcomes AI agents: this MCP server exists to be used by them.\n",
          { status: 200, headers: { "content-type": "text/plain; charset=utf-8", "cache-control": "public, max-age=86400" } },
        );
      }
      if (url.pathname === "/health") {
        return json({ ok: true, version: "9.0.0", time: new Date().toISOString() });
      }
      if (url.pathname === "/gallery") {
        return Response.redirect(GALLERY_URL, 302);
      }
    }
    return RenderKitMCP.serve("/mcp", { binding: "MCP_OBJECT" }).fetch(req, env, ctx);
  },
};
