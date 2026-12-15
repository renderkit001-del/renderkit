/* RenderKit gallery - vanilla JS, no build step, no external assets. */
const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));

const state = { q: "", orientation: "all", tag: "", sort: "newest" };
let videos = [];
let lastFocused = null;
let currentVideoId = "";

function fmtDuration(seconds) {
  const s = Math.max(0, Math.round(Number(seconds) || 0));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}
function fmtDate(iso) {
  try {
    const d = new Date(iso);
    return d.toLocaleDateString(undefined, { year: "numeric", month: "short", day: "numeric" });
  } catch (e) { return ""; }
}
function fmtRuntime(seconds) {
  const s = Math.round(Number(seconds) || 0);
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  return h ? `${h}h ${m}m` : `${m}m ${s % 60}s`;
}
function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[c]);
}
function isFuture(iso) {
  if (!iso) return false;
  return new Date(iso).getTime() > Date.now();
}

async function loadIndex() {
  const loading = $("#loading");
  const empty = $("#empty");
  try {
    const res = await fetch(`media/index.json?t=${Date.now()}`, { cache: "no-store" });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();
    videos = Array.isArray(data.videos) ? data.videos : [];
    renderStats(data);
    renderChips();
    renderTags();
    applyFilters();
  } catch (err) {
    console.error(err);
    $("#grid").innerHTML = "";
    empty.hidden = false;
    empty.querySelector("h2").textContent = "Gallery not published yet";
    empty.querySelector("p").textContent = "The first render publishes media/index.json to the gh-pages branch. Run a render, then reload this page.";
  } finally {
    loading.hidden = true;
  }
}

function renderStats(data) {
  const total = videos.reduce((sum, v) => sum + (Number(v.duration) || 0), 0);
  $("#stat-count").textContent = String(videos.length);
  $("#stat-runtime").textContent = fmtRuntime(total);
  $("#stat-vertical").textContent = String(videos.filter((v) => v.orientation === "vertical").length);
  $("#stat-horizontal").textContent = String(videos.filter((v) => v.orientation !== "vertical").length);
}

function renderChips() {
  const chips = $("#chips");
  const options = [
    { key: "all", label: "All" },
    { key: "horizontal", label: "16:9" },
    { key: "vertical", label: "9:16" },
  ];
  chips.innerHTML = options.map((o) => `
    <button class="chip ${state.orientation === o.key ? "active" : ""}" data-orientation="${o.key}" role="tab" aria-selected="${state.orientation === o.key}">
      ${o.label}
    </button>`).join("");
  $$(".chip", chips).forEach((btn) => btn.addEventListener("click", () => {
    state.orientation = btn.dataset.orientation;
    renderChips();
    applyFilters();
  }));
}

function renderTags() {
  const counts = new Map();
  for (const v of videos) for (const t of v.tags || []) counts.set(t, (counts.get(t) || 0) + 1);
  const row = $("#tag-row");
  const tags = Array.from(counts.entries()).sort((a, b) => b[1] - a[1]).slice(0, 14);
  row.innerHTML = tags.map(([tag, n]) => `
    <button class="tag ${state.tag === tag ? "active" : ""}" data-tag="${escapeHtml(tag)}">${escapeHtml(tag)} <span>${n}</span></button>
  `).join("");
  $$(".tag", row).forEach((btn) => btn.addEventListener("click", () => {
    state.tag = state.tag === btn.dataset.tag ? "" : btn.dataset.tag;
    renderTags();
    applyFilters();
  }));
}

function filtered() {
  const q = state.q.trim().toLowerCase();
  let list = videos.filter((v) => {
    if (state.orientation !== "all" && v.orientation !== state.orientation) return false;
    if (state.tag && !(v.tags || []).includes(state.tag)) return false;
    if (!q) return true;
    return [v.title, v.description, v.id, (v.tags || []).join(" "), v.voice, v.model]
      .join(" ").toLowerCase().includes(q);
  });
  const sort = state.sort;
  list.sort((a, b) => {
    if (sort === "newest") return new Date(b.created_at || 0) - new Date(a.created_at || 0);
    if (sort === "oldest") return new Date(a.created_at || 0) - new Date(b.created_at || 0);
    if (sort === "longest") return (b.duration || 0) - (a.duration || 0);
    if (sort === "shortest") return (a.duration || 0) - (b.duration || 0);
    return String(a.title).localeCompare(String(b.title));
  });
  return list;
}

