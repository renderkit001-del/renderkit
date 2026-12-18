/* RenderKit gallery v2 - vanilla JS, no build step, paginated for scale. */
const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));

const PAGE_CACHE = new Map();
const state = { tab: "videos", q: "", orientation: "all", tag: "", sort: "newest", graphicKind: "all", layout: "horizontal" };
let videoManifest = null;
let videoPagesLoaded = 0;
let videos = [];
let legacyVideos = null;
let graphics = [];
let graphicsIndex = null;
let lastFocused = null;
let currentVideoId = "";
let currentGraphicId = "";
let loadingPages = false;

function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[c]);
}
function fmtDuration(seconds) {
  const s = Math.max(0, Math.round(Number(seconds) || 0));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}
function fmtDate(iso) {
  try { return new Date(iso).toLocaleDateString(undefined, { year: "numeric", month: "short", day: "numeric" }); }
  catch (e) { return ""; }
}
function fmtRuntime(seconds) {
  const s = Math.round(Number(seconds) || 0);
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  return h ? `${h}h ${m}m` : `${m}m ${s % 60}s`;
}
function isFuture(iso) { return !!iso && new Date(iso).getTime() > Date.now(); }

async function fetchJson(url) {
  const res = await fetch(url, { cache: "no-store" });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

/* ------------------------------------------------------------------ videos */
async function loadVideos() {
  const data = await fetchJson(`media/index.json?t=${Date.now()}`);
  if (data.version === 2 && Array.isArray(data.pages)) {
    videoManifest = data;
    await loadVideoPage(1);
  } else {
    legacyVideos = Array.isArray(data.videos) ? data.videos : [];
    videos = legacyVideos;
  }
  // v9.5: the orientation chips (All | 16:9 | 9:16) render on FIRST load.
  // They used to appear only after a tab click, so the "vertical" filter
  // looked dead on a fresh page.
  renderChips();
  updateStats();
  renderTags();
  renderCurrent();
}

async function loadVideoPage(n) {
  if (!videoManifest || n < 1 || n > Number(videoManifest.page_count || 0) || loadingPages) return;
  if (n <= videoPagesLoaded && PAGE_CACHE.has(n)) return;
  const page = videoManifest.pages[n - 1];
  if (!page) return;
  loadingPages = true;
  try {
    if (!PAGE_CACHE.has(n)) PAGE_CACHE.set(n, await fetchJson(`${page.file}?t=${Date.now()}`));
    const data = PAGE_CACHE.get(n);
    videos = videos.concat(data.videos || []);
    videoPagesLoaded = n;
    updateStats();
    renderCurrent();
  } catch (err) {
    console.error(err);
  } finally {
    loadingPages = false;
  }
}

function moreVideoPages() {
  return !!(videoManifest && videoPagesLoaded < Number(videoManifest.page_count || 0));
}

function videoPool() {
  return videos;
}

function filteredVideos() {
  const q = state.q.trim().toLowerCase();
  const list = videoPool().filter((v) => {
    if (state.orientation !== "all" && v.orientation !== state.orientation) return false;
    if (state.tag && !(v.tags || []).includes(state.tag)) return false;
    if (!q) return true;
    return [v.title, v.description, v.id, (v.tags || []).join(" "), v.voice, v.model]
      .join(" ").toLowerCase().includes(q);
  });
  return sortList(list, state.sort);
}

function sortList(list, sort) {
  return list.slice().sort((a, b) => {
    if (sort === "newest") return new Date(b.created_at || 0) - new Date(a.created_at || 0);
    if (sort === "oldest") return new Date(a.created_at || 0) - new Date(b.created_at || 0);
    if (sort === "longest") return (b.duration || b.slide_count || 0) - (a.duration || a.slide_count || 0);
    if (sort === "shortest") return (a.duration || a.slide_count || 0) - (b.duration || b.slide_count || 0);
    return String(a.title).localeCompare(String(b.title));
  });
}

function videoCard(v) {
  return `
    <article class="card" tabindex="0" role="button" data-kind="video" data-id="${escapeHtml(v.id)}"
      aria-label="Play ${escapeHtml(v.title)}" style="--ar:16/9">
      <div class="thumb">
        <img loading="lazy" src="${escapeHtml(v.poster)}" alt="${escapeHtml(v.title)} poster"
          onerror="this.style.opacity=.25">
        <video class="hover-video" muted loop playsinline preload="none" data-src="${escapeHtml(v.hover || v.video_url || v.download_url)}"></video>
        <span class="play" aria-hidden="true"></span>
        <span class="badge badge-duration">${fmtDuration(v.duration)}</span>
        <span class="badge badge-fps">60 FPS</span>
        <span class="badge badge-kind" style="color:${v.orientation === "vertical" ? "#fbbf24" : "#67e8f9"}">${v.orientation === "vertical" ? "9:16" : "16:9"}</span>
        <span class="card-date">${fmtDate(v.created_at)}</span>
      </div>
      <div class="card-body">
        <h3>${escapeHtml(v.title)}</h3>
        <p>${escapeHtml(v.description)}</p>
        <div class="card-tags">${(v.tags || []).slice(0, 4).map((t) => `<span>#${escapeHtml(t)}</span>`).join("")}</div>
      </div>
    </article>`;
}

function renderVideos() {
  const grid = $("#grid");
  const list = filteredVideos();
  grid.innerHTML = list.map(videoCard).join("");
  $("#load-more").hidden = !moreVideoPages();
  $("#sentinel").style.display = moreVideoPages() ? "block" : "none";
  updateEmptyState(list.length, "videos");
  updateSearchNote();
  bindCards();
}

/* ----------------------------------------------------------------- graphics */
async function loadGraphics() {
  if (graphicsIndex) return;
  try {
    graphicsIndex = await fetchJson(`media/graphics.json?t=${Date.now()}`);
    graphics = Array.isArray(graphicsIndex.graphics) ? graphicsIndex.graphics : [];
  } catch (err) {
    console.error(err);
    graphicsIndex = { graphics: [] };
    graphics = [];
  }
  renderTags();
  renderCurrent();
}

function filteredGraphics() {
  const q = state.q.trim().toLowerCase();
  const list = graphics.filter((g) => {
    if (state.graphicKind !== "all" && g.kind !== state.graphicKind) return false;
    if (state.tag && !(g.tags || []).includes(state.tag)) return false;
    if (!q) return true;
    return [g.title, g.description, g.id, g.kind_label, (g.tags || []).join(" ")]
      .join(" ").toLowerCase().includes(q);
  });
  return sortList(list, state.sort);
}

function graphicCard(g) {
  const first = (g.slides && g.slides[0]) || {};
  const slideCount = g.slide_count || (g.slides ? g.slides.length : 0);
  return `
    <article class="card" tabindex="0" role="button" data-kind="graphic" data-id="${escapeHtml(g.id)}"
      aria-label="Open ${escapeHtml(g.title)}" style="--ar:${g.width}/${g.height}">
      <div class="thumb">
        <img loading="lazy" src="${escapeHtml(first.url || g.download_url)}" alt="${escapeHtml(g.title)}"
          onerror="this.style.opacity=.25">
        <video class="hover-video" muted loop playsinline preload="none" data-src="${escapeHtml(g.preview || "")}"></video>
        <span class="play" aria-hidden="true"></span>
        <span class="badge badge-kind">${escapeHtml(g.kind_label || g.kind)}</span>
        <span class="badge badge-duration">${slideCount} ${slideCount === 1 ? "SLIDE" : "SLIDES"}</span>
        <span class="badge badge-fps">${g.width}×${g.height}</span>
        <span class="card-date">${fmtDate(g.created_at)}</span>
      </div>
      <div class="card-body">
        <h3>${escapeHtml(g.title)}</h3>
        <p>${escapeHtml(g.description)}</p>
        <div class="card-tags">${(g.tags || []).slice(0, 4).map((t) => `<span>#${escapeHtml(t)}</span>`).join("")}</div>
      </div>
    </article>`;
}

function renderGraphics() {
  const grid = $("#grid");
  const list = filteredGraphics();
  grid.innerHTML = list.map(graphicCard).join("");
  $("#load-more").hidden = true;
  $("#sentinel").style.display = "none";
  updateEmptyState(list.length, "graphics");
  updateSearchNote();
  bindCards();
}

/* --------------------------------------------------------------------- UI */
function renderChips() {
  const chips = $("#chips");
  const options = state.tab === "videos"
    ? [{ key: "all", label: "All" }, { key: "horizontal", label: "16:9" }, { key: "vertical", label: "9:16" }]
    : [
        { key: "all", label: "All" },
        { key: "instagram_carousel", label: "Carousels" },
        { key: "youtube_thumbnail", label: "Thumbnails" },
        { key: "youtube_banner", label: "Banners" },
        { key: "logo", label: "Logos" },
      ];
  const active = state.tab === "videos" ? state.orientation : state.graphicKind;
  chips.innerHTML = options.map((o) => `
    <button class="chip ${active === o.key ? "active" : ""}" data-value="${o.key}" role="tab"
      aria-selected="${active === o.key}">${o.label}</button>`).join("");
  $$(".chip", chips).forEach((btn) => btn.addEventListener("click", () => {
    if (state.tab === "videos") state.orientation = btn.dataset.value;
    else state.graphicKind = btn.dataset.value;
    renderChips();
    renderCurrent();
  }));
}

function renderTags() {
  const source = state.tab === "videos" ? videos : graphics;
  const counts = new Map();
  for (const item of source) for (const t of item.tags || []) counts.set(t, (counts.get(t) || 0) + 1);
  const row = $("#tag-row");
  const tags = Array.from(counts.entries()).sort((a, b) => b[1] - a[1]).slice(0, 14);
  row.innerHTML = tags.map(([tag, n]) => `
    <button class="tag ${state.tag === tag ? "active" : ""}" data-tag="${escapeHtml(tag)}">${escapeHtml(tag)} <span>${n}</span></button>
  `).join("");
  $$(".tag", row).forEach((btn) => btn.addEventListener("click", () => {
    state.tag = state.tag === btn.dataset.tag ? "" : btn.dataset.tag;
    renderTags();
    renderCurrent();
  }));
}

function renderCurrent() {
  if (state.tab === "videos") renderVideos();
  else renderGraphics();
}

function updateStats() {
  const stat = (id, value) => { $(id).textContent = value; };
  const label = (id, value) => { const el = $(id).parentElement.querySelector("small"); if (el) el.textContent = value; };
  if (state.tab === "graphics") {
    const total = graphics.reduce((s, g) => s + (g.slide_count || 0), 0);
    stat("#stat-count", String(graphics.length)); label("#stat-count", "graphics");
    stat("#stat-runtime", String(total)); label("#stat-runtime", "slides");
    stat("#stat-vertical", String(graphics.filter((g) => g.kind === "instagram_carousel").length)); label("#stat-vertical", "carousels");
    stat("#stat-horizontal", String(graphics.filter((g) => g.kind !== "instagram_carousel").length)); label("#stat-horizontal", "other");
    return;
  }
  const stats = videoManifest ? videoManifest.stats : null;
  const total = stats ? Number(stats.total_seconds || 0) : videos.reduce((s, v) => s + (Number(v.duration) || 0), 0);
  stat("#stat-count", String(stats ? stats.count : videos.length)); label("#stat-count", "videos");
  stat("#stat-runtime", fmtRuntime(total)); label("#stat-runtime", "runtime");
  const vertical = stats && Number.isFinite(Number(stats.vertical)) ? Number(stats.vertical) : videos.filter((v) => v.orientation === "vertical").length;
  const horizontal = stats && Number.isFinite(Number(stats.horizontal)) ? Number(stats.horizontal) : videos.filter((v) => v.orientation !== "vertical").length;
  stat("#stat-vertical", String(vertical)); label("#stat-vertical", "vertical");
  stat("#stat-horizontal", String(horizontal)); label("#stat-horizontal", "horizontal");
}

function updateEmptyState(count, kind) {
  const empty = $("#empty");
  if (kind === "videos" && legacyVideos === null && videoManifest && moreVideoPages()) {
    empty.hidden = true;
    return;
  }
  if (count > 0) { empty.hidden = true; return; }
  empty.hidden = false;
  empty.querySelector("h2").textContent = state.q || state.tag || (state.tab === "videos" ? state.orientation !== "all" : state.graphicKind !== "all")
    ? "No matches in loaded pages"
    : (state.tab === "videos" ? "No videos yet" : "No graphics yet");
  empty.querySelector("p").textContent = moreVideoPages()
    ? "Scroll or press Load more to search older pages."
    : "Render a project through the MCP endpoint or renderkit trigger and it appears here automatically.";
}

function updateSearchNote() {
  const note = $("#search-note");
  const more = state.tab === "videos" ? moreVideoPages() : false;
  note.hidden = !(state.q.trim() && more);
  if (!note.hidden) note.textContent = "Searching loaded pages. Load more to include older videos.";
}

function bindCards() {
  $$(".card").forEach((card) => {
    const open = () => {
      const id = card.dataset.id;
      if (card.dataset.kind === "video") {
        const v = videos.find((x) => x.id === id);
        if (v) openVideo(v, card);
      } else {
        const g = graphics.find((x) => x.id === id);
        if (g) openGraphic(g, card);
      }
    };
    card.addEventListener("click", open);
    card.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") { e.preventDefault(); open(); }
    });
    const video = card.querySelector(".hover-video");
    if (video && video.dataset.src) {
      card.addEventListener("mouseenter", () => {
        if (!video.src) video.src = video.dataset.src;
        video.play().catch(() => {});
      });
      card.addEventListener("mouseleave", () => {
        video.pause();
        try { video.currentTime = 0; } catch (e) {}
      });
    }
  });
}

/* ------------------------------------------------------------------- modal */
function setModalInstabox(el, noteEl, instabox) {
  if (!instabox || !instabox.url) { el.hidden = true; if (noteEl) noteEl.textContent = ""; return; }
  const active = isFuture(instabox.expires_at);
  el.hidden = false;
  el.href = active ? instabox.url : "#";
  el.textContent = active ? "Watch on InstaBox" : "InstaBox preview expired";
  el.style.opacity = active ? "1" : ".45";
  if (noteEl) {
    noteEl.textContent = active
      ? `Temporary InstaBox sandbox · auto-deletes at ${new Date(instabox.expires_at).toLocaleString()}`
      : "The temporary InstaBox preview has been cleaned up to free storage.";
  }
}

function openVideo(v, trigger) {
  lastFocused = trigger || document.activeElement;
  currentVideoId = v.id;
  const video = $("#modal-video");
  video.pause();
  video.removeAttribute("src");
  $$("track", video).forEach((t) => t.remove());
  video.src = v.video_url || v.download_url || "";
  video.poster = v.poster || "";
  if (v.captions_url) {
    const track = document.createElement("track");
    track.kind = "captions"; track.label = "English"; track.srclang = "en"; track.src = v.captions_url;
    video.appendChild(track);
  }
  $("#modal-title").textContent = v.title;
  $("#modal-desc").textContent = v.description || "";
  $("#modal-badges").innerHTML = `
    <span class="pill">${fmtDuration(v.duration)}</span>
    <span class="pill">${v.width || "?"}×${v.height || "?"}</span>
    <span class="pill">${v.fps || 60} FPS</span>
    <span class="pill">${v.orientation === "vertical" ? "9:16" : "16:9"}</span>
    ${v.voice ? `<span class="pill">${escapeHtml(v.voice)}</span>` : ""}
    ${v.render_ms ? `<span class="pill">rendered ${(Math.round(v.render_ms / 6000) / 10).toFixed(1)}m</span>` : ""}
  `;
  $("#modal-tags").innerHTML = (v.tags || []).map((t) => `<span class="pill">#${escapeHtml(t)}</span>`).join("");
  const dl = $("#modal-download");
  dl.href = v.download_url || v.video_url || "#";
  dl.setAttribute("download", `${v.id}.mp4`);
  $("#modal-srt").href = v.srt_url || v.captions_url || "#";
  $("#modal-srt").hidden = !v.srt_url;
  $("#modal-vtt").href = v.captions_url || "#";
  $("#modal-vtt").hidden = !v.captions_url;
  setModalInstabox($("#modal-instabox"), $("#modal-instabox-note"), v.instabox);
  const rail = $("#modal-up-next");
  if (rail) {
    const others = videos.filter((x) => x.id !== v.id).slice(0, 6);
    rail.innerHTML = others.map((x) => `
      <div class="up-next-item" role="button" tabindex="0" data-id="${escapeHtml(x.id)}">
        <img loading="lazy" src="${escapeHtml(x.poster)}" alt="">
        <div><strong>${escapeHtml(x.title)}</strong><small>${fmtDuration(x.duration)} · 60 FPS</small></div>
      </div>`).join("");
    $$(".up-next-item", rail).forEach((item) => {
      const go = () => openVideo(videos.find((x) => x.id === item.dataset.id), item);
      item.addEventListener("click", go);
      item.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); go(); } });
    });
  }
  $("#modal").hidden = false;
  document.body.style.overflow = "hidden";
  history.replaceState(null, "", `#v/${encodeURIComponent(v.id)}`);
  $(".modal-close", $("#modal"))?.focus();
}

function stepVideo(delta) {
  if (!videos.length) return;
  let i = videos.findIndex((v) => v.id === currentVideoId);
  i = i < 0 ? 0 : (i + delta + videos.length) % videos.length;
  openVideo(videos[i], null);
}

function stepGraphic(delta) {
  if (!graphics.length) return;
  let i = graphics.findIndex((g) => g.id === currentGraphicId);
  i = i < 0 ? 0 : (i + delta + graphics.length) % graphics.length;
  openGraphic(graphics[i], null);
}

function openGraphic(g, trigger) {
  lastFocused = trigger || document.activeElement;
  currentGraphicId = g.id;
  const video = $("#graphic-video");
  video.src = g.preview || "";
  video.poster = (g.slides && g.slides[0] && g.slides[0].url) || "";
  $("#graphic-kind").textContent = (g.kind_label || g.kind || "graphic").toUpperCase();
  $("#graphic-title").textContent = g.title;
  $("#graphic-desc").textContent = g.description || "";
  $("#graphic-badges").innerHTML = `
    <span class="pill">${g.width}×${g.height}</span>
    <span class="pill">${g.slide_count || 1} ${(g.slide_count || 1) === 1 ? "slide" : "slides"}</span>
    <span class="pill">${escapeHtml(g.kind_label || g.kind)}</span>
    ${g.render_ms ? `<span class="pill">rendered ${(Math.round(g.render_ms / 6000) / 10).toFixed(1)}m</span>` : ""}
  `;
  $("#graphic-tags").innerHTML = (g.tags || []).map((t) => `<span class="pill">#${escapeHtml(t)}</span>`).join("");
  const strip = $("#graphic-strip");
  strip.innerHTML = (g.slides || []).map((s, i) =>
    `<img src="${escapeHtml(s.url)}" data-index="${i}" class="${i === 0 ? "active" : ""}" alt="Slide ${i + 1}">`
  ).join("");
  $$("img", strip).forEach((img) => img.addEventListener("click", () => {
    $$("img", strip).forEach((x) => x.classList.remove("active"));
    img.classList.add("active");
    const i = Number(img.dataset.index);
    try { video.currentTime = i * 2; video.play().catch(() => {}); } catch (e) {}
  }));
  const dl = $("#graphic-download");
  dl.href = g.download_url || (g.slides && g.slides[0] && g.slides[0].url) || "#";
  dl.setAttribute("download", `${g.id}${g.zip ? ".zip" : ".png"}`);
  $("#graphic-slides").href = (g.slides && g.slides[0] && g.slides[0].url) || g.download_url || "#";
  setModalInstabox($("#graphic-instabox"), $("#graphic-instabox-note"), g.instabox);
  $("#graphic-modal").hidden = false;
  document.body.style.overflow = "hidden";
  history.replaceState(null, "", `#g/${encodeURIComponent(g.id)}`);
  $(".modal-close", $("#graphic-modal"))?.focus();
}