function applyFilters() {
  const grid = $("#grid");
  const empty = $("#empty");
  const list = filtered();
  grid.innerHTML = list.map((v) => `
    <article class="card" tabindex="0" role="button" data-id="${escapeHtml(v.id)}" aria-label="Play ${escapeHtml(v.title)}">
      <div class="thumb">
        <img loading="lazy" src="${escapeHtml(v.poster)}" alt="${escapeHtml(v.title)} poster" onerror="this.style.opacity=.25">
        <span class="play" aria-hidden="true"></span>
        <span class="badge badge-duration">${fmtDuration(v.duration)}</span>
        <span class="badge badge-fps">60 FPS</span>
        <span class="badge badge-orient">${v.orientation === "vertical" ? "9:16" : "16:9"}</span>
        <span class="card-date">${fmtDate(v.created_at)}</span>
      </div>
      <div class="card-body">
        <h3>${escapeHtml(v.title)}</h3>
        <p>${escapeHtml(v.description)}</p>
        <div class="card-tags">${(v.tags || []).slice(0, 4).map((t) => `<span>#${escapeHtml(t)}</span>`).join("")}</div>
      </div>
    </article>`).join("");
  empty.hidden = list.length !== 0 || videos.length === 0;
  if (!videos.length) empty.hidden = false;
  $$(".card", grid).forEach((card) => {
    const open = () => openModal(card.dataset.id, card);
    card.addEventListener("click", open);
    card.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") { e.preventDefault(); open(); }
    });
  });
}

function openModal(id, trigger) {
  const v = videos.find((x) => x.id === id);
  if (!v) return;
  lastFocused = trigger || document.activeElement;
  const modal = $("#modal");
  const video = $("#modal-video");
  video.pause();
  video.removeAttribute("src");
  $$("track", video).forEach((t) => t.remove());
  video.src = v.video_url || v.download_url || "";
  video.poster = v.poster || "";
  if (v.captions_url) {
    const track = document.createElement("track");
    track.kind = "captions";
    track.label = "English";
    track.srclang = "en";
    track.src = v.captions_url;
    video.appendChild(track);
  }
  currentVideoId = v.id;
  $("#modal-title").textContent = v.title;
  $("#modal-desc").textContent = v.description || "";
  $("#modal-badges").innerHTML = `
    <span class="pill">${fmtDuration(v.duration)}</span>
    <span class="pill">${v.width || "?"}×${v.height || "?"}</span>
    <span class="pill">${v.fps || 60} FPS</span>
    <span class="pill">${v.orientation === "vertical" ? "9:16" : "16:9"}</span>
    ${v.voice ? `<span class="pill">${escapeHtml(v.voice)}</span>` : ""}
  `;
  $("#modal-tags").innerHTML = (v.tags || []).map((t) => `<span class="pill">#${escapeHtml(t)}</span>`).join("");
  const dl = $("#modal-download");
  dl.href = v.download_url || v.video_url || "#";
  dl.setAttribute("download", `${v.id}.mp4`);
  $("#modal-srt").href = v.srt_url || v.captions_url || "#";
  $("#modal-vtt").href = v.captions_url || "#";
  $("#modal-vtt").hidden = !v.captions_url;
  $("#modal-srt").hidden = !v.srt_url;

  const ib = $("#modal-instabox");
  const ibNote = $("#modal-instabox-note");
  if (v.instabox && v.instabox.url) {
    const active = isFuture(v.instabox.expires_at);
    ib.hidden = false;
    ib.href = active ? v.instabox.url : "#";
    ib.textContent = active ? "Watch on InstaBox" : "InstaBox preview expired";
    ib.setAttribute("aria-disabled", String(!active));
    ib.style.opacity = active ? "1" : ".45";
    ibNote.textContent = active
      ? `Temporary InstaBox sandbox · auto-deletes at ${new Date(v.instabox.expires_at).toLocaleString()}`
      : "The temporary InstaBox preview has been cleaned up to free storage.";
  } else {
    ib.hidden = true;
    ibNote.textContent = "";
  }

  modal.hidden = false;
  document.body.style.overflow = "hidden";
  history.replaceState(null, "", `#${encodeURIComponent(v.id)}`);
  $(".modal-close")?.focus();
}

function closeModal() {
  const modal = $("#modal");
  const video = $("#modal-video");
  if (modal.hidden) return;
  video.pause();
  video.removeAttribute("src");
  video.load();
  modal.hidden = true;
  document.body.style.overflow = "";
  history.replaceState(null, "", location.pathname + location.search);
  if (lastFocused && lastFocused.focus) lastFocused.focus();
}

function bindUi() {
  $("#search").addEventListener("input", (e) => { state.q = e.target.value; applyFilters(); });
  $("#sort").addEventListener("change", (e) => { state.sort = e.target.value; applyFilters(); });
  $$("[data-close]").forEach((el) => el.addEventListener("click", closeModal));
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") closeModal();
  });
  $("#modal-copy").addEventListener("click", async (e) => {
    const btn = e.currentTarget;
    const url = location.origin + location.pathname + "#" + encodeURIComponent(currentVideoId || "");
    try {
      await navigator.clipboard.writeText(url);
      btn.textContent = "Copied";
    } catch (err) {
      btn.textContent = "Copy failed";
    }
    setTimeout(() => { btn.textContent = "Copy link"; }, 1400);
  });
}

function currentId() {
  const id = decodeURIComponent(location.hash.replace(/^#/, ""));
  return videos.some((v) => v.id === id) ? id : "";
}

bindUi();
loadIndex().then(() => {
  const id = currentId();
  if (id) openModal(id, null);
});