function closeVideoModal() {
  const modal = $("#modal");
  if (modal.hidden) return;
  $("#modal-video").pause();
  $("#modal-video").removeAttribute("src");
  $("#modal-video").load();
  modal.hidden = true;
  document.body.style.overflow = "";
  history.replaceState(null, "", location.pathname + location.search);
  currentVideoId = "";
  if (lastFocused && lastFocused.focus) lastFocused.focus();
}

function closeGraphicModal() {
  const modal = $("#graphic-modal");
  if (modal.hidden) return;
  $("#graphic-video").pause();
  $("#graphic-video").removeAttribute("src");
  $("#graphic-video").load();
  modal.hidden = true;
  document.body.style.overflow = "";
  history.replaceState(null, "", location.pathname + location.search);
  currentGraphicId = "";
  if (lastFocused && lastFocused.focus) lastFocused.focus();
}

function applyLayout() {
  document.body.classList.toggle("layout-vertical", state.layout === "vertical");
  const h = $("#layout-horizontal");
  const v = $("#layout-vertical");
  if (h && v) {
    h.classList.toggle("active", state.layout === "horizontal");
    h.setAttribute("aria-selected", String(state.layout === "horizontal"));
    v.classList.toggle("active", state.layout === "vertical");
    v.setAttribute("aria-selected", String(state.layout === "vertical"));
  }
  try { localStorage.setItem("rk-layout", state.layout); } catch (e) {}
}

function bindUi() {
  $$(".tab").forEach((tab) => tab.addEventListener("click", () => setTab(tab.dataset.tab)));
  $("#search").addEventListener("input", (e) => { state.q = e.target.value; renderCurrent(); });
  $("#sort").addEventListener("change", (e) => { state.sort = e.target.value; renderCurrent(); });
  const savedLayout = (() => { try { return localStorage.getItem("rk-layout"); } catch (e) { return null; } })();
  if (savedLayout === "vertical" || savedLayout === "horizontal") state.layout = savedLayout;
  [$("#layout-horizontal"), $("#layout-vertical")].forEach((btn) => {
    if (btn) btn.addEventListener("click", () => {
      state.layout = btn.dataset.layout;
      applyLayout();
    });
  });
  applyLayout();
  $$("[data-close]").forEach((el) => el.addEventListener("click", closeVideoModal));
  $$("[data-close-graphic]").forEach((el) => el.addEventListener("click", closeGraphicModal));
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") { closeVideoModal(); closeGraphicModal(); return; }
    if (!$("#modal").hidden) {
      if (e.key === "ArrowRight") { e.preventDefault(); stepVideo(1); }
      if (e.key === "ArrowLeft") { e.preventDefault(); stepVideo(-1); }
    } else if (!$("#graphic-modal").hidden) {
      if (e.key === "ArrowRight") { e.preventDefault(); stepGraphic(1); }
      if (e.key === "ArrowLeft") { e.preventDefault(); stepGraphic(-1); }
    }
  });
  $("#modal-prev").addEventListener("click", () => stepVideo(-1));
  $("#modal-next").addEventListener("click", () => stepVideo(1));
  $("#graphic-prev").addEventListener("click", () => stepGraphic(-1));
  $("#graphic-next").addEventListener("click", () => stepGraphic(1));
  $("#modal-copy").addEventListener("click", async (e) => {
    const btn = e.currentTarget;
    try { await navigator.clipboard.writeText(`${location.origin}${location.pathname}#v/${encodeURIComponent(currentVideoId)}`); btn.textContent = "Copied"; }
    catch (err) { btn.textContent = "Copy failed"; }
    setTimeout(() => { btn.textContent = "Copy link"; }, 1400);
  });
  $("#graphic-copy").addEventListener("click", async (e) => {
    const btn = e.currentTarget;
    try { await navigator.clipboard.writeText(`${location.origin}${location.pathname}#g/${encodeURIComponent(currentGraphicId)}`); btn.textContent = "Copied"; }
    catch (err) { btn.textContent = "Copy failed"; }
    setTimeout(() => { btn.textContent = "Copy link"; }, 1400);
  });
  $("#load-more").addEventListener("click", () => loadVideoPage(videoPagesLoaded + 1));
  const sentinel = $("#sentinel");
  if ("IntersectionObserver" in window) {
    const io = new IntersectionObserver((entries) => {
      if (entries.some((e) => e.isIntersecting) && state.tab === "videos" && moreVideoPages()) {
        loadVideoPage(videoPagesLoaded + 1);
      }
    }, { rootMargin: "600px" });
    io.observe(sentinel);
  }
}

async function setTab(tab) {
  state.tab = tab;
  $$(".tab").forEach((el) => {
    el.classList.toggle("active", el.dataset.tab === tab);
    el.setAttribute("aria-selected", String(el.dataset.tab === tab));
  });
  $("#search").placeholder = tab === "videos"
    ? "Search loaded videos, tags, topics..."
    : "Search graphics, tags, kinds...";
  if (tab === "graphics" && !graphicsIndex) await loadGraphics();
  renderChips();
  renderTags();
  updateStats();
  renderCurrent();
}

/* ------------------------------------------------------------------- deep links */
async function findVideoAcrossPages(id) {
  let found = videos.find((v) => v.id === id);
  if (found) return found;
  if (!videoManifest) return null;
  for (let n = videoPagesLoaded + 1; n <= Number(videoManifest.page_count || 0); n++) {
    await loadVideoPage(n);
    found = videos.find((v) => v.id === id);
    if (found) return found;
  }
  return null;
}

async function handleHash() {
  const hash = decodeURIComponent(location.hash.replace(/^#/, ""));
  if (hash.startsWith("v/")) {
    const id = hash.slice(2);
    const v = await findVideoAcrossPages(id);
    if (v) { await setTab("videos"); openVideo(v, null); }
  } else if (hash.startsWith("g/")) {
    const id = hash.slice(2);
    await setTab("graphics");
    const g = graphics.find((x) => x.id === id);
    if (g) openGraphic(g, null);
  } else if (hash) {
    const v = await findVideoAcrossPages(hash);
    if (v) { await setTab("videos"); openVideo(v, null); }
  }
}

bindUi();
(async () => {
  try {
    await loadVideos();
    await loadGraphics();
  } catch (err) {
    console.error(err);
    $("#empty").hidden = false;
    $("#empty h2").textContent = "Gallery not published yet";
    $("#empty p").textContent = "The first render publishes media/index.json to the gh-pages branch.";
  } finally {
    $("#loading").hidden = true;
  }
  await handleHash();
})();
